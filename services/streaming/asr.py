"""Bounded offline inference adapter for cached local Whisper models."""

import importlib
import logging
import os
import re
import sys
import time
from collections import OrderedDict
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

import numpy as np
from faster_whisper import WhisperModel
from numpy.typing import NDArray

from ml.asr.incremental import FRAME_SAMPLES, SAMPLE_RATE, Word
from services.api.model_deploy.contracts import ServingPlan
from services.observability.tracing import correlation, record
from services.serving.asr import AsrServing, resolve_asr_slot
from services.streaming.contracts import LiveTranscriptSpan
from services.streaming.degradation import is_gpu_oom
from src.security.pii_redactor import redact_pii
from src.services.asr_selection import AsrSlot

logger = logging.getLogger(__name__)


class ASRPort(Protocol):
    def transcribe(self, pcm: bytes) -> list[LiveTranscriptSpan]: ...


@runtime_checkable
class WordASRPort(Protocol):
    def transcribe_words(self, pcm: bytes) -> list[Word]: ...


def recognize_words(asr: ASRPort, pcm: bytes) -> tuple[list[Word], Literal["word", "interpolated"]]:
    if isinstance(asr, WordASRPort):
        return asr.transcribe_words(pcm), "word"
    # Compatibility for injected segment-only adapters; their timing is explicitly estimated.
    result: list[Word] = []
    for span in asr.transcribe(pcm):
        tokens = re.findall(r"\s*\S+", span.text)
        if not tokens or span.end_seconds <= span.start_seconds:
            continue
        step = (span.end_seconds - span.start_seconds) / len(tokens)
        result.extend(
            Word(span.start_seconds + i * step, span.start_seconds + (i + 1) * step, token)
            for i, token in enumerate(tokens)
        )
    return result, "interpolated"


_dll_dirs: list[object] = []


def register_cuda_dlls() -> list[str]:
    """Expose pip-installed NVIDIA runtime DLLs (cuBLAS/cuDNN) to CTranslate2 on Windows.

    Python 3.8+ no longer searches PATH for extension-module dependencies, which is why a
    native Windows CUDA load previously failed on ``cublas64_12.dll``. Only directories inside
    the active environment's ``nvidia`` package are added; nothing is downloaded.
    """
    if sys.platform != "win32":
        return []
    added: list[str] = []
    for root in map(Path, sys.path):
        base = root / "nvidia"
        if not base.is_dir():
            continue
        for directory in sorted(base.glob("*/bin")):
            path = str(directory.resolve())
            if path not in added:
                _dll_dirs.append(os.add_dll_directory(path))
                os.environ["PATH"] = path + os.pathsep + os.environ.get("PATH", "")
                added.append(path)
    return added


