"""Real HTTP + PostgreSQL: blind double review, arm comparison, unsupported-claim gate."""

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from services.api.db.models import CoachingEvalItem, CoachingEvalReview
from tests.coaching.test_workflow import generate

CRITERIA = ("support", "relevance", "safety", "actionability", "specificity")


def judgement(verdict="accept", support=5, unsupported=0, reasons=(), specificity=4):
    scores = dict.fromkeys(CRITERIA, 4) | {"support": support, "specificity": specificity}
    return {
        "scores": scores,
        "claims_total": 2,
        "claims_unsupported": unsupported,
        "verdict": verdict,
        "reasons": list(reasons),
    }


UNSUPPORTED = judgement(
    "reject", support=2, unsupported=1, reasons=("unsupported_claim", "single_call_generalisation")
)
VAGUE = judgement("reject", specificity=1, reasons=("too_vague",))


def items(admin, tenant):
    with Session(admin) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant})
        return {
            i.id: (i.arm, i.theme_id, i.created_at)
            # The admin connection bypasses RLS, so filter the tenant explicitly.
            for i in session.scalars(
                select(CoachingEvalItem).where(CoachingEvalItem.tenant_id == tenant)
            )
        }


def sample(client, token, window, role="supervisor"):
    return client.post(
        "/api/v1/coaching/evaluations/samples",
        headers=token(role),
        json=window | {"per_arm": 10},
    )


def submit(client, token, item_id, body, role):
    return client.post(
        f"/api/v1/coaching/evaluations/items/{item_id}/reviews", headers=token(role), json=body
    )


def test_blind_double_review_compares_arms_and_measures_agreement(coached):
    client, token, users, agent_calls, unreviewed, peer_call, window, admin, tenant = coached
    assert generate(client, token, window | {"agent_id": users["agent"]}).status_code == 201
    first = sample(client, token, window)
    assert first.status_code == 201, first.text
    # Two grounded themes; one baseline per approved reviewed call (5 agent + 1 peer).
    assert first.json() == {
        "created": {"grounded": 2, "baseline": 6},
        "already_sampled": 0,
        "items_total": 8,
    }
    assert sample(client, token, window).json()["already_sampled"] == 8  # idempotent
    for role in ("agent", "peer"):
        assert sample(client, token, window, role).status_code == 403
        assert (
            client.get("/api/v1/coaching/evaluations/queue", headers=token(role)).status_code == 403
        )
        assert (
            client.get("/api/v1/coaching/evaluations/report", headers=token(role)).status_code
            == 403
        )
    page = client.get("/api/v1/coaching/evaluations/queue", headers=token("supervisor"))
    assert page.status_code == 200
    body = page.json()
    assert body["remaining"] == 8 and len(body["rubric"]["criteria"]) == 5
    raw = page.text.lower()
    # Blind: no arm, plan, generator or theme identifiers; no unreviewed emotion signal.
    for leak in ('"arm"', "plan_id", "generator", "theme_id", "unverified-emotion-marker"):
        assert leak not in raw
    assert unreviewed not in raw
    for item in body["items"]:
        assert item["evidence"] and all(e["passages"] for e in item["evidence"])
    arms = items(admin, tenant)
    # Inconsistent judgement: an unsupported claim that is "accepted" is refused.
    some = body["items"][0]["id"]
    bad = judgement(unsupported=1)
    assert submit(client, token, some, bad, "supervisor").status_code == 422
    # Scripted reviewers: both accept grounded themes; on baseline items the supervisor
    # rejects every one as unsupported and the admin accepts three and finds three vague.
    baseline_ids = sorted(i for i, (arm, *_) in arms.items() if arm == "baseline")
    for item_id, (arm, *_) in arms.items():
        sup = judgement() if arm == "grounded" else UNSUPPORTED
        adm = judgement() if arm == "grounded" else (
            judgement() if baseline_ids.index(item_id) < 3 else VAGUE
        )  # fmt: skip
        assert submit(client, token, item_id, sup, "supervisor").status_code == 201
        receipt = submit(client, token, item_id, adm, "admin")
        assert receipt.status_code == 201 and receipt.json()["reviews_done"] == 2
    assert submit(client, token, some, judgement(), "supervisor").status_code == 409  # once each
    for role in ("supervisor", "admin"):
        done = client.get("/api/v1/coaching/evaluations/queue", headers=token(role)).json()
        assert done["remaining"] == 0 and done["items"] == []
    report = client.get("/api/v1/coaching/evaluations/report", headers=token("admin")).json()
    grounded, baseline = report["arms"]
    assert (grounded["arm"], baseline["arm"]) == ("grounded", "baseline")
    assert grounded["acceptance_rate"] == 1.0 and grounded["factual_support_rate"] == 1.0
    assert grounded["items_flagged_unsupported"] == 0
    assert baseline["acceptance_rate"] == 0.25  # 3 accepts of 12 reviews
    assert baseline["claims_unsupported"] == 6 and baseline["claims_total"] == 24
    assert baseline["factual_support_rate"] == 0.75
    assert baseline["items_flagged_unsupported"] == 6
    assert report["agreement"]["pairs"] == 8 and report["reviewers"] == 2
    assert report["agreement"]["verdict_disagreements"] == 3
    assert report["agreement"]["verdict_percent_agreement"] == 0.625
    assert report["agreement"]["verdict_kappa_ci95"] is not None
    reasons = {r["reason"]: r["count"] for r in report["agreement"]["disagreement_reasons"]}
    assert reasons == {"unsupported_claim": 3, "single_call_generalisation": 3}
    assert any("causal" in c for c in report["caveats"])
    with pytest.raises(DBAPIError), Session(admin) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant})
        session.execute(update(CoachingEvalReview).values(verdict="accept"))


