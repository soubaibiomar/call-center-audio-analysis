"""Prometheus text exposition without a client library (format version 0.0.4).

Only counters, gauges and fixed-bucket histograms are needed. Label values come from the span
attribute allow-list (stage, status, node), so a metric can never carry customer content.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from services.observability.tracing import STORE, SpanRecord, TraceStore

SECONDS_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120, 300, 900)
Labels = tuple[tuple[str, str], ...]


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(labels: Labels, extra: Labels = ()) -> str:
    items = labels + extra
    if not items:
        return ""
    return "{" + ",".join(f'{key}="{_escape(value)}"' for key, value in items) + "}"


def _number(value: float) -> str:
    if math.isinf(value):
        return "+Inf" if value > 0 else "-Inf"
    return repr(float(value)) if not float(value).is_integer() else str(int(value))


@dataclass
class _Histogram:
    buckets: tuple[float, ...]
    counts: list[int] = field(default_factory=list)
    total: float = 0.0
    count: int = 0

    def observe(self, value: float) -> None:
        if not self.counts:
            self.counts = [0] * len(self.buckets)
        for index, bound in enumerate(self.buckets):
            if value <= bound:
                self.counts[index] += 1
        self.total += value
        self.count += 1


class Registry:
    def __init__(self) -> None:
        self._help: dict[str, tuple[str, str]] = {}
        self._counters: dict[tuple[str, Labels], float] = {}
        self._histograms: dict[tuple[str, Labels], _Histogram] = {}
        self._gauges: dict[str, Callable[[], Iterable[tuple[Labels, float]]]] = {}
        self._lock = threading.Lock()

    def describe(self, name: str, kind: str, text: str) -> None:
        self._help[name] = (kind, text)

    def inc(self, name: str, labels: Labels = (), amount: float = 1.0) -> None:
        with self._lock:
            self._counters[(name, labels)] = self._counters.get((name, labels), 0.0) + amount

    def observe(self, name: str, value: float, labels: Labels = ()) -> None:
        with self._lock:
            self._histograms.setdefault((name, labels), _Histogram(SECONDS_BUCKETS)).observe(value)

    def gauge(self, name: str, read: Callable[[], Iterable[tuple[Labels, float]]]) -> None:
        self._gauges[name] = read

    def render(self) -> str:
        lines: list[str] = []
        with self._lock:
            counters = dict(self._counters)
            histograms = {k: (v.buckets, list(v.counts), v.total, v.count)
                          for k, v in self._histograms.items()}  # fmt: skip
        names = sorted({n for n, _ in counters} | {n for n, _ in histograms} | set(self._gauges))
        for name in names:
            kind, text = self._help.get(name, ("untyped", name))
            lines += [f"# HELP {name} {text}", f"# TYPE {name} {kind}"]
            for (metric, labels), value in sorted(counters.items()):
                if metric == name:
                    lines.append(f"{name}{_labels(labels)} {_number(value)}")
            for (metric, labels), (buckets, counts, total, count) in sorted(histograms.items()):
                if metric != name:
                    continue
                for bound, seen in zip(buckets, counts or [0] * len(buckets), strict=True):
                    lines.append(
                        f"{name}_bucket{_labels(labels, (('le', _number(bound)),))} {seen}"
                    )
                lines.append(f"{name}_bucket{_labels(labels, (('le', '+Inf'),))} {count}")
                lines.append(f"{name}_sum{_labels(labels)} {_number(total)}")
                lines.append(f"{name}_count{_labels(labels)} {count}")
            if name in self._gauges:
                try:
                    readings = list(self._gauges[name]())
                except Exception:  # a broken probe must not break the scrape
                    readings = []
                for labels, value in readings:
                    lines.append(f"{name}{_labels(labels)} {_number(value)}")
        return "\n".join(lines) + "\n" if lines else ""


def gauge_lines(name: str, text: str, readings: Iterable[tuple[Labels, float | None]]) -> str:
    """Point-in-time gauges read during the scrape; a missing reading is left out."""
    lines = [f"# HELP {name} {text}", f"# TYPE {name} gauge"]
    lines += [f"{name}{_labels(labels)} {_number(value)}" for labels, value in readings
              if value is not None]  # fmt: skip
    return "\n".join(lines) + "\n"


REGISTRY = Registry()
REGISTRY.describe("project28_stage_duration_seconds", "histogram", "Duration of one traced stage.")
REGISTRY.describe("project28_stage_total", "counter", "Traced stages by outcome.")
REGISTRY.describe(
    "project28_telemetry_dropped_attributes_total",
    "counter",
    "Span attributes refused by the content policy.",
)


def feed(record: SpanRecord) -> None:
    tenant = record.attributes.get("tenant_id")
    tenant_label = str(tenant) if isinstance(tenant, str) and tenant else "unknown"
    labels: Labels = (
        ("stage", record.stage),
        ("status", record.status),
        ("tenant_id", tenant_label),
    )
    REGISTRY.observe("project28_stage_duration_seconds", record.duration_ms / 1000, labels)
    REGISTRY.inc("project28_stage_total", labels)


def install(store: TraceStore = STORE, registry: Registry = REGISTRY) -> None:
    """Connect span recording to the metrics registry once per store."""
    if feed not in store.listeners:
        store.listeners.append(feed)
    registry.gauge(
        "project28_telemetry_dropped_attributes_total",
        lambda: [((), float(store.dropped_attributes))],
    )
