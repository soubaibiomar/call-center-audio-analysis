"""Coaching plan generation, scoped reads, supervisor edits and decisions (STEP_30)."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any, cast
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from services.api.auth import Principal
from services.api.db.models import (
    Call,
    CallAnnotation,
    CoachingEvalItem,
    CoachingEvalReview,
    CoachingPlan,
    CoachingPlanEvent,
    User,
)
from services.coaching.contracts import (
    CoachingMetrics,
    CoachingPlanSummary,
    CoachingPlanView,
    CoachingRequest,
    EvidenceCallView,
    Grounding,
    PlanDecision,
    PlanEdit,
    PlanEventView,
    ThemeView,
)
from services.reviews.call_contracts import CorrectionPayload, ReviewSnapshot
from src.agents import coaching as engine
from src.security.injection_detector import detect_injection
from src.security.pii_redactor import redact_pii

OPERATORS = {"supervisor", "admin"}


def require_operator(identity: Principal) -> None:
    if identity.role not in OPERATORS:
        raise HTTPException(403)


def _window(start: date, end: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(start, time.min, tzinfo=UTC),
        datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC),
    )


def reviewed_evidence(
    session: Session, tenant: str, agent_ids: list[str], start: date, end: date
) -> tuple[list[engine.EvidenceCall], dict[str, str]]:
    """Approved, non-evaluation reviews of these agents' unexpired calls (newest first)."""
    begin, finish = _window(start, end)
    rows = session.execute(
        select(CallAnnotation, Call.owner_user_id, Call.processed_at)
        .join(
            Call,
            (Call.tenant_id == CallAnnotation.tenant_id) & (Call.id == CallAnnotation.call_id),
        )
        .where(
            CallAnnotation.tenant_id == tenant,
            CallAnnotation.state == "approved",
            # Evaluation-partition reviews stay hidden from supervisors (STEP_24 rule).
            CallAnnotation.partition == "train",
            Call.owner_user_id.in_(agent_ids),
            Call.processed_at >= begin,
            Call.processed_at < finish,
            Call.expires_at > func.now(),
        )
        .order_by(Call.processed_at.desc(), Call.id)
        .limit(engine.MAX_EVIDENCE_CALLS)
    ).all()
    evidence: list[engine.EvidenceCall] = []
    owners: dict[str, str] = {}
    for annotation, owner, processed_at in rows:
        try:
            snapshot = ReviewSnapshot.model_validate(annotation.original)
            correction = CorrectionPayload.model_validate(annotation.payload)
        except ValidationError:
            continue  # malformed historical rows never become evidence
        qa = snapshot.qa_scores
        scores: dict[engine.Dimension, int] = {
            d: int(getattr(qa, d).score) for d in engine.DIMENSIONS
        }
        notes: dict[engine.Dimension, str] = {
            d: redact_pii(getattr(qa, d).justification).redacted_text[:400]
            for d in engine.DIMENSIONS
        }
        evidence.append(
            engine.EvidenceCall(
                call_id=annotation.call_id,
                review_id=annotation.id,
                review_revision=annotation.revision,
                processed_at=processed_at,
                scores=scores,
                justifications=notes,
                human_qa=correction.qa_override.score if correction.qa_override else None,
                verified_outcome=correction.resolution_outcome,
            )
        )
        owners[annotation.call_id] = owner
    return evidence, owners


def _event(
    session: Session, plan: CoachingPlan, identity: Principal, action: str, payload: dict[str, Any]
) -> None:
    session.add(
        CoachingPlanEvent(
            tenant_id=plan.tenant_id,
            plan_id=plan.id,
            actor_id=identity.user_id,
            action=action,
            revision=plan.revision,
            payload=payload,
            payload_digest=engine.digest(payload),
        )
    )
    session.flush()


