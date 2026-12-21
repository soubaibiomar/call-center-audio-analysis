"""Observability views: a summary for supervisors and a Prometheus scrape for administrators."""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from services.api.auth import Principal
from services.api.db.models import AnalysisJob
from services.api.routes.jobs import get_identity
from services.observability import drift
from services.observability.metrics import REGISTRY, gauge_lines, install
from services.observability.tracing import STAGES, STORE, SpanRecord
from services.streaming.telemetry import nearest_rank, process_rss_mb, read_gpu
from src.database.connection import session_scope

Identity = Annotated[Principal, Depends(get_identity)]
JOB_WINDOW = 200


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class StageStat(Frozen):
    stage: str
    count: int
    errors: int
    p50_ms: float | None
    p95_ms: float | None


class TraceSpan(Frozen):
    stage: str
    name: str
    offset_ms: float
    duration_ms: float
    status: Literal["ok", "error"]


class TraceView(Frozen):
    correlation_id: str
    started_at: datetime
    total_ms: float
    status: Literal["ok", "error"]
    outcome: str | None
    spans: list[TraceSpan]


class JobStats(Frozen):
    queued: int
    running: int
    finished: int
    failed: int
    sample: int
    error_rate: float | None
    p50_seconds: float | None
    p95_seconds: float | None
    queue_wait_p95_seconds: float | None


class Resources(Frozen):
    gpu_name: str | None
    gpu_utilization_percent: int | None
    gpu_memory_used_mb: int | None
    gpu_memory_total_mb: int | None
    process_memory_mb: float | None
    measured_at: datetime


class TelemetryPolicy(Frozen):
    retention_seconds: int
    max_traces: int
    kept_spans: int
    dropped_attributes: int
    exporter: str
    content: str


class ObservabilitySummary(Frozen):
    stages: list[StageStat]
    requests: int
    request_error_rate: float | None
    jobs: JobStats
    resources: Resources
    traces: list[TraceView]
    measured_wer: list[drift.MeasuredWer]
    indicators: list[drift.Indicator]
    alarms: list[drift.Alarm]
    policy: TelemetryPolicy


def _mine(spans: list[SpanRecord], tenant: str) -> list[SpanRecord]:
    return [s for s in spans if s.attributes.get("tenant_id") == tenant]


def _stage_stats(spans: list[SpanRecord]) -> list[StageStat]:
    found = []
    for stage in STAGES:
        values = [s.duration_ms for s in spans if s.stage == stage]
        found.append(
            StageStat(
                stage=stage,
                count=len(values),
                errors=sum(1 for s in spans if s.stage == stage and s.status == "error"),
                p50_ms=_round(nearest_rank(values, 50)),
                p95_ms=_round(nearest_rank(values, 95)),
            )
        )
    return found


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def _trace(correlation_id: str, spans: list[SpanRecord]) -> TraceView:
    start = min(s.started_at for s in spans)
    end = max(s.started_at + s.duration_ms / 1000 for s in spans)
    ordered = sorted(spans, key=lambda s: (s.started_at, -s.duration_ms))
    outcomes = [str(s.attributes["outcome"]) for s in spans if "outcome" in s.attributes]
    outcome = outcomes[0] if outcomes else None
    failed = outcome == "failed" or any(s.status == "error" for s in spans)
    return TraceView(
        correlation_id=correlation_id,
        started_at=datetime.fromtimestamp(start, UTC),
        total_ms=round((end - start) * 1000, 1),
        status="error" if failed else "ok",
        outcome=outcome,
        spans=[
            TraceSpan(
                stage=s.stage,
                name=s.name,
                offset_ms=round((s.started_at - start) * 1000, 1),
                duration_ms=round(s.duration_ms, 1),
                status="error" if s.status == "error" else "ok",
            )
            for s in ordered
        ],
    )


def _seconds(values: list[float], rank: int) -> float | None:
    found = nearest_rank(values, rank)
    return None if found is None else round(found / 1000, 3)


def _job_counts(session: Session) -> dict[str, int]:
    rows = session.execute(
        select(AnalysisJob.status, func.count()).group_by(AnalysisJob.status)
    ).all()
    return {str(status): int(count) for status, count in rows}


