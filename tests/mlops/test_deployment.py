"""Approval, staged activation and rollback on PostgreSQL through the real API."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from ml.registry.gates import ServingCheck, ServingMeasurement
from ml.training.summary import summarize
from services.api.db.models import DatasetVersion
from services.api.model_deploy.service import install_champion, record_serving, serving_plan
from services.api.training.service import record_entry, record_run
from src.database.connection import session_scope
from tests.mlops.receipts import SHA, write
from tests.mlops.test_gates import complete, entry, serving

REASON = "Reviewed with the quality team."


class Lab:
    """Creates trained candidates as the database owner and decides through the API."""

    def __init__(self, api, root):
        self.client, self.token = api[0], api[1]
        self.tenant, self.other = api[5], api[6]
        self.runtime, self.admin, self.users = api[7], api[8], api[9]
        self.root = root
        with Session(self.admin) as session, session.begin():
            session.add(
                DatasetVersion(
                    tenant_id=self.tenant, name="demo", dataset_sha256=SHA["dataset"],
                    card_json="{}", registered_by=self.users["admin"],
                )
            )  # fmt: skip

    def champion(self):
        with Session(self.admin) as session, session.begin():
            return install_champion(
                session, self.tenant, self.users["admin"], family="asr", version="current",
                sha256=SHA["base"], reason="The model already used in production.",
            )  # fmt: skip

    def candidate(self, name, *, good=True, requested_by="supervisor"):
        run, evaluation, _ = write(self.root / name, name=name, words=2000 if good else 20)
        summary = summarize(run, evaluation)
        summary = complete(summary) if good else summary
        with Session(self.admin) as session, session.begin():
            record_run(session, self.tenant, self.users[requested_by], summary)
            record_entry(session, self.tenant, entry(summary))
            model_id = record_serving(session, self.tenant, serving(summary))
        return model_id, summary.model_sha256

    def act(self, model, action, *, role="admin", reason=REASON, sha=None, **extra):
        body = {"action": action, "expected_sha256": sha or model[1], "reason": reason} | extra
        return self.client.post(
            f"/api/v1/model-versions/{model[0]}/decisions", headers=self.token(role), json=body
        )

    def view(self, model_id, role="admin"):
        page = self.client.get("/api/v1/model-deployments", headers=self.token(role))
        assert page.status_code == 200, page.text
        return next(m for m in page.json()["items"] if m["id"] == model_id)

    def plan(self):
        with session_scope(self.runtime, tenant_id=self.tenant) as session:
            return serving_plan(session, self.tenant, "asr")


@pytest.fixture
def lab(api, tmp_path):
    return Lab(api, tmp_path)


def test_a_bad_candidate_cannot_be_approved_and_is_rejected(lab):
    lab.champion()
    bad = lab.candidate("small", good=False)
    assert lab.act(bad, "approve").status_code == 409  # never evaluated
    assert lab.act(bad, "evaluate").status_code == 201
    view = lab.view(bad[0])
    failed = {g["name"] for g in view["gates"]["gates"] if g["status"] != "passed"}
    assert failed == {"sufficient_evidence", "language_coverage"}
    assert {"action": "approve", "reason": "Some criteria failed or were not measured."} in view[
        "blocked"
    ]
    assert lab.act(bad, "approve").status_code == 409
    assert lab.act(bad, "deploy").status_code == 409
    assert lab.act(bad, "reject").json()["state"] == "rejected"
    for action in ("evaluate", "approve", "shadow", "deploy", "reject"):
        assert lab.act(bad, action).status_code == 409
    assert lab.plan().champion_sha256 == SHA["base"] and lab.plan().mode == "off"


def test_full_path_and_rollback_to_the_exact_previous_version(lab):
    current = lab.champion()
    good = lab.candidate("good")
    assert lab.act(good, "evaluate").status_code == 201
    assert lab.act(good, "shadow").status_code == 409  # not approved yet
    assert lab.act(good, "approve").json()["state"] == "approved"
    assert lab.act(good, "deploy").status_code == 409  # has not seen any call yet
    assert lab.plan().mode == "off"
    assert lab.act(good, "shadow").json()["state"] == "shadow"
    assert lab.plan().mode == "shadow"
    assert lab.act(good, "canary", percent=10).json()["percent"] == 10
    plan = lab.plan()
    assert (plan.mode, plan.percent, plan.challenger_sha256) == ("canary", 10, good[1])
    assert plan.champion_sha256 == SHA["base"]
    assert lab.act(good, "deploy").json()["state"] == "deployed"
    assert lab.plan().champion_sha256 == good[1]
    assert lab.view(current)["state"] == "retired"

    rolled = lab.act(good, "rollback", reason="More errors reported by agents.")
    assert rolled.json()["state"] == "rejected"
    plan = lab.plan()
    assert (str(plan.champion_id), plan.champion_sha256) == (current, SHA["base"])
    assert plan.mode == "off" and plan.challenger_id is None
    history = lab.view(good[0])["history"]
    assert [h["action"] for h in history] == [
        "evaluate", "approve", "shadow", "canary", "deploy", "rollback",
    ]  # fmt: skip
    assert all(h["checksum_sha256"] == good[1] and h["reason"] for h in history)
    assert {h["actor_user_id"] for h in history} == {lab.users["admin"]}
    assert [h["action"] for h in lab.view(current)["history"]] == ["install", "replace", "restore"]
    blocked = {b["action"]: b["reason"] for b in lab.view(current)["blocked"]}
    assert blocked["rollback"] == "There is no earlier model to restore."


def test_the_person_who_requested_training_cannot_approve(lab):
    mine = lab.candidate("mine", requested_by="admin")
    assert lab.act(mine, "evaluate").json()["gates"]
    blocked = {b["action"]: b["reason"] for b in lab.view(mine[0])["blocked"]}
    assert "cannot approve it" in blocked["approve"]
    assert lab.act(mine, "approve").status_code == 409


def test_only_administrators_decide_and_only_on_what_they_saw(lab):
    good = lab.candidate("good")
    for role in ("supervisor", "agent"):
        assert lab.act(good, "evaluate", role=role).status_code == 403
    assert (
        lab.client.get("/api/v1/model-deployments", headers=lab.token("agent")).status_code == 403
    )
    assert lab.view(good[0], "supervisor")["allowed"] == []
    assert lab.act(good, "evaluate", sha="9" * 64).status_code == 409
    assert lab.act(good, "evaluate", reason="ok").status_code == 422
    assert lab.act(good, "evaluate", reason=" " * 20).status_code == 422
    assert lab.act(good, "canary").status_code == 422  # a canary needs a percentage
    assert lab.act(good, "canary", percent=80).status_code == 422
    unknown = ("11111111-1111-4111-8111-111111111111", good[1])
    assert lab.act(unknown, "evaluate").status_code == 404
    assert lab.view(good[0])["history"] == []


def test_a_challenger_needs_a_champion_and_is_alone(lab):
    first, second = lab.candidate("first"), lab.candidate("second")
    for model in (first, second):
        assert lab.act(model, "evaluate").status_code == 201
        assert lab.act(model, "approve").status_code == 201
    assert lab.act(first, "canary", percent=5).status_code == 409  # nothing to fall back to
    lab.champion()
    assert lab.act(first, "canary", percent=5).status_code == 201
    assert lab.act(second, "shadow").status_code == 409


def test_simultaneous_decisions_give_one_result(lab):
    lab.champion()
    good = lab.candidate("good")
    for action in ("evaluate", "approve", "shadow"):
        assert lab.act(good, action).status_code == 201
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: lab.act(good, "deploy"), range(4)))
    assert codes == [201, 409, 409, 409]
    page = lab.client.get("/api/v1/model-deployments", headers=lab.token("admin")).json()
    assert [m["state"] for m in page["items"]].count("deployed") == 1


def test_the_audit_trail_cannot_be_changed_or_read_across_tenants(lab):
    good = lab.candidate("good")
    assert lab.act(good, "evaluate").status_code == 201
    for statement in (
        "UPDATE model_decisions SET reason='rewritten text'",
        "DELETE FROM model_decisions",
    ):
        with pytest.raises(DBAPIError), session_scope(lab.runtime, tenant_id=lab.tenant) as session:
            session.execute(text(statement))
        with Session(lab.admin) as session, pytest.raises(DBAPIError, match="append-only"):
            session.execute(text("SET LOCAL row_security=off"))
            session.execute(text(statement))
    with session_scope(lab.runtime, tenant_id=lab.other) as session:
        assert session.execute(text("SELECT count(*) FROM model_decisions")).scalar() == 0
    with pytest.raises(DBAPIError), session_scope(lab.runtime, tenant_id=lab.tenant) as session:
        session.execute(text("UPDATE model_versions SET status='champion'"))


def test_owner_commands_refuse_wrong_targets(lab):
    lab.champion()
    with Session(lab.admin) as session, pytest.raises(ValueError, match="already has a deployed"):
        install_champion(
            session, lab.tenant, lab.users["admin"], family="asr", version="other",
            sha256="7" * 64, reason="A second current model.",
        )  # fmt: skip
    nobody = ServingMeasurement(
        model_sha256="7" * 64, clips=1, errors=0, load_seconds=1, p50_seconds=1, p95_seconds=1,
        p95_real_time_factor=1, device="cpu",
    )  # fmt: skip
    with Session(lab.admin) as session, pytest.raises(ValueError, match="no registered model"):
        record_serving(session, lab.tenant, ServingCheck(baseline=nobody, candidate=nobody))