def generate(
    session: Session, identity: Principal, data: CoachingRequest, coach: engine.Coach
) -> CoachingPlanView:
    require_operator(identity)
    if data.agent_id is not None:
        agent = session.scalar(
            select(User).where(
                User.tenant_id == identity.tenant_id,
                User.id == str(data.agent_id),
                User.enabled.is_(True),
                User.role.in_(["agent", "supervisor", "admin"]),
            )
        )
        if agent is None:
            raise HTTPException(404)
        members = [agent.id]
    else:
        members = list(
            session.scalars(
                select(User.id).where(
                    User.tenant_id == identity.tenant_id,
                    User.team == data.team,
                    User.enabled.is_(True),
                )
            )
        )
        if not members:
            raise HTTPException(404)
    evidence, owners = reviewed_evidence(
        session, identity.tenant_id, members, data.date_from, data.date_to
    )
    result = engine.generate(evidence, coach)
    plan = CoachingPlan(
        tenant_id=identity.tenant_id,
        scope_type="agent" if data.agent_id else "team",
        agent_user_id=str(data.agent_id) if data.agent_id else None,
        team=data.team,
        window_start=data.date_from,
        window_end=data.date_to,
        state="draft",
        revision=1,
        generator=result.generator[:60],
        model_id=result.model_id,
        prompt_revision=result.prompt_revision,
        content={
            "themes": [t.model_dump(mode="json") for t in result.themes],
            "abstain_reason": result.abstain_reason,
            "patterns": [p.model_dump(mode="json") for p in result.patterns],
        },
        evidence=[e.model_dump(mode="json") | {"agent_id": owners[e.call_id]} for e in evidence],
        evidence_digest=result.evidence_digest,
        grounding=result.grounding.model_dump(mode="json"),
        created_by=identity.user_id,
    )
    session.add(plan)
    session.flush()
    _event(
        session,
        plan,
        identity,
        "generated",
        {
            "evidence_call_ids": [e.call_id for e in evidence],
            "evidence_digest": result.evidence_digest,
            "themes": [t.theme_id for t in result.themes],
            "grounding": result.grounding.model_dump(mode="json"),
            "generator": result.generator,
            "prompt_revision": result.prompt_revision,
        },
    )
    return view(session, identity, plan)


def _get(
    session: Session, identity: Principal, plan_id: str, *, lock: bool = False
) -> CoachingPlan:
    query = select(CoachingPlan).where(
        CoachingPlan.tenant_id == identity.tenant_id, CoachingPlan.id == plan_id
    )
    if lock:
        query = query.with_for_update()
    plan = session.scalar(query)
    if plan is None or not visible(identity, plan):
        raise HTTPException(404)
    return plan


def visible(identity: Principal, plan: CoachingPlan) -> bool:
    """Operators see the tenant; an agent sees only their own approved individual plan."""
    if identity.role in OPERATORS:
        return True
    return (
        identity.role == "agent"
        and plan.scope_type == "agent"
        and plan.agent_user_id == identity.user_id
        and plan.state == "approved"
    )


def flagged_themes(session: Session, plan: CoachingPlan) -> list[str]:
    """Themes whose most recent *reviewed* evaluation item has an unsupported-claim rejection.

    Rewording a theme does not clear the flag by itself: the old reviewed item stays the
    latest reviewed one until the revised wording is sampled and reviewed again.
    """
    rows = session.execute(
        select(
            CoachingEvalItem.theme_id,
            CoachingEvalItem.id,
            CoachingEvalItem.created_at,
            CoachingEvalReview.verdict,
            CoachingEvalReview.reasons,
        )
        .join(
            CoachingEvalReview,
            (CoachingEvalReview.tenant_id == CoachingEvalItem.tenant_id)
            & (CoachingEvalReview.item_id == CoachingEvalItem.id),
        )
        .where(
            CoachingEvalItem.tenant_id == plan.tenant_id,
            CoachingEvalItem.plan_id == plan.id,
        )
    ).all()
    latest: dict[str, tuple[datetime, str]] = {}
    flags: dict[str, bool] = {}
    for theme_id, item_id, created_at, verdict, reasons in rows:
        if theme_id not in latest or (created_at, item_id) > latest[theme_id]:
            latest[theme_id] = (created_at, item_id)
        flags[item_id] = flags.get(item_id, False) or (
            verdict == "reject" and "unsupported_claim" in reasons
        )
    current = {t["theme_id"] for t in plan.content.get("themes", [])}
    return sorted(t for t, (_, item) in latest.items() if flags[item] and t in current)