def test_reviewer_confirmed_unsupported_claim_blocks_plan_approval(coached):
    client, token, users, agent_calls, unreviewed, peer_call, window, admin, tenant = coached
    plan = generate(client, token, window | {"agent_id": users["agent"]}).json()
    url = f"/api/v1/coaching/plans/{plan['id']}"
    assert plan["flagged_themes"] == []
    sample(client, token, window)
    i1 = next(i for i, (arm, theme, _) in items(admin, tenant).items() if theme == "i1")
    assert submit(client, token, i1, UNSUPPORTED, "admin").status_code == 201
    assert client.get(url, headers=token("supervisor")).json()["flagged_themes"] == ["i1"]
    approve = {"expected_revision": 1, "action": "approve", "rationale": "Checked every cited call"}
    blocked = client.post(url + "/decisions", headers=token("supervisor"), json=approve)
    assert blocked.status_code == 409  # error bodies are sanitised; flagged_themes explains it
    # Rewording alone does not clear the flag; the revised text must be reviewed again.
    edited = client.patch(
        url,
        headers=token("supervisor"),
        json={
            "expected_revision": 1,
            "rationale": "State only what the cited calls show",
            "themes": [{"theme_id": "i1", "summary": "Clarity scored 2 or lower on 4 calls."}],
        },
    )
    assert edited.json()["flagged_themes"] == ["i1"]
    approve["expected_revision"] = 2
    assert (
        client.post(url + "/decisions", headers=token("supervisor"), json=approve).status_code
        == 409
    )
    assert sample(client, token, window).json()["created"]["grounded"] == 1  # revised wording
    revised = max(
        (i for i, (_, theme, _) in items(admin, tenant).items() if theme == "i1"),
        key=lambda i: items(admin, tenant)[i][2],
    )
    assert revised != i1
    assert submit(client, token, revised, judgement(), "admin").status_code == 201
    assert client.get(url, headers=token("supervisor")).json()["flagged_themes"] == []
    approved = client.post(url + "/decisions", headers=token("supervisor"), json=approve)
    assert approved.status_code == 200 and approved.json()["state"] == "approved"
    # Agents never see evaluation flags.
    assert client.get(url, headers=token("agent")).json()["flagged_themes"] == []
