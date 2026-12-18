"""Family contracts, preserved labels, family evaluations and the status endpoint (STEP_37)."""

import ast
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from ml.evaluation.diarization import role_error_rate
from ml.evaluation.qa_agreement import agreement
from ml.families import CONTRACTS, LabelCounts, assess
from ml.training.labels import QALabel, TurnLabel, emotion, qa_override, turns, usable
from ml.training.summary import summarize
from services.api.db.models import DatasetVersion
from services.api.model_deploy.service import install_champion
from services.api.training.service import record_run
from tests.mlops.receipts import SHA, write
from tests.reviews.test_call_reviews import decide, edit, enroll


def declared(path):
    """True when the module exists and, for "module.name", defines that name. Nothing is
    imported, so heavy trainers (PyTorch) need not be installed to check the contract."""
    try:
        if importlib.util.find_spec(path) is not None:
            return True
    except ModuleNotFoundError:  # "module.function": the parent is not a package
        pass
    module, _, name = path.rpartition(".")
    spec = importlib.util.find_spec(module)
    if spec is None or spec.origin is None:
        return False
    tree = ast.parse(Path(spec.origin).read_text(encoding="utf-8"))
    return any(
        isinstance(node, ast.FunctionDef | ast.ClassDef) and node.name == name for node in tree.body
    )


def test_every_family_has_requirements_and_real_code():
    assert set(CONTRACTS) == {"asr", "diarization", "emotion", "qa"}
    for contract in CONTRACTS.values():
        assert contract.label_source and contract.metric and contract.label_unit
        assert contract.min_eval_labels >= 1 and contract.min_train_labels >= 1
        assert declared(contract.evaluation), contract.evaluation
        if contract.trainer:
            assert declared(contract.trainer), contract.trainer
    assert not declared("ml.training.train_emotion")
    assert [f for f, c in CONTRACTS.items() if c.trainer] == ["asr"]
    assert CONTRACTS["asr"].trainer == "ml.training.train_asr"  # the ASR path is unchanged


def test_status_comes_from_facts_only():
    many = LabelCounts(train=10_000, evaluation=10_000, unusable=0)
    none = LabelCounts(train=0, evaluation=0, unusable=3)
    # Plenty of labels never make a family without a trainer "trained".
    assert assess(CONTRACTS["emotion"], many, 0, None).status == "no_trainer"
    assert assess(CONTRACTS["asr"], none, 0, None).status == "collecting_labels"
    assert assess(CONTRACTS["asr"], many, 0, None).status == "ready_to_train"
    trained = assess(CONTRACTS["asr"], none, 1, None)
    assert (trained.status, trained.validation) == ("trained", "not_validated")
    assert "0 of 20 reviewed calls kept for evaluation." in trained.blockers
    assert assess(CONTRACTS["qa"], many, 0, None).validation == "validated"


def test_labels_are_kept_with_their_uncertainty():
    payload = {
        "segments": [
            {"segment_index": 0, "speaker_role": "Agent", "uncertain": False},
            {"segment_index": 1, "speaker_role": "Customer", "uncertain": True},
            {"segment_index": 2, "speaker_role": "Unknown", "uncertain": False},
        ],
        "qa_override": {"score": 2.5, "audio_start": 0.5, "audio_end": 1.5, "rationale": "x"},
    }
    found = turns(payload, {0: (0.0, 2.0), 1: (2.0, 3.0), 2: (3.0, 4.0)})
    assert [t.role for t in found] == ["Agent", "Customer", "Unknown"]
    assert [t.usable for t in found] == [True, False, False] and usable(found) == 1
    with pytest.raises(ValueError, match="no recorded time"):
        turns(payload, {0: (0.0, 2.0)})
    assert qa_override(payload, model_score=4).score == 2.5
    assert qa_override({"segments": []}) is None
    assert emotion("c", 1, "angry").usable and not emotion("c", 1, "Unknown").usable
    assert emotion("c", 1, None) is None


