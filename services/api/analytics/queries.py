"""PostgreSQL aggregation for operational analytics (STEP_29).

Every query starts from ``call_rows``: exactly one row per call (the declared grain) after the
verified tenant/owner scope and the user's filters. The review annotation is joined on its
unique ``(tenant_id, call_id)`` key, so joins can never duplicate a call. Ratios are built
with ``COUNT(*) FILTER (WHERE ...)`` over that single population, which keeps numerators and
denominators consistent by construction.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Date,
    Float,
    Select,
    Subquery,
    and_,
    case,
    distinct,
    false,
    func,
    select,
    true,
)
from sqlalchemy.orm import Session, aliased

from services.api.analytics.contracts import (
    AnalyticsCallRow,
    AnalyticsFilters,
    BreakdownRow,
    TrendBucket,
)
from services.api.auth import Principal
from services.api.db.models import (
    AnalysisJob,
    Call,
    CallAnnotation,
    CallAnnotationEvent,
    ModelVersion,
    User,
)

ANALYSED = ("completed", "flagged_for_review")
AI_LABELS = ("resolved", "unresolved", "escalated")
UNKNOWN_LANGUAGE, UNASSIGNED_TEAM, UNKNOWN_MODEL = "Unknown", "Unassigned", "unknown"


def window(filters: AnalyticsFilters) -> tuple[datetime, datetime]:
    """Inclusive UTC dates -> [start, end) timestamps."""
    start = datetime.combine(filters.date_from, time.min, tzinfo=UTC)
    end = datetime.combine(filters.date_to + timedelta(days=1), time.min, tzinfo=UTC)
    return start, end


def call_rows(
    identity: Principal,
    filters: AnalyticsFilters,
    call_query: Callable[[Principal], Select[tuple[Call]]],
) -> Subquery:
    owner = aliased(User)
    approved = CallAnnotation.state == "approved"
    language = func.coalesce(func.nullif(func.trim(Call.language), ""), UNKNOWN_LANGUAGE)
    start, end = window(filters)
    # Apply the verified scope's own predicates (tenant, and owner for agents) directly to
    # ``calls``. ``calls.id IN (scoped subquery)`` was planned as a per-row subplan for the
    # owner-filtered agent scope: 365-day agent p95 was 19.6 s on 20,000 calls (STEP_29).
    scope = call_query(identity).whereclause
    if scope is None:
        raise ValueError("Call scope must constrain at least the tenant")
    query = (
        select(
            Call.id.label("call_id"),
            Call.processed_at.label("processed_at"),
            Call.owner_user_id.label("agent_id"),
            owner.display_name.label("agent_name"),
            owner.team.label("team"),
            language.label("language"),
            Call.status.label("status"),
            Call.qa_score.label("qa_score"),
            Call.resolution_status.label("resolution_status"),
            Call.model_version_id.label("model_version_id"),
            CallAnnotation.state.label("review_state"),
            case((approved, CallAnnotation.payload["resolution_outcome"].astext)).label(
                "verified_outcome"
            ),
            case(
                (approved, CallAnnotation.payload["qa_override"]["score"].astext.cast(Float))
            ).label("human_qa"),
            case((approved, CallAnnotation.original["duration_seconds"].astext.cast(Float))).label(
                "reviewed_seconds"
            ),
        )
        .select_from(Call)
        .join(owner, and_(owner.tenant_id == Call.tenant_id, owner.id == Call.owner_user_id))
        .outerjoin(
            CallAnnotation,
            and_(CallAnnotation.tenant_id == Call.tenant_id, CallAnnotation.call_id == Call.id),
        )
        .where(
            scope,
            Call.processed_at >= start,
            Call.processed_at < end,
        )
    )
    if filters.language is not None:
        query = query.where(language == filters.language)
    if filters.team is not None:
        query = query.where(
            owner.team.is_(None) if filters.team == UNASSIGNED_TEAM else owner.team == filters.team
        )
    if filters.agent_id is not None:
        query = query.where(Call.owner_user_id == str(filters.agent_id))
    if filters.model_version_id is not None:
        query = query.where(
            Call.model_version_id.is_(None)
            if filters.model_version_id == UNKNOWN_MODEL
            else Call.model_version_id == filters.model_version_id
        )
    return query.subquery("call_rows")


def _measures(rows: Subquery) -> dict[str, ColumnElement[Any]]:
    c = rows.c
    analysed = c.status.in_(ANALYSED)
    verified = analysed & c.verified_outcome.in_(AI_LABELS)
    ai_known = analysed & c.resolution_status.in_(AI_LABELS)

    def count(condition: ColumnElement[bool] | None = None) -> ColumnElement[Any]:
        return func.count().filter(condition) if condition is not None else func.count()

    return {
        "calls": count(),
        "analysed": count(analysed),
        "failed": count(c.status == "failed"),
        "flagged": count(c.status == "flagged_for_review"),
        "ai_qa_scored": count(analysed & c.qa_score.is_not(None)),
        "reviewed": count(analysed & (c.review_state == "approved")),
        "in_progress": count(c.review_state.in_(("draft", "submitted"))),
        "ai_resolution_known": count(ai_known),
        "ai_resolved": count(ai_known & (c.resolution_status == "resolved")),
        "ai_escalated": count(ai_known & (c.resolution_status == "escalated")),
        "verified_known": count(verified),
        "verified_resolved": count(verified & (c.verified_outcome == "resolved")),
        "verified_escalated": count(verified & (c.verified_outcome == "escalated")),
        "agreement_known": count(verified & ai_known),
        "agreement": count(verified & ai_known & (c.resolution_status == c.verified_outcome)),
        "reviewed_seconds": func.coalesce(
            func.sum(c.reviewed_seconds).filter(analysed & (c.review_state == "approved")), 0.0
        ),
        "ai_qa_mean": func.avg(c.qa_score).filter(analysed),
        "human_qa_mean": func.avg(c.human_qa).filter(analysed),
        "human_qa_n": count(analysed & c.human_qa.is_not(None)),
        "model_versions": func.count(distinct(func.coalesce(c.model_version_id, UNKNOWN_MODEL))),
    }


def totals(session: Session, rows: Subquery) -> dict[str, Any]:
    measures = _measures(rows)
    values = session.execute(select(*[m.label(k) for k, m in measures.items()])).one()
    return dict(values._mapping)


def by_status(session: Session, rows: Subquery) -> dict[str, int]:
    return {
        str(status): int(count)
        for status, count in session.execute(
            select(rows.c.status, func.count()).group_by(rows.c.status)
        )
    }


def _row(key: str, label: str, values: dict[str, Any]) -> BreakdownRow:
    return BreakdownRow(
        key=key,
        label=label,
        calls=values["calls"],
        analysed=values["analysed"],
        ai_qa_scored=values["ai_qa_scored"],
        reviewed=values["reviewed"],
        ai_resolution_known=values["ai_resolution_known"],
        ai_resolved=values["ai_resolved"],
        verified_known=values["verified_known"],
        verified_resolved=values["verified_resolved"],
        ai_qa_mean=None if values["ai_qa_mean"] is None else round(float(values["ai_qa_mean"]), 3),
        model_versions=values["model_versions"],
    )


def breakdown(session: Session, rows: Subquery, dimension: str) -> list[BreakdownRow]:
    c = rows.c
    if dimension == "agent":
        keys: list[ColumnElement[Any]] = [c.agent_id, c.agent_name]
    elif dimension == "team":
        keys = [func.coalesce(c.team, UNASSIGNED_TEAM)]
    elif dimension == "language":
        keys = [c.language]
    elif dimension == "model_version":
        keys = [func.coalesce(c.model_version_id, UNKNOWN_MODEL)]
    else:
        raise ValueError(dimension)
    measures = _measures(rows)
    labelled = [key.label(f"k{i}") for i, key in enumerate(keys)]
    result = session.execute(
        select(*labelled, *[m.label(k) for k, m in measures.items()])
        .group_by(*keys)
        .order_by(func.count().desc(), *keys)
    ).all()
    names: dict[str, str] = {}
    if dimension == "model_version":
        names = {
            row.id: f"{row.family} {row.version}"
            for row in session.execute(
                select(ModelVersion.id, ModelVersion.family, ModelVersion.version)
            )
        }
    output = []
    for row in result:
        values = dict(row._mapping)
        key = str(values["k0"])
        label = str(values.get("k1") or names.get(key, key))
        output.append(_row(key, label, values))
    return output


def trend(
    session: Session, rows: Subquery, filters: AnalyticsFilters, bucket: str
) -> list[TrendBucket]:
    local = func.timezone("UTC", rows.c.processed_at)
    expression = local.cast(Date) if bucket == "day" else func.date_trunc("week", local).cast(Date)
    measures = _measures(rows)
    found = {
        row.bucket: dict(row._mapping)
        for row in session.execute(
            select(expression.label("bucket"), *[m.label(k) for k, m in measures.items()]).group_by(
                expression
            )
        )
    }
    first = filters.date_from
    if bucket == "week":
        first -= timedelta(days=first.weekday())  # PostgreSQL weeks start on Monday
    step = timedelta(days=1 if bucket == "day" else 7)
    buckets: list[TrendBucket] = []
    current = first
    empty = {k: 0 for k in measures}
    while current <= filters.date_to:
        values = found.get(current, empty)
        buckets.append(
            TrendBucket(
                bucket=current,
                calls=values["calls"],
                analysed=values["analysed"],
                ai_qa_scored=values["ai_qa_scored"],
                reviewed=values["reviewed"],
                ai_resolution_known=values["ai_resolution_known"],
                ai_resolved=values["ai_resolved"],
                verified_known=values["verified_known"],
                verified_resolved=values["verified_resolved"],
                model_versions=values["model_versions"],
                comparable=values["model_versions"] <= 1,
            )
        )
        current += step
    return buckets


def turnaround_hours(session: Session, rows: Subquery) -> list[float]:
    """First submission -> approving/rejecting decision, per decided review in scope.

    Scope is applied with JOINs to ``call_rows``, not ``IN (subquery)``: under row-level
    security PostgreSQL planned the IN form as a non-hashed subplan, which was quadratic
    (about 10 minutes for 2,000 reviews over 20,000 calls in the STEP_29 benchmark).
    """
    event = CallAnnotationEvent
    submitted = func.min(event.created_at).filter(event.action == "submit")
    decided = func.max(event.created_at).filter(event.action.in_(("approve", "reject")))
    per_review = (
        select(submitted.label("submitted"), decided.label("decided"))
        .select_from(event)
        .join(
            CallAnnotation,
            and_(
                CallAnnotation.tenant_id == event.tenant_id,
                CallAnnotation.id == event.annotation_id,
            ),
        )
        .join(rows, rows.c.call_id == CallAnnotation.call_id)
        .group_by(event.annotation_id)
        .subquery()
    )
    values = session.execute(
        select(func.extract("epoch", per_review.c.decided - per_review.c.submitted) / 3600.0).where(
            per_review.c.submitted.is_not(None),
            per_review.c.decided.is_not(None),
            per_review.c.decided >= per_review.c.submitted,
        )
    ).scalars()
    return [float(v) for v in values]


def duplicate_audio_calls(session: Session, rows: Subquery) -> int:
    """Calls whose submitted audio hash is shared with at least one other call in scope."""
    jobs = (
        select(AnalysisJob.call_id, AnalysisJob.audio_sha256)
        .join(rows, rows.c.call_id == AnalysisJob.call_id)
        .distinct()
        .subquery()
    )
    shared = (
        select(jobs.c.audio_sha256)
        .group_by(jobs.c.audio_sha256)
        .having(func.count(distinct(jobs.c.call_id)) > 1)
        .subquery()
    )
    return int(
        session.scalar(
            select(func.count(distinct(jobs.c.call_id))).join(
                shared, shared.c.audio_sha256 == jobs.c.audio_sha256
            )
        )
        or 0
    )


def segment_condition(rows: Subquery, segment: str) -> ColumnElement[bool]:
    c = rows.c
    analysed = c.status.in_(ANALYSED)
    ai_known = analysed & c.resolution_status.in_(AI_LABELS)
    verified = analysed & c.verified_outcome.in_(AI_LABELS)
    return {
        "all": true(),
        "analysed": analysed,
        "failed": c.status == "failed",
        "ai_qa_scored": analysed & c.qa_score.is_not(None),
        "flagged": c.status == "flagged_for_review",
        "reviewed": analysed & (c.review_state == "approved"),
        "ai_resolution_known": ai_known,
        "ai_resolved": ai_known & (c.resolution_status == "resolved"),
        "ai_escalated": ai_known & (c.resolution_status == "escalated"),
        "verified_known": verified,
        "verified_resolved": verified & (c.verified_outcome == "resolved"),
    }.get(segment, false())


def drilldown(
    session: Session, rows: Subquery, segment: str, limit: int, offset: int
) -> tuple[int, list[AnalyticsCallRow]]:
    condition = segment_condition(rows, segment)
    total = int(session.scalar(select(func.count()).select_from(rows).where(condition)) or 0)
    items = [
        AnalyticsCallRow(
            call_id=row.call_id,
            processed_at=row.processed_at,
            agent_id=row.agent_id,
            agent_name=row.agent_name,
            team=row.team,
            language=row.language,
            status=row.status,
            ai_qa_score=row.qa_score,
            ai_resolution=row.resolution_status,
            review_state=row.review_state,
            verified_resolution=row.verified_outcome,
            model_version_id=row.model_version_id,
        )
        for row in session.execute(
            select(rows)
            .where(condition)
            .order_by(rows.c.processed_at.desc(), rows.c.call_id)
            .limit(limit)
            .offset(offset)
        )
    ]
    return total, items


def default_window(today: date | None = None) -> tuple[date, date]:
    end = today or datetime.now(UTC).date()
    return end - timedelta(days=29), end