def view(session: Session, identity: Principal, plan: CoachingPlan) -> CoachingPlanView:
    evidence = plan.evidence
    current = {
        row.id: row
        for row in session.scalars(
            select(CallAnnotation).where(
                CallAnnotation.tenant_id == plan.tenant_id,
                CallAnnotation.id.in_([e["review_id"] for e in evidence]),
            )
        )
    }

    def still(e: dict[str, Any]) -> bool:
        row = current.get(e["review_id"])
        return bool(row and row.state == "approved" and row.revision == e["review_revision"])

    name = None
    if plan.agent_user_id:
        name = session.scalar(
            select(User.display_name).where(
                User.tenant_id == plan.tenant_id, User.id == plan.agent_user_id
            )
        )
    return CoachingPlanView(
        id=UUID(plan.id),
        scope_type=cast(Any, plan.scope_type),
        agent_id=UUID(plan.agent_user_id) if plan.agent_user_id else None,
        agent_name=name,
        team=plan.team,
        window_start=plan.window_start,
        window_end=plan.window_end,
        state=cast(Any, plan.state),
        revision=plan.revision,
        generator=plan.generator,
        model_id=plan.model_id,
        prompt_revision=plan.prompt_revision,
        abstain_reason=plan.content.get("abstain_reason"),
        themes=[ThemeView.model_validate(t) for t in plan.content.get("themes", [])],
        evidence=[
            EvidenceCallView(
                call_id=UUID(e["call_id"]),
                agent_id=UUID(e["agent_id"]),
                processed_at=e["processed_at"],
                scores=e["scores"],
                justifications=e["justifications"],
                human_qa=e.get("human_qa"),
                verified_outcome=e.get("verified_outcome"),
                still_approved=still(e),
            )
            for e in evidence
        ],
        evidence_digest=plan.evidence_digest,
        evidence_current=all(still(e) for e in evidence),
        grounding=Grounding.model_validate(plan.grounding),
        created_by=UUID(plan.created_by),
        created_at=plan.created_at,
        decided_by=UUID(plan.decided_by) if plan.decided_by else None,
        decided_at=plan.decided_at,
        decision_rationale=plan.decision_rationale,
        flagged_themes=flagged_themes(session, plan) if identity.role in OPERATORS else [],
    )


def get(session: Session, identity: Principal, plan_id: str) -> CoachingPlanView:
    return view(session, identity, _get(session, identity, plan_id))


def listing(
    session: Session, identity: Principal, agent_id: str | None, team: str | None
) -> list[CoachingPlanSummary]:
    query = select(CoachingPlan).where(CoachingPlan.tenant_id == identity.tenant_id)
    if identity.role not in OPERATORS:
        query = query.where(
            CoachingPlan.scope_type == "agent",
            CoachingPlan.agent_user_id == identity.user_id,
            CoachingPlan.state == "approved",
        )
    if agent_id:
        query = query.where(CoachingPlan.agent_user_id == agent_id)
    if team:
        query = query.where(CoachingPlan.team == team)
    plans = list(session.scalars(query.order_by(CoachingPlan.created_at.desc()).limit(100)))
    names: dict[str, str] = {
        str(user_id): str(name)
        for user_id, name in session.execute(
            select(User.id, User.display_name).where(
                User.tenant_id == identity.tenant_id,
                User.id.in_([p.agent_user_id for p in plans if p.agent_user_id]),
            )
        ).all()
    }
    return [
        CoachingPlanSummary(
            id=UUID(p.id),
            scope_type=cast(Any, p.scope_type),
            agent_id=UUID(p.agent_user_id) if p.agent_user_id else None,
            agent_name=names.get(p.agent_user_id) if p.agent_user_id else None,
            team=p.team,
            window_start=p.window_start,
            window_end=p.window_end,
            state=cast(Any, p.state),
            themes=len(p.content.get("themes", [])),
            abstained=bool(p.content.get("abstain_reason")),
            created_at=p.created_at,
        )
        for p in plans
    ]


def _checked(text: str | None) -> str | None:
    if text is None:
        return None
    if engine.EMOTION.search(text):
        raise HTTPException(422, "Coaching text cannot rely on emotion inference")
    if detect_injection(text).injection_detected:
        raise HTTPException(422)
    return redact_pii(text).redacted_text