def test_family_metrics_on_small_fixtures():
    agent = TurnLabel(segment_index=0, start=0, end=4, role="Agent", usable=True)
    customer = TurnLabel(segment_index=1, start=4, end=8, role="Customer", usable=True)
    unsure = TurnLabel(segment_index=2, start=8, end=20, role="Customer", usable=False)
    assert role_error_rate([agent, customer, unsure], [agent, customer]) == 0
    swapped = [agent.model_copy(update={"role": "Customer"}), customer]
    assert role_error_rate([agent, customer], swapped) == 0.5
    assert role_error_rate([agent, customer], []) == 1
    with pytest.raises(ValueError):
        role_error_rate([unsure], [unsure])
    labels = [
        QALabel(score=2, model_score=4, audio_start=0, audio_end=1),
        QALabel(score=3, model_score=3.5, audio_start=0, audio_end=1),
        QALabel(score=5, audio_start=0, audio_end=1),
    ]
    result = agreement(labels)
    assert (result.pairs, result.mean_absolute_difference, result.within_half_point) == (
        2,
        1.25,
        0.5,
    )
    with pytest.raises(ValueError):
        agreement(labels[2:])


def page(api, role="admin"):
    response = api[0].get("/api/v1/model-families", headers=api[1](role))
    return response


def test_status_endpoint_counts_verified_labels_and_real_runs(api, tmp_path):
    assert page(api, "agent").status_code == 403
    first = {f["contract"]["family"]: f for f in page(api, "supervisor").json()["families"]}
    assert {f["status"] for f in first.values()} == {"collecting_labels", "no_trainer"}
    assert all(
        f["validation"] == "not_validated" and f["completed_runs"] == 0 for f in first.values()
    )

    item = enroll(api)
    segments = item["payload"]["segments"]
    for segment, role in zip(segments, ("Agent", "Customer"), strict=False):
        segment.update(speaker_role=role, uncertain=False)
    item = edit(
        api, item, segments=segments,
        qa_override=dict(score=3, rationale="Synthetic scoring evidence within this range",
                         audio_start=0.5, audio_end=1.5),
    )  # fmt: skip
    pending = {f["contract"]["family"]: f for f in page(api).json()["families"]}
    assert pending["diarization"]["labels"]["train"] == 0  # drafts are not verified labels
    item = decide(api, item).json()
    assert decide(api, item, "approve", "admin").status_code == 200

    run, evaluation, _ = write(tmp_path / "run", name="families", words=200)
    with Session(api[8]) as session, session.begin():
        session.add(
            DatasetVersion(
                tenant_id=api[5], name="demo", dataset_sha256=SHA["dataset"], card_json="{}",
                registered_by=api[9]["admin"],
            )
        )  # fmt: skip
        session.flush()
        record_run(session, api[5], api[9]["supervisor"], summarize(run, evaluation))
        install_champion(
            session, api[5], api[9]["admin"], family="asr", version="current", sha256=SHA["base"],
            reason="The model already used in production.",
        )  # fmt: skip
    now = {f["contract"]["family"]: f for f in page(api).json()["families"]}
    roles = sum(s["speaker_role"] != "Unknown" for s in segments)
    assert now["diarization"]["labels"] == {
        "train": roles,
        "evaluation": 0,
        "unusable": len(segments) - roles,
    }
    assert now["qa"]["labels"]["train"] == 1
    assert now["asr"]["labels"]["train"] + now["asr"]["labels"]["unusable"] == 1
    assert (now["asr"]["status"], now["asr"]["completed_runs"], now["asr"]["in_use_version"]) == (
        "trained", 1, "current",
    )  # fmt: skip
    for family in ("diarization", "emotion", "qa"):
        assert now[family]["status"] == "no_trainer" and now[family]["completed_runs"] == 0
    assert any("expired on 2026-11-28" in b for b in now["emotion"]["blockers"])
    trained = """SELECT DISTINCT m.family FROM training_runs r
        JOIN model_versions m ON m.id = r.model_version_id AND m.tenant_id = r.tenant_id"""
    with Session(api[8]) as session:
        assert session.execute(text(trained)).scalars().all() == ["asr"]
