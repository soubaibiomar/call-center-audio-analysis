"""Role-aware operational analytics endpoints over the verified tenant/owner scope."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import Select
from sqlalchemy.engine import Engine

from services.api.analytics import queries
from services.api.analytics.contracts import (
    AnalyticsCallPage,
    AnalyticsFilters,
    AnalyticsSummary,
    MetricValue,
    Reconciliation,
)
from services.api.analytics.definitions import BY_ID, SEGMENTS
from services.api.auth import Principal
from services.api.db.models import Call
from src.database.connection import session_scope

MAX_DAYS = 366
Role = Literal["agent", "supervisor", "admin"]


def identity(request: Request) -> Principal:
    return cast(Principal, request.state.principal)


Caller = Annotated[Principal, Depends(identity)]
Optional = Annotated[str | None, Query(min_length=1, max_length=100)]


def nearest_rank(values: list[float], percentile: int) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(1, -(-percentile * len(ordered) // 100)) - 1], 3)


def ratio(numerator: int, denominator: int) -> float | None:
    """None, never 0, when the denominator is empty: 'no data' is not '0%'."""
    return round(numerator / denominator, 4) if denominator else None


def resolve_filters(
    caller: Principal,
    date_from: date | None,
    date_to: date | None,
    language: str | None,
    team: str | None,
    agent_id: UUID | None,
    model_version_id: str | None,
) -> AnalyticsFilters:
    if caller.role not in {"agent", "supervisor", "admin"}:
        raise HTTPException(403)
    default_from, default_to = queries.default_window()
    end = date_to or default_to
    start = date_from or (end - timedelta(days=29) if date_to else default_from)
    if start > end or (end - start).days + 1 > MAX_DAYS:
        raise HTTPException(422)
    if caller.role == "agent" and agent_id is not None and str(agent_id) != caller.user_id:
        raise HTTPException(403)  # agents only ever see their own calls
    return AnalyticsFilters(
        date_from=start,
        date_to=end,
        language=language.strip() if language else None,
        team=team.strip() if team else None,
        agent_id=agent_id,
        model_version_id=model_version_id,
    )


def metric(id: str, **values: Any) -> MetricValue:
    definition = BY_ID[id]
    return MetricValue(
        id=id,
        label=definition.label,
        kind=definition.kind,
        source=definition.source,
        numerator_definition=definition.numerator,
        denominator_definition=definition.denominator,
        **values,
    )


def summarise(
    totals: dict[str, Any], turnaround: list[float], duplicates: int
) -> list[MetricValue]:
    t = totals

    def share(id: str, numerator: str, denominator: str) -> MetricValue:
        return metric(
            id,
            numerator=t[numerator],
            denominator=t[denominator],
            value=ratio(t[numerator], t[denominator]),
            n=t[denominator],
        )

    mixed = t["model_versions"] > 1
    ai_mean = None if t["ai_qa_mean"] is None else round(float(t["ai_qa_mean"]), 3)
    return [
        metric("calls_total", value=t["calls"], n=t["calls"]),
        metric("analysed_calls", value=t["analysed"], n=t["analysed"]),
        metric("failed_calls", value=t["failed"], n=t["failed"]),
        metric(
            "duplicate_audio_calls",
            value=duplicates,
            n=duplicates,
            note="Only calls submitted through the durable job API carry an audio hash.",
        ),
        share("ai_qa_coverage", "ai_qa_scored", "analysed"),
        share("ai_flag_rate", "flagged", "analysed"),
        share("human_review_coverage", "reviewed", "analysed"),
        metric("reviews_in_progress", value=t["in_progress"], n=t["in_progress"]),
        metric(
            "reviewed_audio_minutes",
            value=round(float(t["reviewed_seconds"]) / 60, 2),
            numerator=round(float(t["reviewed_seconds"]), 1),
            n=t["reviewed"],
            note="Audio the reviewer attested to playing in full, not reviewer working time.",
        ),
        metric(
            "review_turnaround",
            value=nearest_rank(turnaround, 50),
            p50=nearest_rank(turnaround, 50),
            p95=nearest_rank(turnaround, 95),
            n=len(turnaround),
            note="Elapsed time, including waiting in the queue; not effort.",
        ),
        share("ai_resolution_rate", "ai_resolved", "ai_resolution_known"),
        share("ai_escalation_rate", "ai_escalated", "ai_resolution_known"),
        share("verified_resolution_rate", "verified_resolved", "verified_known"),
        metric(
            "verified_escalation_rate",
            numerator=t["verified_escalated"],
            denominator=t["verified_known"],
            value=ratio(t["verified_escalated"], t["verified_known"]),
            n=t["verified_known"],
        ),
        share("ai_verified_agreement", "agreement", "agreement_known"),
        metric(
            "ai_qa_mean",
            value=None if mixed else ai_mean,
            denominator=t["ai_qa_scored"],
            n=t["ai_qa_scored"],
            note=(
                f"{t['model_versions']} model versions in range: compare per version instead."
                if mixed
                else None
            ),
        ),
        metric(
            "human_qa_mean",
            value=None if t["human_qa_mean"] is None else round(float(t["human_qa_mean"]), 3),
            denominator=t["human_qa_n"],
            n=t["human_qa_n"],
        ),
    ]


def filters_from(
    caller: Caller,
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    language: Optional = None,
    team: Optional = None,
    agent_id: Annotated[UUID | None, Query()] = None,
    model_version_id: Optional = None,
) -> AnalyticsFilters:
    return resolve_filters(caller, date_from, date_to, language, team, agent_id, model_version_id)


Filters = Annotated[AnalyticsFilters, Depends(filters_from)]


def analytics_router(
    engine: Callable[[], Engine], call_query: Callable[[Principal], Select[tuple[Call]]]
) -> APIRouter:
    router = APIRouter(prefix="/analytics")

    @router.get("/summary", response_model=AnalyticsSummary)
    def summary(caller: Caller, filters: Filters) -> AnalyticsSummary:
        span = (filters.date_to - filters.date_from).days + 1
        bucket: Literal["day", "week"] = "day" if span <= 62 else "week"
        operator = caller.role in {"supervisor", "admin"}
        with session_scope(engine(), tenant_id=caller.tenant_id) as session:
            rows = queries.call_rows(caller, filters, call_query)
            totals = queries.totals(session, rows)
            statuses = queries.by_status(session, rows)
            series = queries.trend(session, rows, filters, bucket)
            result = AnalyticsSummary(
                scope="owned_calls" if caller.owner_filter else "tenant",
                role=cast(Role, caller.role),
                filters=filters,
                bucket=bucket,
                metrics=summarise(
                    totals,
                    queries.turnaround_hours(session, rows),
                    queries.duplicate_audio_calls(session, rows),
                ),
                trend=series,
                # Per-person and team comparisons are operator views only.
                by_agent=queries.breakdown(session, rows, "agent") if operator else [],
                by_team=queries.breakdown(session, rows, "team") if operator else [],
                by_language=queries.breakdown(session, rows, "language"),
                by_model_version=queries.breakdown(session, rows, "model_version"),
                reconciliation=Reconciliation(
                    calls_total=totals["calls"],
                    by_status=statuses,
                    status_sum_matches=sum(statuses.values()) == totals["calls"],
                    trend_sum_matches=sum(b.calls for b in series) == totals["calls"],
                ),
                mixed_model_versions=totals["model_versions"] > 1,
                generated_at=datetime.now(UTC),
            )
        return result

    @router.get("/calls", response_model=AnalyticsCallPage)
    def calls(
        caller: Caller,
        filters: Filters,
        segment: Annotated[str, Query(max_length=40)] = "all",
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        offset: Annotated[int, Query(ge=0, le=100000)] = 0,
    ) -> AnalyticsCallPage:
        """Drill-down: the exact calls behind one metric population."""
        if segment not in SEGMENTS:
            raise HTTPException(422)
        with session_scope(engine(), tenant_id=caller.tenant_id) as session:
            rows = queries.call_rows(caller, filters, call_query)
            total, items = queries.drilldown(session, rows, segment, limit, offset)
        return AnalyticsCallPage(
            segment=segment, total=total, limit=limit, offset=offset, items=items
        )

    return router