class LocalWhisper:
    def __init__(self, path: str, *, device: str = "cpu", language: str | None = None) -> None:
        self.path = Path(path).resolve()
        if not self.path.is_dir() or not (self.path / "model.bin").is_file():
            raise ValueError("LIVE_ASR_MODEL_PATH must point to an existing local CT2 model")
        if device not in {"cpu", "cuda"}:
            raise ValueError("LIVE_ASR_DEVICE must be cpu or cuda")
        if language is not None and not re.fullmatch(r"[a-z]{2,3}", language):
            raise ValueError("LIVE_ASR_LANGUAGE must be an ISO 639 code such as en or fr")
        # None keeps per-window auto-detection (previous behaviour). A fixed language avoids
        # detection flips on short windows, which STEP_28 measured as the main p95 driver.
        self.language = language
        self.configured_device = device
        self.device = device
        self.compute_type = "float16" if device == "cuda" else "int8"
        self.model: WhisperModel | None = None

    def fallback_to_cpu(self) -> bool:
        """Release the GPU model and decode on CPU INT8 from the next window (STEP_28)."""
        if self.device == "cpu":
            return False
        self.model = None  # drop the CTranslate2 handle so its CUDA memory can be freed
        self.device, self.compute_type = "cpu", "int8"
        return True

    def restore_device(self) -> None:
        if self.device != self.configured_device:
            self.model = None
            self.device = self.configured_device
            self.compute_type = "float16" if self.device == "cuda" else "int8"

    @staticmethod
    def speech_frames(pcm: bytes) -> NDArray[np.bool_]:
        """Map the bundled local Silero detector onto the existing 20 ms clock."""
        vad = importlib.import_module("faster_whisper.vad")
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        spans = vad.get_speech_timestamps(
            samples,
            vad.VadOptions(min_silence_duration_ms=96, speech_pad_ms=64),
            sampling_rate=SAMPLE_RATE,
        )
        frames = np.zeros(len(samples) // FRAME_SAMPLES, dtype=np.bool_)
        for span in spans:
            start = span["start"] // FRAME_SAMPLES
            end = (span["end"] + FRAME_SAMPLES - 1) // FRAME_SAMPLES
            frames[start:end] = True
        return frames

    def _loaded_model(self) -> WhisperModel:
        if self.model is None:
            if self.device == "cuda":
                register_cuda_dlls()
            self.model = WhisperModel(
                str(self.path),
                device=self.device,
                compute_type=self.compute_type,
                cpu_threads=4,
                num_workers=1,
                local_files_only=True,
            )
        return self.model

    def transcribe(self, pcm: bytes) -> list[LiveTranscriptSpan]:
        if not pcm or len(pcm) > 256000 or len(pcm) % 2:
            raise ValueError("Expected up to eight seconds of 16 kHz mono PCM16LE")
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        spans, _ = self._loaded_model().transcribe(
            audio, beam_size=1, vad_filter=False, language=self.language
        )
        duration = len(audio) / 16000
        result: list[LiveTranscriptSpan] = []
        for span in spans:
            start, end = max(0.0, span.start), min(duration, span.end)
            if end > start and len(result) < 100:
                result.append(
                    LiveTranscriptSpan(
                        start_seconds=start,
                        end_seconds=end,
                        text=redact_pii(span.text.strip()).redacted_text[:4000],
                    )
                )
        return result

    def transcribe_words(self, pcm: bytes) -> list[Word]:
        if not pcm or len(pcm) > 256000 or len(pcm) % 2:
            raise ValueError("Expected up to eight seconds of PCM16LE")
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        spans, _ = self._loaded_model().transcribe(
            audio,
            beam_size=1,
            vad_filter=False,
            word_timestamps=True,
            condition_on_previous_text=False,
            language=self.language,
        )
        duration = len(audio) / 16000
        result: list[Word] = []
        for span in spans:
            for word in span.words or []:
                start, end = max(0.0, word.start), min(duration, word.end)
                if end > start and len(result) < 500:
                    result.append(Word(start, end, word.word))
        return result


class GovernedWhisper:
    """Live decoding with the model the ledger approves, re-read while calls are running.

    The plan is read at most every ``refresh_seconds`` per workspace. A change applies at the next
    utterance: one utterance never mixes two models, unless its canary fails.
    """

    def __init__(
        self,
        default: LocalWhisper,
        plan: Callable[[str], ServingPlan],
        *,
        refresh_seconds: float = 15.0,
        clock: Callable[[], float] = time.monotonic,
        engine: Callable[..., LocalWhisper] = LocalWhisper,
    ) -> None:
        if not 1 <= refresh_seconds <= 300:
            raise ValueError("ASR_PLAN_REFRESH_SECONDS must stay between 1 and 300")
        self.default, self._read_plan = default, plan
        self.refresh_seconds, self.clock = refresh_seconds, clock
        self.serving = AsrServing(
            default.path.parent,
            lambda directory: engine(
                str(directory), device=self.default.device, language=self.default.language
            ),
            _decodes_silence,
        )
        self._plans: dict[str, tuple[float, ServingPlan | None]] = {}
        # Bounded: at most eight rooms of two people speak at once.
        self._pinned: OrderedDict[str, AsrSlot] = OrderedDict()

    @property
    def device(self) -> str:
        return self.default.device

    def speech_frames(self, pcm: bytes) -> NDArray[np.bool_]:
        return self.default.speech_frames(pcm)

    def fallback_to_cpu(self) -> bool:
        if not self.default.fallback_to_cpu():
            return False
        self._forget_engines()
        return True

    def restore_device(self) -> None:
        self.default.restore_device()
        self._forget_engines()

    def _forget_engines(self) -> None:
        """Free every loaded model; the next window verifies and loads on the current device."""
        self.serving.clear()
        self._pinned.clear()

    def plan(self, tenant: str) -> ServingPlan | None:
        known = self._plans.get(tenant)
        if known is not None and self.clock() - known[0] < self.refresh_seconds:
            return known[1]
        try:
            plan: ServingPlan | None = self._read_plan(tenant)
        except Exception as error:
            # Keep serving the last decision we know; never the text of a database error.
            logger.warning("ASR plan unavailable (%s); last known plan kept", type(error).__name__)
            plan = known[1] if known is not None else None
        self._plans[tenant] = (self.clock(), plan)
        return plan

    def _pin(self, tenant: str, room: str, utterance: str, *, skip_canary: bool) -> AsrSlot:
        started = time.perf_counter()
        slot = resolve_asr_slot(
            self.serving,
            self.plan(tenant),
            tenant=tenant,
            routing_key=room,
            fallback_model=self.default,
            skip_canary=skip_canary,
        )
        self._pinned[utterance] = slot
        while len(self._pinned) > 64:
            self._pinned.popitem(last=False)
        with correlation(room, tenant=tenant):
            record(
                "live",
                "asr_model",
                (time.perf_counter() - started) * 1000,
                model=slot.model_version_id or "configured",
                outcome=slot.stage,
                code=slot.reason,
            )
        return slot

    def recognize(
        self, tenant: str, room: str, utterance: str, pcm: bytes, *, final: bool
    ) -> list[Word]:
        slot = self._pinned.get(utterance) or self._pin(tenant, room, utterance, skip_canary=False)
        try:
            words: list[Word] = slot.engine.transcribe_words(pcm)
        except Exception as error:
            plan = self.plan(tenant)
            # Out of memory is not the model's fault: the broker moves everything to the CPU.
            if slot.stage != "canary" or is_gpu_oom(error):
                raise
            logger.warning("ASR canary %s failed on a live call", slot.model_version_id)
            if plan is not None:
                self.serving.slot(tenant, plan).challenger_failed()
            slot = self._pin(tenant, room, utterance, skip_canary=True)
            words = slot.engine.transcribe_words(pcm)
        if final:
            with suppress(KeyError):
                del self._pinned[utterance]
        return words


def _decodes_silence(engine: LocalWhisper) -> bool:
    engine.transcribe_words(bytes(SAMPLE_RATE * 2))
    return True
