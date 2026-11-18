"""Prioritised graceful degradation for one shared laptop GPU (STEP_28).

Priority of what must survive, highest first:

1. the WebRTC call itself (peer audio never passes through this server and is never dropped);
2. stable (final) transcription;
3. provisional transcription;
4. grounded suggestions;
5. local LLM phrasing of suggestions (Qwen) and batch emotion analysis.

Each level sheds everything below its own priority and keeps everything above it. The
controller only moves *down* automatically; returning to ``full`` is an explicit operator
action, so a flapping GPU cannot oscillate sessions between devices.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Literal

Mode = Literal["full", "assist_extractive", "assist_paused", "asr_cpu", "analysis_paused"]
LADDER: tuple[Mode, ...] = (
    "full",
    "assist_extractive",
    "assist_paused",
    "asr_cpu",
    "analysis_paused",
)
_OOM_MARKERS = (
    "out of memory",
    "cuda_error_out_of_memory",
    "cublas_status_alloc_failed",
    "cudnn_status_alloc_failed",
    "failed to allocate",
    "cudaerrormemoryallocation",
)


def is_gpu_oom(error: BaseException) -> bool:
    """True for CUDA allocation failures raised by CTranslate2/cuBLAS/cuDNN or a model server.

    Host ``MemoryError`` is deliberately excluded: moving work to the CPU would make it worse.
    """
    if isinstance(error, MemoryError):
        return False
    text = f"{type(error).__name__} {error}".lower()
    return any(marker in text for marker in _OOM_MARKERS)


@dataclass
class Transition:
    mode: Mode
    reason: str
    at_unix: float


@dataclass
class DegradationController:
    mode: Mode = "full"
    reason: str | None = None
    since_unix: float = field(default_factory=time.time)
    gpu_oom_events: int = 0
    history: list[Transition] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def level(self, mode: Mode | None = None) -> int:
        return LADDER.index(mode or self.mode)

    def degrade_to(self, mode: Mode, reason: str) -> bool:
        """Move to ``mode`` if it is more degraded than the current one; returns True if moved."""
        with self.lock:
            if LADDER.index(mode) <= LADDER.index(self.mode):
                return False
            self.mode, self.reason, self.since_unix = mode, reason[:200], time.time()
            self.history = [*self.history, Transition(mode, self.reason, self.since_unix)][-20:]
            return True

    def record_oom(self) -> None:
        with self.lock:
            self.gpu_oom_events += 1

    def restore(self) -> None:
        with self.lock:
            self.mode, self.reason, self.since_unix = "full", None, time.time()
            entry = Transition("full", "operator restore", self.since_unix)
            self.history = [*self.history, entry][-20:]

    @property
    def llm_allowed(self) -> bool:
        return self.level() < LADDER.index("assist_extractive")

    @property
    def assist_allowed(self) -> bool:
        return self.level() < LADDER.index("assist_paused")

    @property
    def asr_gpu_allowed(self) -> bool:
        return self.level() < LADDER.index("asr_cpu")
