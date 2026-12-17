"""Training summaries and their registry: consistency rules, roles and write protection."""

import json

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from ml.datasets.snapshot import card
from ml.registry.entry import RegistryEntry
from ml.training.summary import TrainingSummary, summarize
from services.api.training.service import record_entry, record_run
from src.database.connection import session_scope
from tests.dataset_versions.test_snapshot import TODAY, made

SNAPSHOT = made()


def rows(errors):
    return [
        {"slice": name, "language": language, "clips": 3, "reference_words": 20,
         "word_errors": count, "wer": count / 20, "cer": 0.1}
        for (name, language), count in errors.items()
    ]  # fmt: skip


def files(root, **change):
    run = {
        "status": "completed", "model_sha256": "b" * 64, "optimizer_steps": 12, "epochs": 2.0,
        "config": {"name": "pilot", "base_repo": "example/base", "base_revision": "a" * 40,
                   "weights_sha256": "c" * 64},
        "dataset": {"name": "demo", "sha256": SNAPSHOT.sha256(), "train_samples": 4,
                    "validation_samples": 2},
        "parameters": {"trainable": 10, "total": 100}, "train_seconds": 3.5, "device": "cpu",
        "peak_vram_mib": None, "training_loss_before": 2.5,
        "validation_loss_before": 2.0,
        "history": [{"epoch": 1.0, "training_loss": 1.5, "validation_loss": 1.4},
                    {"epoch": 2.0, "training_loss": 1.1, "validation_loss": 1.2}],
    } | change  # fmt: skip
    test, replay = ("demo:test", "fr"), ("synthetic:en", "en")
    evaluation = {
        "dataset_sha256": SNAPSHOT.sha256(),
        "models": {"baseline": {"weights_sha256": "c" * 64},
                   "candidate": {"weights_sha256": "b" * 64}},
        "baseline": rows({test: 10, replay: 2}),
        "candidate": rows({test: 8, replay: 5}),
        "comparison": {"test_slice": "demo:test", "verdict": "better_on_test",
                       "recommendation": "do_not_promote", "sufficient_evidence": False},
    }  # fmt: skip
    (root / "run.json").write_text(json.dumps(run))
    (root / "evaluation.json").write_text(json.dumps(evaluation))
    return root / "run.json", root / "evaluation.json"


def test_summary_joins_one_run_with_its_own_evaluation(tmp_path):
    summary = summarize(*files(tmp_path))
    assert [(e.training_loss, e.validation_loss) for e in summary.losses] == [
        (1.5, 1.4),
        (1.1, 1.2),
    ]
    assert [s.candidate_word_errors for s in summary.slices] == [8, 5]
    for change in ({"model_sha256": "d" * 64}, {"status": "interrupted"}):
        with pytest.raises(ValueError, match="does not belong"):
            summarize(*files(tmp_path, **change))


def test_summary_cannot_claim_more_than_its_scores(tmp_path):
    good = summarize(*files(tmp_path)).model_dump(mode="json")
    for change in (
        {"verdict": "no_difference"},
        {"recommendation": "eligible_for_review"},  # a slice regressed and evidence is thin
        {"test_slice": "missing"},
        {"transcripts": ["private"]},
    ):
        with pytest.raises(ValidationError):
            TrainingSummary.model_validate(good | change)


def test_runs_are_recorded_by_the_owner_and_read_by_operators(api, tmp_path):
    client, token, tenant, other = api[0], api[1], api[5], api[6]
    runtime, admin, users = api[7], api[8], api[9]
    summary = summarize(*files(tmp_path))
    with Session(admin) as session, pytest.raises(ValueError, match="register the dataset"):
        record_run(session, tenant, users["admin"], summary)
    body = card(SNAPSHOT).model_dump(mode="json")
    assert TODAY.isoformat() == body["as_of"]
    posted = client.post("/api/v1/dataset-versions", headers=token("admin"), json=body)
    assert posted.status_code == 201, posted.text
    with Session(admin) as session, session.begin():
        run_id = record_run(session, tenant, users["admin"], summary)

    page = client.get("/api/v1/training-runs", headers=token("admin")).json()
    assert page["items"][0]["registry"] is None
    assert page["provenance"] == {"recorded": 0, "required": 5, "percent": 0}
    entry = RegistryEntry(
        experiment="asr-fine-tuning", run_id="a" * 32, registered_model="pilot",
        registered_version=3, model_sha256="b" * 64, artifact_bytes=10,
        artifact_verified_at="2026-12-17T10:00:00Z", dataset_sha256=SNAPSHOT.sha256(),
        config_sha256="1" * 64, source_sha256="2" * 64, code_commit="3" * 40, logged_metrics=9,
    )  # fmt: skip
    for change, reason in (
        ({"model_sha256": "e" * 64}, "no recorded training run"),
        ({"dataset_sha256": "e" * 64}, "another dataset"),
    ):
        with Session(admin) as session, pytest.raises(ValueError, match=reason):
            record_entry(session, tenant, entry.model_copy(update=change))
    with Session(admin) as session, pytest.raises(ValueError, match="no recorded training run"):
        record_entry(session, other, entry)
    with Session(admin) as session, session.begin():
        record_entry(session, tenant, entry)
    with Session(admin) as session, pytest.raises(ValueError, match="already linked"):
        record_entry(session, tenant, entry)

    for role in ("supervisor", "admin"):
        page = client.get("/api/v1/training-runs", headers=token(role))
        assert page.status_code == 200, page.text
        item = page.json()["items"][0]
        assert item["id"] == run_id and item["version"] == "pilot-bbbbbbbbbbbb"
        assert item["summary"]["recommendation"] == "do_not_promote"
        assert item["registry"]["registered_version"] == 3
        assert page.json()["provenance"]["percent"] == 100
    assert client.get("/api/v1/training-runs", headers=token("agent")).status_code == 403

    # The web application's own role can neither write runs nor see another tenant's.
    with pytest.raises(DBAPIError), session_scope(runtime, tenant_id=tenant) as session:
        session.execute(text("UPDATE training_runs SET status='failed'"))
    with session_scope(runtime, tenant_id=other) as session:
        assert session.execute(text("SELECT count(*) FROM training_runs")).scalar() == 0
