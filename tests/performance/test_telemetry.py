"""Stage percentiles, bounded windows, OpenTelemetry span timestamps and memory sampling."""

import time

import pytest

from services.streaming import telemetry
from services.streaming.telemetry import (
    STAGES,
    GpuReading,
    GpuSampler,
    LatencyRecorder,
    nearest_rank,
    process_rss_mb,
)


def test_nearest_rank_p50_p95_p99():
    values = [float(v) for v in range(1, 101)]
    assert (nearest_rank(values, 50), nearest_rank(values, 95), nearest_rank(values, 99)) == (
        50.0,
        95.0,
        99.0,
    )
    assert nearest_rank([], 95) is None
    assert nearest_rank([7.0], 99) == 7.0
    # A single slow outlier is invisible to the mean-like median but dominates p99.
    skewed = [10.0] * 99 + [5000.0]
    assert nearest_rank(skewed, 50) == 10.0 and nearest_rank(skewed, 99) == 10.0
    assert nearest_rank(skewed + [5000.0], 99) == 5000.0


def test_recorder_is_bounded_validated_and_reports_every_stage():
    recorder = LatencyRecorder(window=10)
    for value in range(25):
        recorder.record("stable_asr", float(value))
    recorder.record("queue_wait", -1.0)  # clock anomaly is dropped, not recorded
    with pytest.raises(ValueError):
        recorder.record("made_up_stage", 1.0)
    stats = {s.stage: s for s in recorder.stats()}
    assert list(stats) == list(STAGES)
    assert stats["stable_asr"].n == 10 and stats["stable_asr"].max_ms == 24.0
    assert stats["stable_asr"].p50_ms == 19.0
    assert stats["queue_wait"].n == 0 and stats["queue_wait"].p95_ms is None
    with recorder.measure("vad"):
        time.sleep(0.01)
    assert recorder.values("vad")[0] >= 9
    recorder.clear()
    assert recorder.values("vad") == []


def test_stage_is_mirrored_as_opentelemetry_span_with_explicit_timestamps(monkeypatch):
    spans = []

    class Span:
        def __init__(self, name, start_time, attributes):
            self.name, self.start, self.attributes, self.end_time = name, start_time, attributes, 0

        def end(self, end_time):
            self.end_time = end_time
            spans.append(self)

    class Tracer:
        def start_span(self, name, start_time, attributes):
            return Span(name, start_time, attributes)

    monkeypatch.setattr(telemetry, "tracer", Tracer())
    LatencyRecorder().record("stable_asr", 250.0, device="cuda")
    (span,) = spans
    assert span.name == "live.stable_asr" and span.attributes == {"device": "cuda"}
    assert span.end_time - span.start == 250_000_000


def test_default_tracer_is_a_no_op_without_sdk():
    # Only the API is installed: spans must not raise or export anything.
    LatencyRecorder().record("retrieval", 1.0, generator="extractive")


def test_gpu_sampler_reports_peak_increment(monkeypatch):
    busy = [GpuReading("Test GPU", 1700, 4096, 80)] * 50
    readings = iter([GpuReading("Test GPU", 500, 4096, 0), *busy])
    monkeypatch.setattr(telemetry, "read_gpu", lambda timeout=3.0: next(readings))
    with GpuSampler(interval=0.01) as sampler:
        time.sleep(0.08)
    summary = sampler.summary()
    assert summary["baseline_used_mb"] == 500 and summary["peak_used_mb"] == 1700
    assert summary["peak_increment_mb"] == 1200 and summary["total_mb"] == 4096
    assert summary["peak_utilization_percent"] == 80


def test_gpu_absent_is_reported_not_fatal(monkeypatch):
    monkeypatch.setattr(telemetry.shutil, "which", lambda name: None)
    assert telemetry.read_gpu() is None


def test_process_rss_is_measured():
    value = process_rss_mb()
    assert value is not None and value > 10
