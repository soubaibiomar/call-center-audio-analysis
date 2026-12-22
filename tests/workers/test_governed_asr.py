"""Approve, canary, deploy and roll back through the API; the worker follows and records it."""

import hashlib

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from ml.registry.serving import in_canary
from services.api.db.models import AnalysisJob, Call
from services.api.model_deploy.service import record_runtime
from services.serving.asr import AsrServing
from services.workers.jobs import owned_job, submit
from services.workers.runner import JobRunner
from src.agents.intake import run_intake
from src.agents.report import compile_report
from src.agents.transcription import run_transcription
from src.database.connection import session_scope
from src.database.models import CallRecord
from src.security.audit import AuditLogger
from src.services.analysis import AnalysisService
from tests.conftest import make_qa_scores, make_summary, make_wav_bytes
from tests.mlops.receipts import SHA
from tests.mlops.test_asr_serving import Engine, model
from tests.mlops.test_deployment import Lab


@pytest.fixture
def worker(jobs, api, tmp_path):
    engine, store, settings, identity = jobs
    lab = Lab(api, tmp_path)
    root = tmp_path / "models"

    class Workflow:
        def invoke(self, input):
            intake = run_intake(input["audio_input"])
            transcript = run_transcription(intake, db_engine=engine)
            report = compile_report(
                intake, transcript, make_summary(call_id=intake.call_id),
                make_qa_scores(call_id=intake.call_id), "governed",
            )  # fmt: skip
            return {"status": "completed", "report": report}

    runner = JobRunner(
        engine, store, settings, "cpu",
        lambda: AnalysisService(Workflow(), engine, AuditLogger(engine=engine)),
        AsrServing(root, Engine, lambda e: True),
    )  # fmt: skip

    class Worker:
        def __init__(self):
            self.lab, self.count = lab, 0

        def convert(self, name, sha):
            with Session(lab.admin) as session, session.begin():
                record_runtime(session, lab.tenant, sha, model(root, name))

        def call(self):
            """The same audio every time: only the model can change the text."""
            self.count += 1
            item = submit(
                engine, store, settings, identity, make_wav_bytes(0.1), f"call-{self.count}"
            )
            runner.run(identity.tenant_id, str(item.id))
            status = owned_job(engine, identity, str(item.id))
            assert status.status == "finished", status.error_code
            assert all(isinstance(v, float | int) for v in status.metrics.values())
            with session_scope(engine, tenant_id=identity.tenant_id) as session:
                asr = session.get(AnalysisJob, str(item.id)).metrics["asr"]
                call = session.get(Call, str(item.id))
                text = session.scalar(
                    select(CallRecord.transcript_text).where(CallRecord.call_id == str(item.id))
                )
                assert call.model_version_id == asr["model_version_id"]
            return str(item.id), text, asr

    return Worker()


def test_worker_follows_the_ledger_and_a_rollback_never_returns_cached_text(worker, monkeypatch):
    default = type("Dir", (), {"name": "default"})
    monkeypatch.setattr("src.agents.transcription._get_whisper_model", lambda size: Engine(default))
    _, text, asr = worker.call()
    assert text == "default"
    assert asr == {
        "model_version_id": None, "version": None, "stage": "fallback",
        "reason": "no_approved_model",
    }  # fmt: skip

    lab = worker.lab
    current = lab.champion()
    assert worker.call()[2]["reason"] == "runtime_not_recorded"
    worker.convert("current", SHA["base"])
    _, text, asr = worker.call()
    assert (text, asr["stage"], asr["model_version_id"]) == ("current", "primary", current)

    good = lab.candidate("good")
    worker.convert("good", good[1])
    for action in ("evaluate", "approve"):
        assert lab.act(good, action).status_code == 201
        assert worker.call()[1] == "current"  # approved is not yet serving
    assert lab.act(good, "shadow").status_code == 201
    assert worker.call()[1] == "current"

    assert lab.act(good, "canary", percent=50).status_code == 201
    seen = set()
    for _ in range(12):
        job_id, text, asr = worker.call()
        expected = ("good", "canary") if in_canary(job_id, 50) else ("current", "primary")
        assert (text, asr["stage"]) == expected
        seen.add(text)
    assert seen == {"good", "current"}

    assert lab.act(good, "deploy").status_code == 201
    _, text, asr = worker.call()
    assert (text, asr["stage"], asr["model_version_id"]) == ("good", "primary", good[0])
    assert lab.act(good, "rollback").status_code == 201
    _, text, asr = worker.call()
    assert (text, asr["stage"], asr["model_version_id"]) == ("current", "primary", current)


def test_a_converted_file_is_recorded_once(worker):
    lab = worker.lab
    lab.champion()
    worker.convert("current", SHA["base"])
    other = hashlib.sha256(b"other").hexdigest()
    for sha, runtime, message in (
        (SHA["base"], other, "another converted file"),
        ("7" * 64, other, "no registered model"),
        (SHA["base"], "not-a-hash", "SHA-256"),
    ):
        with Session(lab.admin) as session, pytest.raises(ValueError, match=message):
            record_runtime(session, lab.tenant, sha, runtime)
