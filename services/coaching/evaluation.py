"""Blind double review of coaching text against evidence, and its quality report (STEP_31).

Two arms are sampled into frozen, append-only items:

* ``grounded``: themes of STEP_30 coaching plans, with the reviewed calls they cite;
* ``baseline``: the upstream per-call follow-up (communication-clarity justification plus the
  agent's action items from one call's AI report), with that call's reviewed evidence.

Reviewers see neither the arm nor each other's judgements. Each item takes at most two
reviews from distinct operators; the report compares arms and measures agreement.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from services.api.auth import Principal
from services.api.db.models import (
    Call,
    CallAnnotation,
    CoachingEvalItem,
    CoachingEvalReview,
    CoachingPlan,
)
from services.coaching.eval_contracts import (
    AgreementView,
    ArmView,
    EvalEvidence,
    EvalReport,
    QueueItem,
    QueuePage,
    ReasonView,
    ReviewReceipt,
    ReviewSubmit,
    RubricCriterionView,
    RubricView,
    SampleRequest,
    SampleResult,
)
from services.coaching.service import _window, require_operator
from services.reviews.call_contracts import CorrectionPayload, ReviewSnapshot
from src.agents import coaching as engine
from src.agents import coaching_eval as rubric
from src.database.models import CallRecord
from src.graph.state import CallReport
from src.security.injection_detector import detect_injection
from src.security.pii_redactor import redact_pii

REVIEWS_PER_ITEM = 2
PASSAGES_PER_CALL = 6


def rubric_view() -> RubricView:
    return RubricView(
        criteria=[
            RubricCriterionView(
                key=key,
                question=spec["question"],
                anchors={k: v for k, v in spec.items() if k != "question"},
            )
            for key, spec in rubric.RUBRIC.items()
        ],
        reasons=[ReasonView(code=c, label=label) for c, label in rubric.REASON_LABELS.items()],
        failing_at_or_below=rubric.LOW,
    )


def _clean(value: str, limit: int) -> str:
    return redact_pii(value).redacted_text[:limit]


def _evidence(annotation: CallAnnotation, processed_at: datetime) -> dict[str, Any] | None:
    """Reviewed evidence for one call: rubric notes plus reviewer-corrected passages."""
    try:
        snapshot = ReviewSnapshot.model_validate(annotation.original)
        correction = CorrectionPayload.model_validate(annotation.payload)
    except ValidationError:
        return None
    qa = snapshot.qa_scores
    return {
        "call_id": annotation.call_id,
        "processed_at": processed_at.isoformat(),
        "scores": {d: int(getattr(qa, d).score) for d in engine.DIMENSIONS},
        "justifications": {d: _clean(getattr(qa, d).justification, 300) for d in engine.DIMENSIONS},
        "passages": [
            f"{s.speaker_role}: {_clean(s.text, 240)}"
            for s in correction.segments[:PASSAGES_PER_CALL]
        ],
    }


def _approved_reviews(
    session: Session, tenant: str, call_ids: list[str] | None, begin: datetime, end: datetime
) -> list[tuple[CallAnnotation, str, datetime, str]]:
    query = (
        select(CallAnnotation, Call.owner_user_id, Call.processed_at, Call.legacy_call_id)
        .join(
            Call,
            (Call.tenant_id == CallAnnotation.tenant_id) & (Call.id == CallAnnotation.call_id),
        )
        .where(
            CallAnnotation.tenant_id == tenant,
            CallAnnotation.state == "approved",
            CallAnnotation.partition == "train",  # evaluation partition stays hidden (STEP_24)
            Call.expires_at > func.now(),
        )
        .order_by(Call.processed_at.desc(), Call.id)
    )
    if call_ids is not None:
        query = query.where(CallAnnotation.call_id.in_(call_ids))
    else:
        query = query.where(Call.processed_at >= begin, Call.processed_at < end)
    return [(a, o, p, legacy) for a, o, p, legacy in session.execute(query).all()]


def _add(
    session: Session,
    identity: Principal,
    existing: set[tuple[str, str]],
    *,
    arm: str,
    source_key: str,
    content: dict[str, Any],
    evidence: list[dict[str, Any]],
    agent: str | None,
    plan_id: str | None = None,
    theme_id: str | None = None,
    call_id: str | None = None,
) -> bool:
    digest = engine.digest({"content": content, "evidence": [e["call_id"] for e in evidence]})
    if (source_key, digest) in existing:
        return False
    session.add(
        CoachingEvalItem(
            tenant_id=identity.tenant_id,
            arm=arm,
            source_key=source_key,
            plan_id=plan_id,
            theme_id=theme_id,
            call_id=call_id,
            agent_user_id=agent,
            content=content,
            evidence=evidence,
            content_digest=digest,
            created_by=identity.user_id,
        )
    )
    existing.add((source_key, digest))
    return True


def sample(session: Session, identity: Principal, data: SampleRequest) -> SampleResult:
    require_operator(identity)
    begin, end = _window(data.date_from, data.date_to)
    existing = {
        (k, d)
        for k, d in session.execute(
            select(CoachingEvalItem.source_key, CoachingEvalItem.content_digest).where(
                CoachingEvalItem.tenant_id == identity.tenant_id
            )
        ).all()
    }
    created = {"grounded": 0, "baseline": 0}
    skipped = 0
    plans = session.scalars(
        select(CoachingPlan)
        .where(
            CoachingPlan.tenant_id == identity.tenant_id,
            CoachingPlan.window_end >= data.date_from,
            CoachingPlan.window_start <= data.date_to,
        )
        .order_by(CoachingPlan.created_at.desc(), CoachingPlan.id)
    )
    for plan in plans:
        for theme in plan.content.get("themes", []):
            if created["grounded"] >= data.per_arm:
                break
            cited = [str(c) for c in theme["cited_call_ids"]]
            rows = _approved_reviews(session, identity.tenant_id, cited, begin, end)
            evidence = [e for a, _, p, _ in rows if (e := _evidence(a, p)) is not None]
            if not evidence:
                continue
            content = {k: theme.get(k) for k in ("title", "summary", "suggested_exercise")}
            added = _add(
                session,
                identity,
                existing,
                arm="grounded",
                source_key=f"plan:{plan.id}:{theme['theme_id']}",
                content=content,
                evidence=evidence,
                agent=plan.agent_user_id,
                plan_id=plan.id,
                theme_id=theme["theme_id"],
            )
            created["grounded"] += added
            skipped += not added
    for annotation, owner, processed_at, legacy in _approved_reviews(
        session, identity.tenant_id, None, begin, end
    ):
        if created["baseline"] >= data.per_arm:
            break
        record = session.scalar(select(CallRecord).where(CallRecord.call_id == legacy))
        evidence_row = _evidence(annotation, processed_at)
        if record is None or record.report_json is None or evidence_row is None:
            continue
        try:
            report = CallReport.model_validate_json(record.report_json)
        except ValidationError:
            continue
        # Exactly what the upstream per-call coaching view showed: the clarity justification
        # and the agent's action items from one AI report, without multi-call aggregation.
        actions = [a.description for a in report.summary.action_items if a.owner == "agent"]
        content = {
            "title": "Call follow-up",
            "summary": _clean(report.qa_scores.communication_clarity.justification, 600),
            "suggested_exercise": _clean("; ".join(actions), 600) if actions else None,
        }
        added = _add(
            session,
            identity,
            existing,
            arm="baseline",
            source_key=f"call:{annotation.call_id}",
            content=content,
            evidence=[evidence_row],
            agent=owner,
            call_id=annotation.call_id,
        )
        created["baseline"] += added
        skipped += not added
    session.flush()
    total = session.scalar(
        select(func.count())
        .select_from(CoachingEvalItem)
        .where(CoachingEvalItem.tenant_id == identity.tenant_id)
    )
    return SampleResult(created=created, already_sampled=skipped, items_total=int(total or 0))


def queue(session: Session, identity: Principal, limit: int = 20) -> QueuePage:
    """Items this reviewer has not judged and that still need a review, blinded."""
    require_operator(identity)
    counts = (
        select(CoachingEvalReview.item_id, func.count().label("n"))
        .where(CoachingEvalReview.tenant_id == identity.tenant_id)
        .group_by(CoachingEvalReview.item_id)
        .subquery()
    )
    mine = select(CoachingEvalReview.item_id).where(
        CoachingEvalReview.tenant_id == identity.tenant_id,
        CoachingEvalReview.reviewer_id == identity.user_id,
    )
    base = (
        select(CoachingEvalItem, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.item_id == CoachingEvalItem.id)
        .where(
            CoachingEvalItem.tenant_id == identity.tenant_id,
            CoachingEvalItem.id.not_in(mine),
            func.coalesce(counts.c.n, 0) < REVIEWS_PER_ITEM,
        )
    )
    remaining = session.scalar(select(func.count()).select_from(base.subquery()))
    # md5(id) interleaves the two arms in a stable order that reveals nothing about them.
    rows = session.execute(base.order_by(func.md5(CoachingEvalItem.id)).limit(limit)).all()
    return QueuePage(
        items=[
            QueueItem(
                id=UUID(item.id),
                title=item.content["title"],
                summary=item.content["summary"],
                suggested_exercise=item.content.get("suggested_exercise"),
                evidence=[EvalEvidence.model_validate(e) for e in item.evidence],
                reviews_done=int(done),
            )
            for item, done in rows
        ],
        remaining=int(remaining or 0),
        rubric=rubric_view(),
    )


def submit(
    session: Session, identity: Principal, item_id: str, data: ReviewSubmit
) -> ReviewReceipt:
    require_operator(identity)
    # Serialise reviews of one item without UPDATE rights: a transaction-scoped advisory lock.
    key = int.from_bytes(hashlib.sha256(item_id.encode()).digest()[:8], "big", signed=True)
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": key})
    item = session.scalar(
        select(CoachingEvalItem).where(
            CoachingEvalItem.tenant_id == identity.tenant_id, CoachingEvalItem.id == item_id
        )
    )
    if item is None:
        raise HTTPException(404)
    reviewers = list(
        session.scalars(
            select(CoachingEvalReview.reviewer_id).where(
                CoachingEvalReview.tenant_id == identity.tenant_id,
                CoachingEvalReview.item_id == item_id,
            )
        )
    )
    if identity.user_id in reviewers:
        raise HTTPException(409, "You already reviewed this item")
    if len(reviewers) >= REVIEWS_PER_ITEM:
        raise HTTPException(409, "This item already has its two independent reviews")
    comment = None
    if data.comment is not None:
        if detect_injection(data.comment).injection_detected:
            raise HTTPException(422)
        comment = redact_pii(data.comment).redacted_text
    session.add(
        CoachingEvalReview(
            tenant_id=identity.tenant_id,
            item_id=item_id,
            reviewer_id=identity.user_id,
            scores=dict(data.scores),
            claims_total=data.claims_total,
            claims_unsupported=data.claims_unsupported,
            verdict=data.verdict,
            reasons=list(data.reasons),
            comment=comment,
        )
    )
    session.flush()
    return ReviewReceipt(item_id=UUID(item.id), reviews_done=len(reviewers) + 1)


def _records(session: Session, tenant: str) -> tuple[dict[str, str], list[rubric.ReviewRecord]]:
    arms = {
        i: a
        for i, a in session.execute(
            select(CoachingEvalItem.id, CoachingEvalItem.arm).where(
                CoachingEvalItem.tenant_id == tenant
            )
        ).all()
    }
    reviews = session.scalars(
        select(CoachingEvalReview)
        .where(CoachingEvalReview.tenant_id == tenant)
        .order_by(CoachingEvalReview.created_at, CoachingEvalReview.id)
    )
    records = [
        rubric.ReviewRecord.model_validate(
            {
                "item_id": r.item_id,
                "arm": arms[r.item_id],
                "review": {
                    "scores": r.scores,
                    "claims_total": r.claims_total,
                    "claims_unsupported": r.claims_unsupported,
                    "verdict": r.verdict,
                    "reasons": r.reasons,
                },
            }
        )
        for r in reviews
    ]
    return arms, records


def report(session: Session, identity: Principal) -> EvalReport:
    require_operator(identity)
    arms, records = _records(session, identity.tenant_id)
    views = []
    for arm in rubric.ARMS:
        subset = [r for r in records if r.arm == arm]
        summary = rubric.arm_summary(arm, sum(a == arm for a in arms.values()), subset)
        views.append(
            ArmView.model_validate(
                summary | {"agreement": AgreementView.model_validate(rubric.agreement(subset))}
            )
        )
    reviewers = session.scalar(
        select(func.count(func.distinct(CoachingEvalReview.reviewer_id))).where(
            CoachingEvalReview.tenant_id == identity.tenant_id
        )
    )
    return EvalReport(
        rubric=rubric_view(),
        arms=views,
        agreement=AgreementView.model_validate(rubric.agreement(records)),
        reviewers=int(reviewers or 0),
        caveats=list(rubric.CAVEATS),
        generated_at=datetime.now(UTC),
    )
