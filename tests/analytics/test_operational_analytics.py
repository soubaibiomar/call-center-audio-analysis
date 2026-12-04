"""Operational analytics against real PostgreSQL with a hand-computed synthetic dataset.

Window 2026-10-05..09 (UTC). Teams: agent=North, peer=South, empty=unassigned.
Columns: owner, day, status, AI QA, AI label, language, model -> review.

1 agent 05 completed  4.0 resolved   fr  mv1 -> approved resolved, 60 s, 2 h, QA 4.5
2 agent 05 completed  3.0 unresolved fr  mv1 -> approved unresolved, 120 s, 26 h
3 agent 06 flagged    2.0 escalated  ar  mv1 -> submitted only
4 agent 07 failed     -   -          ar  mv1 -> none
5 peer  07 completed  -   resolved   ""  mv2 -> approved unresolved, 30 s, 1 h
6 peer  08 completed  5.0 resolved   en  mv2 -> draft; audio shared with #7
7 empty 08 completed  4.0 escalated  en  mv2 -> approved escalated, 45 s, 3 h; shares #6
8 empty 09 completed  3.5 -          en  -   -> none
"""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import text, update
from sqlalchemy.orm import Session

from services.api.analytics.definitions import CATALOGUE, SEGMENTS
from services.api.db.models import (
    AnalysisJob,
    Call,
    CallAnnotation,
    CallAnnotationEvent,
    ModelVersion,
    User,
)
from services.reviews.call_contracts import CorrectionPayload
from tests.api.test_api import fixture_report
from tests.integration.test_postgresql_persistence import add_report

DAY = date(2026, 10, 5)
WINDOW = {"date_from": "2026-10-05", "date_to": "2026-10-09"}


def at(day: int, hour: int = 9) -> datetime:
    return datetime(2026, 10, day, hour, tzinfo=UTC)


@pytest.fixture
def seeded(api):
    client, token, report, peer, job_id, tenant, other, runtime, admin, users = api
    mv1, mv2 = str(uuid4()), str(uuid4())
    rows = [
        ("agent", 5, "completed", 4.0, "resolved", "fr", mv1),
        ("agent", 5, "completed", 3.0, "unresolved", "fr", mv1),
        ("agent", 6, "flagged_for_review", 2.0, "escalated", "ar", mv1),
        ("agent", 7, "failed", None, None, "ar", mv1),
        ("peer", 7, "completed", None, "resolved", "  ", mv2),
        ("peer", 8, "completed", 5.0, "resolved", "en", mv2),
        ("empty", 8, "completed", 4.0, "escalated", "en", mv2),
        ("empty", 9, "completed", 3.5, None, "en", None),
    ]
    ids = []
    with Session(admin) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant})
        session.add_all(
            [
                ModelVersion(id=mv1, tenant_id=tenant, family="analysis", version="v1"),
                ModelVersion(id=mv2, tenant_id=tenant, family="analysis", version="v2"),
            ]
        )
        session.flush()
        for role, team in (("agent", "North"), ("peer", "South")):
            session.execute(update(User).where(User.id == users[role]).values(team=team))
        for owner, day, status, qa, label, language, model in rows:
            call = add_report(session, fixture_report(), tenant, users[owner])
            call.status, call.qa_score, call.resolution_status = status, qa, label
            call.language, call.model_version_id, call.processed_at = language, model, at(day)
            ids.append(call.id)
        session.flush()

        def review(index, state, outcome=None, seconds=60.0, hours=None, override=None):
            annotation = CallAnnotation(
                tenant_id=tenant,
                call_id=ids[index],
                original={"duration_seconds": seconds},
                original_digest="0" * 64,
                source_digest="1" * 64,
                source_attestation="synthetic analytics fixture",
                group_keys=[f"g{index}"],
                partition="evaluation",
                consent_to_train=False,
                consent_evidence="",
                payload={
                    "segments": [],
                    "qa_override": None if override is None else {"score": override},
                    "resolution_outcome": outcome,
                },
                state=state,
                author_id=users["agent"],
                submitter_id=users["agent"] if state != "draft" else None,
                approver_id=users["supervisor"] if state == "approved" else None,
            )
            session.add(annotation)
            session.flush()
            start = at(rows[index][1], 10)
            events = [("submit", start)] if state != "draft" else []
            if hours is not None:
                events.append(("approve", start + timedelta(hours=hours)))
            for revision, (action, when) in enumerate(events, 2):
                session.add(
                    CallAnnotationEvent(
                        tenant_id=tenant,
                        annotation_id=annotation.id,
                        actor_id=users["supervisor"],
                        action=action,
                        revision=revision,
                        payload={},
                        payload_digest=str(revision) * 64,
                        created_at=when,
                    )
                )

        review(0, "approved", "resolved", 60, 2, override=4.5)
        review(1, "approved", "unresolved", 120, 26)
        review(2, "submitted")
        review(4, "approved", "unresolved", 30, 1)
        review(5, "draft")
        review(6, "approved", "escalated", 45, 3)
        for index in (5, 6):
            session.add(
                AnalysisJob(
                    tenant_id=tenant,
                    owner_user_id=users[rows[index][0]],
                    idempotency_key=f"dup-{index}",
                    fingerprint="f" * 64,
                    audio_sha256="a" * 64,
                    audio_size=1000,
                    status="finished",
                    call_id=ids[index],
                )
            )
    return client, token, ids, users, mv1, mv2, admin, tenant


