"""Real HTTP + PostgreSQL: reviewed evidence, scoping, supervisor edit/approve, audit."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from ml.emotion.contracts import EmotionResult, EmotionSignal
from services.api.db.models import CallAnnotation, CoachingPlanEvent, User
from src.graph.state import QADimensionScore
from tests.api.test_api import fixture_report
from tests.integration.test_postgresql_persistence import add_report


def review(api, call_id, sha="a" * 64):
    client, token = api[0], api[1]
    enrolled = client.post(
        f"/api/v1/calls/{call_id}/reviews",
        headers=token("admin"),
        json=dict(
            partition="train",
            audio_sha256=sha,
            conversation_key=f"conversation-{call_id}",
            speaker_keys=[f"speaker-{call_id}"],
            consent_to_train=True,
            consent_evidence="Synthetic test permission, no real audio",
            source_attested=True,
            source_attestation="Synthetic source fixture registered by administrator",
        ),
    )
    assert enrolled.status_code == 201, enrolled.text
    item = enrolled.json()
    reviewer, approver = "supervisor", "admin"
    edited = client.patch(
        f"/api/v1/call-reviews/{item['id']}",
        headers=token(reviewer),
        json=item["payload"] | {"expected_revision": item["revision"]},
    )
    assert edited.status_code == 200, edited.text
    item = edited.json()
    for action, who in (("submit", reviewer), ("approve", approver)):
        decided = client.post(
            f"/api/v1/call-reviews/{item['id']}/decisions",
            headers=token(who),
            json=dict(
                action=action,
                expected_revision=item["revision"],
                rationale="Synthetic decision after fixture playback verification",
                listened_to_audio=True,
                observed_audio_sha256=item["source_audio_sha256"],
                observed_duration_seconds=item["original"]["duration_seconds"],
            ),
        )
        assert decided.status_code == 200, decided.text
        item = decided.json()
    return item


def seeded_call(api, owner, clarity=4, professionalism=4, emotion=False):
    tenant, admin, users = api[5], api[8], api[9]
    report = fixture_report()
    report.qa_scores.communication_clarity = QADimensionScore(
        score=clarity, justification="Next steps summary observed on review."
    )
    report.qa_scores.professionalism = QADimensionScore(
        score=professionalism, justification="Opening and closing per guide."
    )
    # Other dimensions neutral (3) so each test isolates the patterns it asserts.
    for dimension in ("empathy", "problem_resolution", "compliance"):
        setattr(
            report.qa_scores,
            dimension,
            QADimensionScore(score=3, justification="Neutral synthetic rubric note."),
        )
    if emotion:
        report.acoustic_emotion = EmotionResult(
            status="completed",
            signals=[EmotionSignal(start=0, end=1, label="angry", confidence=0.99,
                                   reason="UNVERIFIED-EMOTION-MARKER")],
        )  # fmt: skip
    with Session(admin) as session, session.begin():
        call = add_report(session, report, tenant, users[owner])
        call.processed_at = datetime.now(UTC) - timedelta(days=2)
        return call.id


@pytest.fixture
def coached(api):
    client, token, report, peer, job_id, tenant, other, runtime, admin, users = api
    with Session(admin) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant})
        session.execute(
            update(User).where(User.id.in_([users["agent"], users["peer"]])).values(team="North")
        )
    agent_calls = [
        seeded_call(api, "agent", clarity=2, professionalism=5, emotion=True),
        seeded_call(api, "agent", clarity=1, professionalism=5, emotion=True),
        seeded_call(api, "agent", clarity=2, professionalism=4),
        seeded_call(api, "agent", clarity=2, professionalism=3),
        seeded_call(api, "agent", clarity=4, professionalism=4),
    ]
    for call_id in agent_calls:
        assert review(api, call_id) is not None
    unreviewed = seeded_call(api, "agent", clarity=1)  # never reviewed: must not be evidence
    peer_call = seeded_call(api, "peer", clarity=1)
    assert review(api, peer_call) is not None
    window = {
        "date_from": (datetime.now(UTC) - timedelta(days=30)).date().isoformat(),
        "date_to": datetime.now(UTC).date().isoformat(),
    }
    return client, token, users, agent_calls, unreviewed, peer_call, window, admin, tenant


def generate(client, token, body, role="supervisor"):
    return client.post("/api/v1/coaching/plans", headers=token(role), json=body)


def test_every_theme_cites_reviewed_calls_and_emotion_is_excluded(coached):
    client, token, users, agent_calls, unreviewed, peer_call, window, *_ = coached
    response = generate(client, token, window | {"agent_id": users["agent"]})
    assert response.status_code == 201, response.text
    plan = response.json()
    assert plan["state"] == "draft" and plan["abstain_reason"] is None
    evidence_ids = {e["call_id"] for e in plan["evidence"]}
    assert evidence_ids == set(agent_calls)  # reviewed, own, in window only
    assert unreviewed not in evidence_ids and peer_call not in evidence_ids
    themes = {(t["kind"], t["dimension"]): t for t in plan["themes"]}
    assert set(themes) == {
        ("improvement", "communication_clarity"),
        ("strength", "professionalism"),
    }
    for theme in plan["themes"]:
        assert len(theme["cited_call_ids"]) >= 3 and set(theme["cited_call_ids"]) <= evidence_ids
    assert set(themes[("improvement", "communication_clarity")]["cited_call_ids"]) == set(
        agent_calls[:4]
    )
    raw = response.text.lower()
    assert "unverified-emotion-marker" not in raw and "angry" not in raw
    assert plan["evidence_current"] is True and plan["grounding"]["accepted"] == 2


def test_no_cross_agent_leakage(coached):
    client, token, users, agent_calls, unreviewed, peer_call, window, *_ = coached
    plan = generate(client, token, window | {"agent_id": users["agent"]}).json()
    url = f"/api/v1/coaching/plans/{plan['id']}"
    # Drafts are invisible to agents, including their subject.
    assert client.get(url, headers=token("agent")).status_code == 404
    assert client.get("/api/v1/coaching/plans", headers=token("agent")).json()["items"] == []
    assert (
        generate(client, token, window | {"agent_id": users["agent"]}, "agent").status_code == 403
    )
    edit = {
        "expected_revision": 1,
        "rationale": "Agent attempts edit",
        "themes": [{"theme_id": "i1", "remove": True}],
    }
    assert client.patch(url, headers=token("agent"), json=edit).status_code == 403
    approved = client.post(
        url + "/decisions",
        headers=token("supervisor"),
        json={
            "expected_revision": 1,
            "action": "approve",
            "rationale": "Evidence checked by supervisor",
        },
    )
    assert approved.status_code == 200
    own = client.get(url, headers=token("agent"))
    assert own.status_code == 200
    assert {e["agent_id"] for e in own.json()["evidence"]} == {users["agent"]}
    assert client.get(url, headers=token("peer")).status_code == 404  # another agent
    assert client.get("/api/v1/coaching/plans", headers=token("peer")).json()["items"] == []
    team = generate(client, token, window | {"team": "North"}).json()
    team_url = f"/api/v1/coaching/plans/{team['id']}"
    assert {e["agent_id"] for e in team["evidence"]} == {users["agent"], users["peer"]}
    client.post(
        team_url + "/decisions",
        headers=token("supervisor"),
        json={"expected_revision": 1, "action": "approve", "rationale": "Team evidence checked"},
    )
    assert client.get(team_url, headers=token("agent")).status_code == 404  # team plans: operators
    assert (
        client.get("/api/v1/coaching/plans/" + team["id"], headers=token("supervisor")).status_code
        == 200
    )


def test_supervisor_edit_approve_and_append_only_audit(coached):
    client, token, users, agent_calls, unreviewed, peer_call, window, admin, tenant = coached
    plan = generate(client, token, window | {"agent_id": users["agent"]}).json()
    url = f"/api/v1/coaching/plans/{plan['id']}"
    cited = next(t for t in plan["themes"] if t["theme_id"] == "i1")["cited_call_ids"]
    emotional = {
        "expected_revision": 1,
        "rationale": "Supervisor wording change",
        "themes": [{"theme_id": "i1", "summary": "The agent sounded stressed and angry."}],
    }
    assert client.patch(url, headers=token("supervisor"), json=emotional).status_code == 422
    edited = client.patch(
        url,
        headers=token("supervisor"),
        json={
            "expected_revision": 1,
            "rationale": "Clearer wording for the agent",
            "themes": [
                {
                    "theme_id": "i1",
                    "summary": "Close each call by summarising the agreed next steps.",
                },
                {"theme_id": "s1", "remove": True},
            ],
        },  # fmt: skip
    )
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["revision"] == 2 and [t["theme_id"] for t in body["themes"]] == ["i1"]
    assert body["themes"][0]["cited_call_ids"] == cited  # evidence links preserved
    stale = {"expected_revision": 1, "action": "approve", "rationale": "Stale approval attempt"}
    assert (
        client.post(url + "/decisions", headers=token("supervisor"), json=stale).status_code == 409
    )
    approved = client.post(
        url + "/decisions",
        headers=token("admin"),
        json={"expected_revision": 2, "action": "approve", "rationale": "Checked every cited call"},
    ).json()
    assert approved["state"] == "approved" and approved["decided_by"] == users["admin"]
    locked = {
        "expected_revision": 3,
        "rationale": "Late wording change",
        "themes": [{"theme_id": "i1", "title": "New title"}],
    }
    assert client.patch(url, headers=token("supervisor"), json=locked).status_code == 409
    progress = client.patch(
        url,
        headers=token("supervisor"),
        json={
            "expected_revision": 3,
            "rationale": "Exercise started this week",
            "themes": [{"theme_id": "i1", "task_status": "in_progress"}],
        },  # fmt: skip
    )
    assert progress.json()["themes"][0]["task_status"] == "in_progress"
    history = client.get(url + "/history", headers=token("supervisor")).json()["items"]
    assert [h["action"] for h in history] == ["generated", "edited", "approve", "edited"]
    assert history[1]["changes"] == [
        {"theme_id": "i1", "field": "summary"},
        {"theme_id": "s1", "field": "removed"},
    ]
    with pytest.raises(DBAPIError), Session(admin) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant})
        session.execute(update(CoachingPlanEvent).values(action="tampered"))
    # Evidence currency: a cited review that is no longer approved is surfaced, not hidden.
    with Session(admin) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant})
        session.execute(
            update(CallAnnotation)
            .where(CallAnnotation.call_id == cited[0])
            .values(state="rejected", approver_id=None)
        )
    current = client.get(url, headers=token("supervisor")).json()
    assert current["evidence_current"] is False
    assert [e["still_approved"] for e in current["evidence"] if e["call_id"] == cited[0]] == [False]


def test_abstention_cannot_be_approved_and_metrics(coached):
    client, token, users, agent_calls, unreviewed, peer_call, window, *_ = coached
    peer = generate(client, token, window | {"agent_id": users["peer"]}).json()
    assert peer["themes"] == [] and "Fewer than 3" in peer["abstain_reason"]
    url = f"/api/v1/coaching/plans/{peer['id']}/decisions"
    approve = {
        "expected_revision": 1,
        "action": "approve",
        "rationale": "Nothing grounded to approve",
    }
    assert client.post(url, headers=token("supervisor"), json=approve).status_code == 422
    reject = approve | {"action": "reject"}
    assert client.post(url, headers=token("supervisor"), json=reject).json()["state"] == "rejected"
    agent = generate(client, token, window | {"agent_id": users["agent"]}).json()
    client.post(
        f"/api/v1/coaching/plans/{agent['id']}/decisions",
        headers=token("supervisor"),
        json={"expected_revision": 1, "action": "approve", "rationale": "Checked every cited call"},
    )
    metrics = client.get("/api/v1/coaching/metrics", headers=token("supervisor")).json()
    assert (metrics["plans"], metrics["approved"], metrics["rejected"], metrics["abstained"]) == (
        2,
        1,
        1,
        1,
    )
    assert metrics["approval_rate"] == 0.5 and metrics["evidence_support_rate"] == 1.0
    assert metrics["review_hours_p50"] is not None
    assert client.get("/api/v1/coaching/metrics", headers=token("agent")).status_code == 403
    bad = window | {"agent_id": users["agent"], "team": "North"}
    assert generate(client, token, bad).status_code == 422
