"""Consumed write interface of soundfile 0.13.1."""

from typing import Any

def write(file: str, data: Any, samplerate: int, *, subtype: str | None = None) -> None: ...
