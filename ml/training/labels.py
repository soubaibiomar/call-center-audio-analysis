"""Verified labels per family, taken from records the platform already keeps (STEP_37).

Nothing is dropped here: an uncertain or unknown label is returned with ``usable=False`` so a
later trainer can see it, count it, and leave it out on purpose.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TurnLabel(Frozen):
    """One speaker turn: who spoke, and when."""

    segment_index: int = Field(ge=0)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    role: Literal["Agent", "Customer", "Unknown"]
    usable: bool


class QALabel(Frozen):
    score: float = Field(ge=1, le=5)
    model_score: float | None = Field(default=None, ge=1, le=5)
    audio_start: float = Field(ge=0)
    audio_end: float = Field(gt=0)


class EmotionLabelRecord(Frozen):
    call_id: str
    segment_index: int = Field(ge=0)
    label: str
    usable: bool


def turns(payload: Mapping[str, Any], times: Mapping[int, tuple[float, float]]) -> list[TurnLabel]:
    """Speaker turns of one reviewed call. ``times`` maps a segment index to (start, end)."""
    found = []
    for segment in payload.get("segments", []):
        index = int(segment["segment_index"])
        if index not in times:
            raise ValueError(f"segment {index} has no recorded time")
        start, end = times[index]
        role = segment["speaker_role"]
        found.append(
            TurnLabel(
                segment_index=index,
                start=start,
                end=end,
                role=role,
                usable=role != "Unknown" and not segment["uncertain"],
            )
        )
    return found


def qa_override(payload: Mapping[str, Any], model_score: float | None = None) -> QALabel | None:
    override = payload.get("qa_override")
    if override is None:
        return None
    return QALabel(
        score=override["score"],
        model_score=model_score,
        audio_start=override["audio_start"],
        audio_end=override["audio_end"],
    )


def emotion(call_id: str, segment_index: int, adjudicated: str | None) -> EmotionLabelRecord | None:
    if adjudicated is None:
        return None
    return EmotionLabelRecord(
        call_id=call_id,
        segment_index=segment_index,
        label=adjudicated,
        usable=adjudicated in {"neutral", "happy", "angry", "sad"},
    )


def usable(labels: Sequence[TurnLabel | EmotionLabelRecord]) -> int:
    return sum(label.usable for label in labels)