def edit(session: Session, identity: Principal, plan_id: str, data: PlanEdit) -> CoachingPlanView:
    require_operator(identity)
    plan = _get(session, identity, plan_id, lock=True)
    if plan.revision != data.expected_revision:
        raise HTTPException(409)
    if plan.state == "rejected":
        raise HTTPException(409)
    themes = {t["theme_id"]: dict(t) for t in plan.content.get("themes", [])}
    changes: list[dict[str, str]] = []
    for change in data.themes:
        theme = themes.get(change.theme_id)
        if theme is None:
            raise HTTPException(404)
        text_change = change.remove or any(
            v is not None for v in (change.title, change.summary, change.suggested_exercise)
        )
        if plan.state == "approved" and text_change:
            raise HTTPException(409)  # approved wording is locked; only task progress moves
        if change.remove:
            themes.pop(change.theme_id)
            changes.append({"theme_id": change.theme_id, "field": "removed"})
            continue
        for field in ("title", "summary", "suggested_exercise"):
            value = getattr(change, field)
            if value is not None and value != theme.get(field):
                theme[field] = _checked(value)
                changes.append({"theme_id": change.theme_id, "field": field})
        if change.task_status is not None:
            if theme.get("task_status") is None:
                raise HTTPException(422)
            if theme["task_status"] != change.task_status:
                theme["task_status"] = change.task_status
                changes.append(
                    {
                        "theme_id": change.theme_id,
                        "field": "task_status",
                        "value": change.task_status,
                    }  # fmt: skip
                )
        themes[change.theme_id] = theme
    if not changes:
        return view(session, identity, plan)
    before = engine.digest(plan.content)
    plan.content = plan.content | {"themes": list(themes.values())}
    plan.revision += 1
    plan.updated_at = datetime.now(UTC)
    _event(
        session,
        plan,
        identity,
        "edited",
        {
            "rationale": redact_pii(data.rationale).redacted_text,
            "changes": changes,
            "content_before": before,
            "content_after": engine.digest(plan.content),
        },
    )
    return view(session, identity, plan)


def decide(
    session: Session, identity: Principal, plan_id: str, data: PlanDecision
) -> CoachingPlanView:
    require_operator(identity)
    plan = _get(session, identity, plan_id, lock=True)
    if plan.revision != data.expected_revision:
        raise HTTPException(409)
    if plan.state != "draft":
        raise HTTPException(409)
    if data.action == "approve" and not plan.content.get("themes"):
        raise HTTPException(422)  # nothing grounded to approve; reject or regenerate
    if data.action == "approve" and (flagged := flagged_themes(session, plan)):
        raise HTTPException(
            409,
            f"Reviewers found unsupported claims in {', '.join(flagged)}: "
            "remove them, or revise and have them reviewed again",
        )
    plan.state = "approved" if data.action == "approve" else "rejected"
    plan.decided_by = identity.user_id
    plan.decided_at = datetime.now(UTC)
    plan.decision_rationale = redact_pii(data.rationale).redacted_text
    plan.revision += 1
    plan.updated_at = plan.decided_at
    _event(
        session,
        plan,
        identity,
        data.action,
        {"rationale": plan.decision_rationale, "content": engine.digest(plan.content)},
    )
    return view(session, identity, plan)


def history(session: Session, identity: Principal, plan_id: str) -> list[PlanEventView]:
    plan = _get(session, identity, plan_id)
    events = session.scalars(
        select(CoachingPlanEvent)
        .where(
            CoachingPlanEvent.tenant_id == plan.tenant_id,
            CoachingPlanEvent.plan_id == plan.id,
        )
        .order_by(CoachingPlanEvent.revision)
    )
    return [
        PlanEventView(
            revision=e.revision,
            action=e.action,
            actor_id=UUID(e.actor_id),
            created_at=e.created_at,
            rationale=e.payload.get("rationale"),
            changes=[
                {k: str(v) for k, v in change.items()} for change in e.payload.get("changes", [])
            ],
        )
        for e in events
    ]


def metrics(session: Session, identity: Principal) -> CoachingMetrics:
    require_operator(identity)
    plans = list(
        session.scalars(select(CoachingPlan).where(CoachingPlan.tenant_id == identity.tenant_id))
    )
    decided = [p for p in plans if p.state != "draft"]
    approved = sum(p.state == "approved" for p in decided)
    proposed = sum(int(p.grounding.get("proposed", 0)) for p in plans)
    accepted = sum(int(p.grounding.get("accepted", 0)) for p in plans)
    hours = sorted(
        (p.decided_at - p.created_at).total_seconds() / 3600
        for p in decided
        if p.decided_at is not None
    )

    def rank(q: int) -> float | None:
        return round(hours[max(1, -(-q * len(hours) // 100)) - 1], 3) if hours else None

    return CoachingMetrics(
        plans=len(plans),
        abstained=sum(bool(p.content.get("abstain_reason")) for p in plans),
        drafts=sum(p.state == "draft" for p in plans),
        approved=approved,
        rejected=len(decided) - approved,
        approval_rate=round(approved / len(decided), 4) if decided else None,
        themes_proposed=proposed,
        themes_accepted=accepted,
        evidence_support_rate=round(accepted / proposed, 4) if proposed else None,
        review_hours_p50=rank(50),
        review_hours_p95=rank(95),
        decisions=len(decided),
    )
