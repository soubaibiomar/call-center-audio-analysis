"""Spans that share one correlation ID from upload to result, without customer content.

A span records a stage name, a duration, an outcome and a few allow-listed attributes. Values
must be short tokens (route templates, node names, status codes, error class names); free
text, e-mail addresses and long digit runs are refused and counted, never stored. Each span is
kept in a bounded in-process store with a retention window and mirrored to the OpenTelemetry
API, which is a no-op until an SDK exporter is configured.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from pathlib import Path
from uuid import uuid4

from opentelemetry import trace

STAGES = ("request", "queue", "audio", "asr", "graph", "rag", "training", "live")
ALLOWED_ATTRIBUTES = frozenset(
    {"route", "method", "status", "node", "outcome", "code", "queue", "family", "phase",
     "attempt", "model", "request_id", "job_id", "run_id", "http_status", "tenant_id"}
)  # fmt: skip
_TOKEN = re.compile(r"^[A-Za-z0-9_.:/{}\-]{1,80}$")
_DIGITS = re.compile(r"\d{7,}")
_HEX_ID = re.compile(r"^[0-9a-f]{32}$|^[0-9a-f-]{36}$")
tracer = trace.get_tracer("project28.observability")


class _Scope:
    __slots__ = ("id", "tenant")

    def __init__(self, value: str, tenant: str | None = None) -> None:
        self.id = value
        self.tenant = tenant


_scope: ContextVar[_Scope | None] = ContextVar("project28_correlation", default=None)


def new_id() -> str:
    return uuid4().hex


def valid_id(value: str | None) -> bool:
    return bool(value) and bool(_HEX_ID.match(value or ""))


def current_id() -> str | None:
    scope = _scope.get()
    return scope.id if scope else None


def bind_tenant(tenant: str) -> None:
    """Spans are shown only inside their own workspace; the tenant ID tags every later span."""
    scope = _scope.get()
    if scope is not None and valid_id(tenant):
        scope.tenant = tenant


@contextmanager
def correlation(value: str | None = None, tenant: str | None = None) -> Iterator[str]:
    """Bind a correlation ID for this task and the threads it hands work to."""
    scope = _Scope(
        value if value is not None and valid_id(value) else new_id(),
        tenant if tenant is not None and valid_id(tenant) else None,
    )
    token = _scope.set(scope)
    try:
        yield scope.id
    finally:
        _scope.reset(token)


def adopt(value: str) -> None:
    """Move the rest of the current scope (and its pending request span) to another trace.

    Used when a request creates a durable job: the job ID then names the whole journey, so the
    worker, which only knows the job ID, continues the same trace.
    """
    scope = _scope.get()
    if scope is not None and valid_id(value):
        scope.id = value


def clean_attributes(attributes: Mapping[str, object]) -> tuple[dict[str, str | int | float], int]:
    kept: dict[str, str | int | float] = {}
    dropped = 0
    for key, value in attributes.items():
        if key not in ALLOWED_ATTRIBUTES or value is None:
            dropped += value is not None
            continue
        if isinstance(value, bool):
            kept[key] = "true" if value else "false"
        elif isinstance(value, int | float):
            kept[key] = value
        elif (
            isinstance(value, str)
            and _TOKEN.match(value)
            and (not _DIGITS.search(value) or _HEX_ID.match(value))
        ):
            kept[key] = value
        else:
            dropped += 1
    return kept, dropped


@dataclass(frozen=True)
class SpanRecord:
    correlation_id: str
    stage: str
    name: str
    started_at: float
    duration_ms: float
    status: str
    attributes: dict[str, str | int | float] = field(default_factory=dict)


class TraceStore:
    """Recent traces in memory: bounded count, bounded age, never any content."""

    def __init__(
        self,
        max_traces: int = 500,
        retention_seconds: int = 3600,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not 1 <= max_traces <= 100_000 or not 60 <= retention_seconds <= 7 * 86400:
            raise ValueError("Trace retention must be 1-100000 traces and 60 s-7 days")
        self.max_traces = max_traces
        self.retention_seconds = retention_seconds
        self.clock = clock
        self.dropped_attributes = 0
        self.purged = 0
        self._traces: OrderedDict[str, list[SpanRecord]] = OrderedDict()
        self._lock = threading.Lock()
        self.listeners: list[Callable[[SpanRecord], None]] = []

    def add(self, record: SpanRecord, dropped: int = 0) -> None:
        with self._lock:
            self.dropped_attributes += dropped
            self._purge_locked()
            spans = self._traces.setdefault(record.correlation_id, [])
            spans.append(record)
            self._traces.move_to_end(record.correlation_id)
            while len(self._traces) > self.max_traces:
                self._traces.popitem(last=False)
                self.purged += 1
        for listener in self.listeners:
            listener(record)

    def _purge_locked(self) -> None:
        cutoff = self.clock() - self.retention_seconds
        for key in [k for k, v in self._traces.items() if v[-1].started_at < cutoff]:
            del self._traces[key]
            self.purged += 1

    def purge(self) -> None:
        with self._lock:
            self._purge_locked()

    def trace(self, correlation_id: str) -> list[SpanRecord]:
        with self._lock:
            return list(self._traces.get(correlation_id, []))

    def recent(self, limit: int = 20) -> list[tuple[str, list[SpanRecord]]]:
        with self._lock:
            self._purge_locked()
            items = list(self._traces.items())[-limit:]
        return [(key, list(spans)) for key, spans in reversed(items)]

    def spans(self) -> list[SpanRecord]:
        with self._lock:
            self._purge_locked()
            return [span for spans in self._traces.values() for span in spans]

    def clear(self) -> None:
        with self._lock:
            self._traces.clear()

    def export_jsonl(self, path: Path) -> int:
        """Write every kept span as one JSON line (content-free by construction)."""
        spans = self.spans()
        with path.open("w", encoding="utf-8") as handle:
            for span in spans:
                handle.write(json.dumps(asdict(span), sort_keys=True) + "\n")
        return len(spans)


STORE = TraceStore()


def record(
    stage: str,
    name: str,
    duration_ms: float,
    *,
    status: str = "ok",
    started_at: float | None = None,
    store: TraceStore | None = None,
    **attributes: object,
) -> SpanRecord:
    """Record an interval measured elsewhere (for example queue wait read from the database)."""
    if stage not in STAGES:
        raise ValueError(f"unknown stage {stage}")
    scope = _scope.get()
    if scope is not None and scope.tenant and "tenant_id" not in attributes:
        attributes = {**attributes, "tenant_id": scope.tenant}
    kept, dropped = clean_attributes(attributes)
    correlation_id = current_id() or new_id()
    span = SpanRecord(
        correlation_id,
        stage,
        name if _TOKEN.match(name) else "unnamed",
        started_at if started_at is not None else time.time() - duration_ms / 1000,
        max(0.0, float(duration_ms)),
        status if status in {"ok", "error"} else "error",
        kept,
    )
    (store or STORE).add(span, dropped)
    return span


@contextmanager
def span(
    stage: str, name: str, *, store: TraceStore | None = None, **attributes: object
) -> Iterator[dict[str, object]]:
    """Time a block. The yielded dict lets the block add allow-listed attributes."""
    extra: dict[str, object] = dict(attributes)
    started_wall, started = time.time(), time.perf_counter()
    status = "ok"
    with tracer.start_as_current_span(f"{stage}.{name}") as otel:
        try:
            yield extra
        except BaseException as exc:
            status = "error"
            extra["code"] = type(exc).__name__
            raise
        finally:
            elapsed = (time.perf_counter() - started) * 1000
            kept = record(
                stage, name, elapsed, status=status, started_at=started_wall, store=store, **extra
            )
            otel.set_attribute("project28.correlation_id", kept.correlation_id)
            for key, value in kept.attributes.items():
                otel.set_attribute(f"project28.{key}", value)


def traced(stage: str, name: str, function: Callable[..., object]) -> Callable[..., object]:
    """Wrap a callable (for example a LangGraph node) in a span."""

    def run(*args: object, **kwargs: object) -> object:
        with span(stage, name, node=name):
            return function(*args, **kwargs)

    return run
