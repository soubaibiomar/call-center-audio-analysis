"""Release vertical slices (STEP_42).

Each test crosses several services through real HTTP on PostgreSQL, the way a user would:
nothing is inserted into the database by hand, every step goes through the public API.
"""

import hashlib
from datetime import UTC, datetime

from sqlalchemy import select

from ml.datasets.snapshot import build, card
from services.api.db.models import AnalysisJob
from services.workers.jobs import submit
from services.workers.runner import JobRunner
from src.database.connection import session_scope
from tests.active_learning.test_queue import permit
from tests.coaching.test_workflow import review
from tests.conftest import make_wav_bytes
from tests.dataset_versions.test_registry import records
from tests.failure.test_worker_faults import service


def test_upload_report_review_and_dataset_version(api):
    """Agent uploads -> report -> supervisor review, admin approval -> permission -> dataset.

    Three calls, because a dataset needs at least three independent conversations so that
    train, validation and test never share one.
    """
    client, token = api[0], api[1]
    uploaded = {}
    for seconds in (0.4, 0.5, 0.6):  # different lengths: different audio fingerprints
        audio = make_wav_bytes(seconds)
        response = client.post(
            "/api/v1/calls/analyze", headers=token(), files={"audio": ("call.wav", audio)}
        )
        assert response.status_code == 201, response.text
        uploaded[response.json()["call_id"]] = hashlib.sha256(audio).hexdigest()
    for call_id in uploaded:
        report = client.get(f"/api/v1/calls/{call_id}/report", headers=token())
        assert report.status_code == 200 and report.json()["transcription"]["segments"]
        assert client.get(f"/api/v1/calls/{call_id}", headers=token("peer")).status_code == 404

    for call_id, sha in uploaded.items():
        assert review(api, call_id, sha)
        assert permit(api, call_id, sha).status_code == 201
    source = records(api)
    mine = {r.sample_id: r for r in source if r.sample_id.removeprefix("call:") in uploaded}
    assert {r.rights_status for r in mine.values()} == {"approved"} and len(mine) == 3
    assert all(r.audio_sha256 == uploaded[k.removeprefix("call:")] for k, r in mine.items())

    snapshot = build(source, name="release-slice", as_of=datetime.now(UTC).date(), seed="e2e")
    assert set(mine) <= {item.record.sample_id for item in snapshot.items}
    body = card(snapshot).model_dump(mode="json")
    refused = client.post("/api/v1/dataset-versions", headers=token("agent"), json=body)
    assert refused.status_code == 403
    created = client.post("/api/v1/dataset-versions", headers=token("admin"), json=body)
    assert created.status_code == 201, created.text
    page = client.get("/api/v1/dataset-versions", headers=token("supervisor"))
    assert page.status_code == 200
    assert not any(call_id in page.text for call_id in uploaded)  # aggregates only


def test_durable_job_result_is_served_to_its_owner_only(api, memjobs):
    """Queue path: submit -> worker -> stored call -> report through the API."""
    client, token = api[0], api[1]
    engine, store, settings, identity = memjobs
    status = submit(engine, store, settings, identity, make_wav_bytes(0.2), "e2e-durable")
    factory, workflow = service(engine, lambda call: None)
    JobRunner(engine, store, settings, "cpu", factory).run(identity.tenant_id, str(status.id))
    with session_scope(engine, tenant_id=identity.tenant_id) as session:
        job = session.scalar(select(AnalysisJob).where(AnalysisJob.id == str(status.id)))
        state, call_id = job.status, job.call_id
    assert state == "finished" and call_id and workflow.calls == 1
    assert client.get(f"/api/v1/calls/{call_id}/report", headers=token()).status_code == 200
    assert client.get(f"/api/v1/calls/{call_id}/report", headers=token("peer")).status_code == 404
    assert client.get(f"/api/v1/calls/{call_id}/report").status_code == 401
