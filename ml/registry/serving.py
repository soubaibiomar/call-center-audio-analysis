"""Verified model loading, shadow or canary routing and rollback (STEP_36). No PyTorch import."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

Mode = Literal["off", "shadow", "canary"]


class Engine(Protocol):
    def transcribe(self, audio: object, language: str) -> str: ...


class ModelLoadError(RuntimeError):
    """The model was not activated. Whatever was serving keeps serving."""


@dataclass(frozen=True)
class ModelRef:
    version: str
    sha256: str
    directory: Path
    filename: str = "model.safetensors"  # "model.bin" once converted for CTranslate2


@dataclass
class Loaded:
    ref: ModelRef
    engine: Engine


def verify(ref: ModelRef) -> None:
    path = ref.directory / ref.filename
    try:
        with path.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
    except OSError as error:
        raise ModelLoadError(f"{ref.version}: weights are missing") from error
    if actual != ref.sha256:
        raise ModelLoadError(f"{ref.version}: weights do not match the approved hash")


def in_canary(call_id: str, percent: int) -> bool:
    """The same call always goes to the same model, on every worker and after a restart."""
    bucket = int.from_bytes(hashlib.sha256(call_id.encode()).digest()[:8], "big") % 100
    return bucket < percent


@dataclass
class Result:
    text: str
    version: str
    shadow_text: str | None = None
    fell_back: bool = False


@dataclass
class ModelSlot:
    """One family's serving state: a champion, an optional challenger, and the way back."""

    load: Callable[[Path], Engine]
    health: Callable[[Engine], bool]
    champion: Loaded | None = None
    challenger: Loaded | None = None
    previous: ModelRef | None = None
    mode: Mode = "off"
    percent: int = 0
    challenger_errors: int = 0
    max_challenger_errors: int = 3
    timings: dict[str, float] = field(default_factory=dict)

    def open(self, ref: ModelRef) -> Loaded:
        verify(ref)
        try:
            engine = self.load(ref.directory)
            healthy = self.health(engine)
        except Exception as error:
            raise ModelLoadError(f"{ref.version}: failed to load or run") from error
        if not healthy:
            raise ModelLoadError(f"{ref.version}: failed its health check")
        return Loaded(ref, engine)

    def activate(self, ref: ModelRef) -> None:
        """Swap only after the new model was verified, loaded and checked."""
        start = time.perf_counter()
        loaded = self.open(ref)
        self.previous = self.champion.ref if self.champion else None
        self.champion = loaded
        self.stop_challenger()
        self.timings["activate"] = time.perf_counter() - start

    def rollback(self) -> ModelRef:
        if self.previous is None:
            raise ModelLoadError("there is no previous model to restore")
        start = time.perf_counter()
        restored = self.open(self.previous)
        self.champion, self.previous = restored, None
        self.stop_challenger()
        self.timings["rollback"] = time.perf_counter() - start
        return restored.ref

    def challenge(self, ref: ModelRef, mode: Literal["shadow", "canary"], percent: int = 0) -> None:
        if self.champion is None:
            raise ModelLoadError("a challenger needs a champion to fall back to")
        if mode == "canary" and not 1 <= percent <= 50:
            raise ValueError("a canary takes between 1 and 50 percent of calls")
        self.challenger = self.open(ref)
        self.mode, self.percent, self.challenger_errors = mode, percent, 0

    def stop_challenger(self) -> None:
        self.challenger, self.mode, self.percent = None, "off", 0

    def selects_challenger(self, call_id: str) -> bool:
        return self.mode == "canary" and in_canary(call_id, self.percent)

    def challenger_failed(self) -> None:
        self.challenger_errors += 1
        if self.challenger_errors >= self.max_challenger_errors:
            self.stop_challenger()

    def transcribe(self, call_id: str, audio: object, language: str) -> Result:
        if self.champion is None:
            raise ModelLoadError("no model is active")
        champion, challenger = self.champion, self.challenger
        if challenger and self.selects_challenger(call_id):
            try:
                text = challenger.engine.transcribe(audio, language)
                return Result(text, challenger.ref.version)
            except Exception:  # a canary must never lose the call
                self.challenger_failed()
                text = champion.engine.transcribe(audio, language)
                return Result(text, champion.ref.version, fell_back=True)
        result = Result(champion.engine.transcribe(audio, language), champion.ref.version)
        if challenger and self.mode == "shadow":
            try:
                result.shadow_text = challenger.engine.transcribe(audio, language)
            except Exception:  # the caller already has the champion's answer
                self.challenger_failed()
        return result
