"""Which speech model serves the current call; consumers without a selection use the default."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal, Protocol

Stage = Literal["primary", "canary", "fallback"]


@dataclass(frozen=True)
class AsrSlot:
    """A resolved model and the facts that must be stored with its transcript."""

    stage: Stage
    reason: str
    engine: Any = None  # None: the caller loads its own configured default
    model_version_id: str | None = None
    version: str | None = None
    runtime_sha256: str | None = None

    def provenance(self) -> dict[str, str | None]:
        return {
            "model_version_id": self.model_version_id,
            "version": self.version,
            "stage": self.stage,
            "reason": self.reason,
        }


class AsrSelection(Protocol):
    current: AsrSlot | None

    def choose(self) -> AsrSlot:
        """Resolve the model for this call."""
        ...

    def failed(self, slot: AsrSlot) -> AsrSlot | None:
        """The replacement when ``slot`` failed while decoding, or None to report the failure."""
        ...


_selection: ContextVar[AsrSelection | None] = ContextVar("asr_selection", default=None)


def current_asr_selection() -> AsrSelection | None:
    return _selection.get()


@contextmanager
def asr_selection(selection: AsrSelection) -> Iterator[None]:
    token = _selection.set(selection)
    try:
        yield
    finally:
        _selection.reset(token)
