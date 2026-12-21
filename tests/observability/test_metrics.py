"""The scrape body follows the Prometheus text format and carries only allow-listed labels."""

import re

from services.observability.metrics import Registry, feed, gauge_lines
from services.observability.tracing import SpanRecord

SAMPLE = re.compile(
    r'^[a-zA-Z_:][a-zA-Z0-9_:]*(\{([a-zA-Z_][a-zA-Z0-9_]*="([^"\\]|\\.)*",?)*\})? '
    r"(-?[0-9.e+-]+|\+Inf|-Inf|NaN)$"
)


def valid(text: str) -> None:
    if not text:  # an empty scrape is valid
        return
    assert text.endswith("\n")
    for line in text.rstrip("\n").split("\n"):
        assert line.startswith("# HELP ") or line.startswith("# TYPE ") or SAMPLE.match(line), line


def test_histogram_buckets_are_cumulative_and_end_with_the_count():
    registry = Registry()
    registry.describe("x_seconds", "histogram", "test")
    for value in (0.003, 0.2, 7.0, 1000.0):
        registry.observe("x_seconds", value, (("stage", "asr"),))
    text = registry.render()
    valid(text)
    buckets = [
        int(v) for v in re.findall(r'x_seconds_bucket\{stage="asr",le="[^"]+"\} (\d+)', text)
    ]
    assert buckets == sorted(buckets) and buckets[-1] == 4
    assert 'x_seconds_count{stage="asr"} 4' in text
    assert "x_seconds_bucket" in text and 'le="+Inf"' in text


def test_label_values_are_escaped_and_gauges_skip_missing_readings():
    registry = Registry()
    registry.inc("y_total", (("route", 'a"b\\c'),))
    valid(registry.render())
    assert 'route="a\\"b\\\\c"' in registry.render()
    text = gauge_lines("g", "help", [((), None), ((("status", "queued"),), 3.0)])
    valid(text)
    assert 'g{status="queued"} 3' in text and "\ng " not in text


def test_spans_feed_stage_counters():
    import services.observability.metrics as metrics

    line = 'project28_stage_total{stage="rag",status="ok",tenant_id="unknown"} '

    def count() -> float:
        text = metrics.REGISTRY.render()
        valid(text)
        found = [row for row in text.splitlines() if row.startswith(line)]
        return float(found[0].split()[-1]) if found else 0.0

    before = count()
    feed(SpanRecord("a" * 32, "rag", "search", 0.0, 12.0, "ok", {}))
    assert count() == before + 1

    tenant_line = 'project28_stage_total{stage="rag",status="ok",tenant_id="tenant-a"} '
    feed(SpanRecord("b" * 32, "rag", "search", 0.0, 8.0, "ok", {"tenant_id": "tenant-a"}))
    rendered = metrics.REGISTRY.render()
    valid(rendered)
    assert any(row.startswith(tenant_line) for row in rendered.splitlines())