def summary(client, headers, **params):
    response = client.get("/api/v1/analytics/summary", headers=headers, params=WINDOW | params)
    assert response.status_code == 200, response.text
    body = response.json()
    return body, {m["id"]: m for m in body["metrics"]}


def drill(client, headers, segment, **params):
    response = client.get(
        "/api/v1/analytics/calls",
        headers=headers,
        params=WINDOW | {"segment": segment, "limit": 100} | params,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_metric_formulas_match_hand_computed_values(seeded):
    client, token, *_ = seeded
    body, m = summary(client, token("supervisor"))
    assert (
        m["calls_total"]["value"],
        m["analysed_calls"]["value"],
        m["failed_calls"]["value"],
    ) == (
        8,
        7,
        1,
    )
    assert (m["ai_qa_coverage"]["numerator"], m["ai_qa_coverage"]["denominator"]) == (6, 7)
    assert m["ai_qa_coverage"]["value"] == round(6 / 7, 4)
    assert m["ai_flag_rate"]["value"] == round(1 / 7, 4)
    assert (m["human_review_coverage"]["numerator"], m["human_review_coverage"]["denominator"]) == (
        4,
        7,
    )
    assert m["reviews_in_progress"]["value"] == 2
    assert m["reviewed_audio_minutes"]["value"] == 4.25 and m["reviewed_audio_minutes"]["n"] == 4
    turnaround = m["review_turnaround"]
    assert (turnaround["n"], turnaround["p50"], turnaround["p95"]) == (4, 2.0, 26.0)
    assert (m["ai_resolution_rate"]["numerator"], m["ai_resolution_rate"]["denominator"]) == (3, 6)
    assert m["ai_escalation_rate"]["value"] == round(2 / 6, 4)
    assert (
        m["verified_resolution_rate"]["numerator"],
        m["verified_resolution_rate"]["denominator"],
    ) == (1, 4)
    assert m["verified_escalation_rate"]["value"] == 0.25
    assert m["ai_verified_agreement"]["value"] == 0.75
    assert m["duplicate_audio_calls"]["value"] == 2
    assert m["human_qa_mean"]["value"] == 4.5 and m["human_qa_mean"]["n"] == 1
    # Model-version effect: three versions (v1, v2, unknown) -> no blended AI QA mean.
    assert body["mixed_model_versions"] is True
    assert m["ai_qa_mean"]["value"] is None and "3 model versions" in m["ai_qa_mean"]["note"]
    assert m["ai_resolution_rate"]["source"] == "ai_estimate"
    assert m["verified_resolution_rate"]["source"] == "human_verified"


def test_counts_reconcile_with_drilldown_trend_and_call_list(seeded):
    client, token, ids, *_ = seeded
    headers = token("supervisor")
    body, m = summary(client, headers)
    rec = body["reconciliation"]
    assert rec["calls_total"] == 8 and rec["status_sum_matches"] and rec["trend_sum_matches"]
    assert rec["by_status"] == {"completed": 6, "flagged_for_review": 1, "failed": 1}
    expected = {
        "all": 8,
        "analysed": 7,
        "failed": 1,
        "ai_qa_scored": m["ai_qa_coverage"]["numerator"],
        "flagged": 1,
        "reviewed": m["human_review_coverage"]["numerator"],
        "ai_resolution_known": m["ai_resolution_rate"]["denominator"],
        "ai_resolved": m["ai_resolution_rate"]["numerator"],
        "ai_escalated": 2,
        "verified_known": m["verified_resolution_rate"]["denominator"],
        "verified_resolved": m["verified_resolution_rate"]["numerator"],
    }
    assert set(expected) == set(SEGMENTS)
    for segment, count in expected.items():
        page = drill(client, headers, segment)
        assert page["total"] == count == len(page["items"]), segment
        assert len({item["call_id"] for item in page["items"]}) == count  # no duplicated calls
    # The whole-tenant analytics count equals the existing call list for the same scope.
    today = datetime.now(UTC).date().isoformat()
    whole, _ = summary(client, headers, date_to=today)
    listed = client.get("/api/v1/calls", headers=headers, params={"limit": 1}).json()["total"]
    assert whole["reconciliation"]["calls_total"] == listed == 10
    days = [b["bucket"] for b in body["trend"]]
    assert days == [(DAY + timedelta(days=i)).isoformat() for i in range(5)]
    comparable = {b["bucket"]: b["comparable"] for b in body["trend"]}
    assert comparable["2026-10-07"] is False  # v1 and v2 mixed that day
    assert comparable["2026-10-08"] is True and comparable["2026-10-09"] is True


def test_authorized_scope_and_role_aware_breakdowns(seeded):
    client, token, ids, users, *_ = seeded
    own, m = summary(client, token("agent"))
    assert own["scope"] == "owned_calls" and m["calls_total"]["value"] == 4
    assert own["by_agent"] == [] and own["by_team"] == []
    response = client.get(
        "/api/v1/analytics/summary",
        headers=token("agent"),
        params=WINDOW | {"agent_id": users["peer"]},
    )
    assert response.status_code == 403
    page = drill(client, token("agent"), "all")
    assert {item["agent_id"] for item in page["items"]} == {users["agent"]}
    other_tenant = client.get(
        "/api/v1/analytics/summary", headers=token("supervisor", tenant_id=str(uuid4()))
    )
    assert other_tenant.status_code in {401, 403}
    full, _ = summary(client, token("admin"))
    teams = {row["key"]: row["calls"] for row in full["by_team"]}
    assert teams == {"North": 4, "South": 2, "Unassigned": 2}
    agents = {row["key"]: row["calls"] for row in full["by_agent"]}
    assert agents == {users["agent"]: 4, users["peer"]: 2, users["empty"]: 2}
    languages = {row["key"]: row["calls"] for row in full["by_language"]}
    assert languages == {"fr": 2, "ar": 2, "en": 3, "Unknown": 1}


def test_filters_missing_values_and_model_versions(seeded):
    client, token, ids, users, mv1, mv2, *_ = seeded
    headers = token("supervisor")
    for params, total in [
        ({"team": "North"}, 4),
        ({"team": "Unassigned"}, 2),
        ({"language": "Unknown"}, 1),
        ({"language": "fr"}, 2),
        ({"model_version_id": "unknown"}, 1),
        ({"agent_id": users["peer"]}, 2),
        ({"date_from": "2026-10-05", "date_to": "2026-10-05"}, 2),
    ]:
        assert summary(client, headers, **params)[1]["calls_total"]["value"] == total, params
    v1, m = summary(client, headers, model_version_id=mv1)
    assert v1["mixed_model_versions"] is False and m["ai_qa_mean"]["value"] == 3.0
    versions = {row["key"]: row["calls"] for row in summary(client, headers)[0]["by_model_version"]}
    assert versions == {mv1: 4, mv2: 3, "unknown": 1}
    empty, m = summary(client, headers, date_from="2026-01-01", date_to="2026-01-03")
    assert m["calls_total"]["value"] == 0
    assert m["ai_qa_coverage"]["value"] is None and m["verified_resolution_rate"]["value"] is None
    assert [b["calls"] for b in empty["trend"]] == [0, 0, 0]
    long, _ = summary(client, headers, date_from="2026-06-01", date_to="2026-10-09")
    assert long["bucket"] == "week" and sum(b["calls"] for b in long["trend"]) == 8
    for bad in (
        {"date_from": "2026-10-09", "date_to": "2026-10-05"},
        {"date_from": "2025-01-01", "date_to": "2026-10-09"},
    ):
        response = client.get("/api/v1/analytics/summary", headers=headers, params=bad)
        assert response.status_code == 422
    response = client.get(
        "/api/v1/analytics/calls", headers=headers, params=WINDOW | {"segment": "everything"}
    )
    assert response.status_code == 422


def test_status_change_and_duplicate_joins_do_not_break_totals(seeded):
    client, token, ids, users, mv1, mv2, admin, tenant = seeded
    headers = token("supervisor")
    with Session(admin) as session, session.begin():
        session.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": tenant})
        session.execute(update(Call).where(Call.id == ids[2]).values(status="completed"))
        # A second decision event on an approved review must not double-count anything.
        annotation = session.query(CallAnnotation).filter_by(call_id=ids[0]).one()
        session.add(
            CallAnnotationEvent(
                tenant_id=tenant,
                annotation_id=annotation.id,
                actor_id=users["supervisor"],
                action="approve",
                revision=9,
                payload={},
                payload_digest="9" * 64,
                created_at=at(5, 13),
            )
        )
    body, m = summary(client, headers)
    assert m["calls_total"]["value"] == 8 and m["analysed_calls"]["value"] == 7
    assert m["ai_flag_rate"]["numerator"] == 0
    assert body["reconciliation"]["by_status"] == {"completed": 7, "failed": 1}
    assert m["human_review_coverage"]["numerator"] == 4
    assert m["review_turnaround"]["n"] == 4  # one row per review, latest decision used


def test_verified_outcome_contract_and_catalogue_documentation():
    payload = {"segments": [{"segment_index": 0, "text": "x", "speaker_role": "Agent",
                             "uncertain": False}]}  # fmt: skip
    assert CorrectionPayload.model_validate(payload).resolution_outcome is None
    assert (
        CorrectionPayload.model_validate(
            payload | {"resolution_outcome": "escalated"}
        ).resolution_outcome
        == "escalated"
    )
    with pytest.raises(ValidationError):
        CorrectionPayload.model_validate(payload | {"resolution_outcome": "probably"})
    from pathlib import Path

    document = Path("docs/analytics/METRIC_DEFINITIONS.md").read_text(encoding="utf-8")
    for metric in CATALOGUE:
        assert f"`{metric.id}`" in document, metric.id


def test_verified_outcome_flows_from_review_api_to_analytics_only_after_approval(api):
    """End to end through the real review endpoints (STEP_24 workflow + STEP_29 field)."""
    from tests.reviews.test_call_reviews import decide, edit, enroll

    client, token = api[0], api[1]
    today = datetime.now(UTC).date().isoformat()
    window = {"date_from": today, "date_to": today}

    def verified():
        body = client.get(
            "/api/v1/analytics/summary", headers=token("supervisor"), params=window
        ).json()
        return {m["id"]: m for m in body["metrics"]}["verified_resolution_rate"]

    item = edit(api, enroll(api), resolution_outcome="resolved")
    assert item["payload"]["resolution_outcome"] == "resolved"
    assert verified()["denominator"] == 0  # a draft is not verification
    submitted = decide(api, item)
    assert submitted.status_code == 200
    assert verified()["denominator"] == 0  # nor is a submission
    approved = decide(api, submitted.json(), "approve", "admin")
    assert approved.status_code == 200, approved.text
    after = verified()
    assert (after["numerator"], after["denominator"], after["value"]) == (1, 1, 1.0)