def observability_router(
    engine: Callable[[], Engine],
    platform_operator_ids: frozenset[str] = frozenset(),
) -> APIRouter:
    install()
    router = APIRouter()

    @router.get("/observability/summary", response_model=ObservabilitySummary)
    def summary(identity: Identity) -> ObservabilitySummary:
        if identity.role not in {"supervisor", "admin"}:
            raise HTTPException(403)
        thresholds = drift.load_thresholds()
        spans = _mine(STORE.spans(), identity.tenant_id)
        requests = [s for s in spans if s.stage == "request"]
        server_errors = sum(1 for s in requests if s.status == "error")
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            counts = _job_counts(session)
            recent = session.execute(
                select(AnalysisJob.status, AnalysisJob.metrics)
                .where(AnalysisJob.status.in_(("finished", "failed")))
                .order_by(AnalysisJob.created_at.desc())
                .limit(JOB_WINDOW)
            ).all()
            measured = drift.measured_wer(session)
            signals = drift.indicators(session, thresholds)
        executions = [
            float(m["execution_ms"]) for status, m in recent
            if status == "finished" and "execution_ms" in m
        ]  # fmt: skip
        waits = [float(m["queue_wait_ms"]) for _, m in recent if "queue_wait_ms" in m]
        failed = sum(1 for status, _ in recent if status == "failed")
        jobs = JobStats(
            queued=int(counts.get("queued", 0)),
            running=int(counts.get("running", 0)),
            finished=int(counts.get("finished", 0)),
            failed=int(counts.get("failed", 0)),
            sample=len(recent),
            error_rate=round(failed / len(recent), 4) if recent else None,
            p50_seconds=_seconds(executions, 50),
            p95_seconds=_seconds(executions, 95),
            queue_wait_p95_seconds=_seconds(waits, 95),
        )
        gpu = read_gpu()
        resources = Resources(
            gpu_name=gpu.name if gpu else None,
            gpu_utilization_percent=gpu.utilization_percent if gpu else None,
            gpu_memory_used_mb=gpu.used_mb if gpu else None,
            gpu_memory_total_mb=gpu.total_mb if gpu else None,
            process_memory_mb=_round(process_rss_mb()),
            measured_at=datetime.now(UTC),
        )
        labelled = [m for m in measured if m.wer is not None]
        worst = max(labelled, key=lambda m: m.wer or 0.0, default=None)
        alarms = [
            drift.alarm("job_p95_seconds", jobs.p95_seconds, thresholds.job_p95_seconds,
                        len(executions), thresholds.min_samples),
            drift.alarm("job_error_rate", jobs.error_rate, thresholds.error_rate,
                        len(recent), thresholds.min_samples),
            drift.alarm("request_error_rate",
                        round(server_errors / len(requests), 4) if requests else None,
                        thresholds.error_rate, len(requests), thresholds.min_samples),
            drift.alarm("gpu_memory_ratio",
                        round(gpu.used_mb / gpu.total_mb, 4) if gpu and gpu.total_mb else None,
                        thresholds.gpu_memory_ratio, 1 if gpu else 0, 1),
            drift.alarm("measured_wer", worst.wer if worst else None, thresholds.measured_wer,
                        worst.reference_words if worst else 0, thresholds.min_labelled_words),
        ]  # fmt: skip
        grouped: dict[str, list[SpanRecord]] = {}
        for item in spans:
            grouped.setdefault(item.correlation_id, []).append(item)
        latest = sorted(grouped.items(), key=lambda i: max(s.started_at for s in i[1]))[-12:]
        return ObservabilitySummary(
            stages=_stage_stats(spans),
            requests=len(requests),
            request_error_rate=round(server_errors / len(requests), 4) if requests else None,
            jobs=jobs,
            resources=resources,
            traces=[_trace(key, items) for key, items in reversed(latest)],
            measured_wer=measured,
            indicators=signals,
            alarms=alarms,
            policy=TelemetryPolicy(
                retention_seconds=STORE.retention_seconds,
                max_traces=STORE.max_traces,
                kept_spans=len(spans),
                dropped_attributes=STORE.dropped_attributes,
                exporter=os.getenv("OTEL_TRACES_EXPORTER", "none"),
                content="Stage names, timings, outcomes and identifiers only; no audio, "
                "transcript, prompt or customer field is ever recorded.",
            ),
        )

    @router.get("/observability/metrics", response_class=PlainTextResponse)
    def metrics(identity: Identity) -> PlainTextResponse:
        if identity.user_id not in platform_operator_ids:
            raise HTTPException(403)
        with session_scope(engine(), tenant_id=identity.tenant_id) as session:
            counts = _job_counts(session)
        gpu = read_gpu()
        rss = process_rss_mb()
        mib = 1024 * 1024
        body = REGISTRY.render() + "".join(
            [
                gauge_lines(
                    "project28_jobs",
                    "Analysis jobs in this workspace by status.",
                    [((("status", status),), float(counts.get(status, 0)))
                     for status in ("queued", "running", "finished", "failed", "cancelled")],
                ),
                gauge_lines(
                    "project28_gpu_utilization_ratio",
                    "Device-wide GPU utilization from nvidia-smi (0-1).",
                    [((), gpu.utilization_percent / 100 if gpu else None)],
                ),
                gauge_lines(
                    "project28_gpu_memory_used_bytes",
                    "Device-wide GPU memory in use.",
                    [((), gpu.used_mb * mib if gpu else None)],
                ),
                gauge_lines(
                    "project28_gpu_memory_total_bytes",
                    "GPU memory size.",
                    [((), gpu.total_mb * mib if gpu else None)],
                ),
                gauge_lines(
                    "project28_process_resident_memory_bytes",
                    "Resident memory of this API process.",
                    [((), rss * mib if rss is not None else None)],
                ),
            ]
        )  # fmt: skip
        return PlainTextResponse(body, media_type="text/plain; version=0.0.4; charset=utf-8")

    return router
