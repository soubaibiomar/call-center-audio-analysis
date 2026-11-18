"""Live pipeline stage timings, percentiles and host/GPU memory sampling (STEP_28).

Each stage records a duration measured with ``time.perf_counter`` (monotonic, sub-ms) into a
bounded per-stage window, and mirrors the same interval as an OpenTelemetry span with
explicit wall-clock nanosecond timestamps. Only the OpenTelemetry *API* is used: without an
SDK and exporter configured, spans are no-ops, so tracing never adds network calls or
retains transcript data. Attributes are limited to stage names and small enums.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from opentelemetry import trace

STAGES = (
    "audio_ingress",  # HTTP body received -> broker accepted the frame
    "vad",  # speech-boundary detection for one frame
    "queue_wait",  # window ready -> inference started
    "partial_asr",  # decoder time for a provisional window
    "stable_asr",  # decoder time for a final window
    "asr_ready_to_event",  # window ready -> revision event constructed (queue + decode)
    "final_ready_to_event",  # same, finals only: the stable-transcript lag the agent sees
    "retrieval",  # policy retrieval inside the assist graph
    "generation",  # suggestion drafting (extractive or local LLM)
    "suggestion_total",  # final row observed -> suggestion delivered
    "event_delivery",  # event queued -> handed to the WebSocket writer
)
WINDOW = 2048
tracer = trace.get_tracer("project28.live")


def nearest_rank(values: list[float], percentile: int) -> float | None:
    """Nearest-rank percentile with integer arithmetic; ``None`` for no samples."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, -(-percentile * len(ordered) // 100))
    return round(ordered[rank - 1], 3)


@dataclass
class StageStats:
    stage: str
    n: int
    p50_ms: float | None
    p95_ms: float | None
    p99_ms: float | None
    max_ms: float | None


@dataclass
class LatencyRecorder:
    """Bounded, process-local latency windows; thread-safe for to_thread workers."""

    window: int = WINDOW
    samples: dict[str, deque[float]] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def record(self, stage: str, milliseconds: float, **attributes: str | int | bool) -> None:
        if stage not in STAGES:
            raise ValueError(f"Unknown latency stage {stage}")
        if not 0 <= milliseconds < 3_600_000:
            return
        with self.lock:
            self.samples.setdefault(stage, deque(maxlen=self.window)).append(milliseconds)
        end = time.time_ns()
        span = tracer.start_span(
            f"live.{stage}", start_time=end - int(milliseconds * 1_000_000), attributes=attributes
        )
        span.end(end_time=end)

    @contextmanager
    def measure(self, stage: str, **attributes: str | int | bool) -> Iterator[None]:
        started = time.perf_counter()
        try:
            yield
        finally:
            self.record(stage, (time.perf_counter() - started) * 1000, **attributes)

    def values(self, stage: str) -> list[float]:
        with self.lock:
            return list(self.samples.get(stage, ()))

    def stats(self) -> list[StageStats]:
        result = []
        for stage in STAGES:
            values = self.values(stage)
            result.append(
                StageStats(
                    stage=stage,
                    n=len(values),
                    p50_ms=nearest_rank(values, 50),
                    p95_ms=nearest_rank(values, 95),
                    p99_ms=nearest_rank(values, 99),
                    max_ms=round(max(values), 3) if values else None,
                )
            )
        return result

    def clear(self) -> None:
        with self.lock:
            self.samples.clear()


# ------------------------------------------------------------------ host memory


def process_rss_mb() -> float | None:
    """Current resident memory of this process without a third-party dependency."""
    if sys.platform == "win32":

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        psapi = ctypes.WinDLL("psapi")  # type: ignore[attr-defined,unused-ignore]
        kernel = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined,unused-ignore]
        # HANDLE is pointer-sized: without explicit types ctypes truncates it to 32 bits.
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(Counters),
            ctypes.c_ulong,
        ]
        handle = kernel.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            working_set: int = counters.WorkingSetSize
            return round(working_set / 1_048_576, 1)
        return None
    try:
        with open("/proc/self/status", encoding="ascii") as status:
            for line in status:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        return None
    return None


# ------------------------------------------------------------------ GPU memory


@dataclass
class GpuReading:
    name: str
    used_mb: int
    total_mb: int
    utilization_percent: int


def read_gpu(timeout: float = 3.0) -> GpuReading | None:
    """One ``nvidia-smi`` query (first GPU); None when no NVIDIA driver is present."""
    binary = shutil.which("nvidia-smi")
    if binary is None:
        return None
    try:
        output = subprocess.run(
            [
                binary,
                "--query-gpu=name,memory.used,memory.total,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        name, used, total, utilization = (
            part.strip() for part in output.splitlines()[0].split(",")
        )
        return GpuReading(name, int(used), int(total), int(utilization))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


class GpuSampler:
    """Background sampler recording device-wide VRAM peaks during a benchmark scenario.

    nvidia-smi reports memory for the whole device (all processes), so a baseline reading
    taken before a scenario is kept to separate this workload from other users of the GPU.
    """

    def __init__(self, interval: float = 0.25) -> None:
        self.interval = interval
        self.readings: list[GpuReading] = []
        self.rss: list[float] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.baseline = read_gpu()

    def __enter__(self) -> GpuSampler:
        self._thread = threading.Thread(target=self._run, name="gpu-sampler", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.is_set():
            reading = read_gpu()
            if reading is not None:
                self.readings.append(reading)
            rss = process_rss_mb()
            if rss is not None:
                self.rss.append(rss)
            self._stop.wait(self.interval)

    def summary(self) -> dict[str, object]:
        used = [r.used_mb for r in self.readings]
        return {
            "gpu": self.readings[0].name if self.readings else None,
            "samples": len(used),
            "baseline_used_mb": self.baseline.used_mb if self.baseline else None,
            "total_mb": self.readings[0].total_mb if self.readings else None,
            "peak_used_mb": max(used) if used else None,
            "peak_increment_mb": max(used) - self.baseline.used_mb
            if used and self.baseline
            else None,
            "peak_utilization_percent": max(r.utilization_percent for r in self.readings)
            if self.readings
            else None,
            "process_rss_peak_mb": max(self.rss) if self.rss else None,
            "process_rss_samples": len(self.rss),
            "method": f"nvidia-smi device-wide polling every {self.interval:.2f} s",
        }


def environment() -> dict[str, object]:
    """Explicit software/hardware configuration attached to every benchmark result."""
    import platform

    info: dict[str, object] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
    }
    gpu = read_gpu()
    info["gpu"] = None if gpu is None else {"name": gpu.name, "total_mb": gpu.total_mb}
    try:
        import ctranslate2

        info["ctranslate2"] = getattr(ctranslate2, "__version__", None)
        info["cuda_devices"] = ctranslate2.get_cuda_device_count()
    except Exception:  # pragma: no cover - reported, not fatal
        info["ctranslate2"] = None
    return info
