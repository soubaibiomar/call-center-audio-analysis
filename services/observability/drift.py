"""Measured ASR error from verified labels, drift indicators without labels, and alarms.

The two are kept apart on purpose. A *measured* WER compares what the model wrote with what
a reviewer approved, so it is evidence of error. An *indicator* (a confidence drop, a new mix
of languages, more calls sent to review) only says the input or behaviour changed; it is a
reason to collect labels, not proof that accuracy fell.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from services.api.db.models import Call, CallAnnotation, Segment

THRESHOLDS_FILE = Path(__file__).resolve().parents[2] / "infrastructure/monitoring/thresholds.json"


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Thresholds(Frozen):
    job_p95_seconds: float = Field(gt=0, le=3600)
    error_rate: float = Field(gt=0, le=1)
    gpu_memory_ratio: float = Field(gt=0, le=1)
    measured_wer: float = Field(gt=0, le=1)
    min_labelled_words: int = Field(ge=1)
    confidence_drop: float = Field(gt=0, le=1)
    language_psi: float = Field(gt=0)
    review_share_increase: float = Field(gt=0, le=1)
    min_samples: int = Field(ge=1)
    window: int = Field(ge=2, le=10_000)


def load_thresholds(path: Path = THRESHOLDS_FILE) -> Thresholds:
    return Thresholds.model_validate(json.loads(path.read_text(encoding="utf-8")))


def plain(text: str) -> list[str]:
    import unicodedata

    kept = []
    for char in unicodedata.normalize("NFKC", text).casefold():
        if char.isalnum():
            kept.append(char)
        elif not unicodedata.category(char).startswith("M"):
            kept.append(" ")
    return "".join(kept).split()


def word_errors(reference: Sequence[str], hypothesis: Sequence[str]) -> int:
    """Levenshtein distance over words (substitutions + deletions + insertions)."""
    previous = list(range(len(hypothesis) + 1))
    for i, ref in enumerate(reference, 1):
        current = [i]
        for j, hyp in enumerate(hypothesis, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ref != hyp)))
        previous = current
    return previous[-1]


class MeasuredWer(Frozen):
    model_version_id: str | None
    reviewed_calls: int
    reference_words: int
    word_errors: int
    wer: float | None


def measured_wer(session: Session) -> list[MeasuredWer]:
    """WER of the model's transcript against approved reviewer corrections, per model version."""
    rows = session.execute(
        select(Call.model_version_id, CallAnnotation.original, CallAnnotation.payload)
        .join(Call, Call.id == CallAnnotation.call_id)
        .where(CallAnnotation.state == "approved")
    ).all()
    totals: dict[str | None, list[int]] = {}
    for version, original, payload in rows:
        model_text = {
            int(s["segment_index"]): s.get("text", "") for s in original.get("segments", [])
        }
        refs = 0
        errors = 0
        for segment in payload.get("segments", []):
            reference = plain(segment.get("text", ""))
            hypothesis = plain(model_text.get(int(segment["segment_index"]), ""))
            refs += len(reference)
            errors += word_errors(reference, hypothesis)
        entry = totals.setdefault(version, [0, 0, 0])
        entry[0] += 1
        entry[1] += refs
        entry[2] += errors
    return [
        MeasuredWer(
            model_version_id=version,
            reviewed_calls=calls,
            reference_words=words,
            word_errors=errors,
            wer=round(errors / words, 4) if words else None,
        )
        for version, (calls, words, errors) in sorted(totals.items(), key=lambda i: str(i[0]))
    ]


class Indicator(Frozen):
    name: Literal["confidence_drop", "language_psi", "review_share_increase"]
    kind: Literal["indicator"] = "indicator"
    value: float | None
    threshold: float
    recent_calls: int
    reference_calls: int
    flagged: bool
    state: Literal["flagged", "normal", "insufficient_data"]


def psi(recent: Counter[str], reference: Counter[str]) -> float:
    """Population stability index between two category mixes (0.0001 floor avoids log(0))."""
    keys = set(recent) | set(reference)
    total_r, total_b = sum(recent.values()), sum(reference.values())
    value = 0.0
    for key in keys:
        r = max(recent[key] / total_r, 1e-4)
        b = max(reference[key] / total_b, 1e-4)
        value += (r - b) * math.log(r / b)
    return value


def indicators(session: Session, thresholds: Thresholds) -> list[Indicator]:
    """Compare the latest ``window`` calls with the ``window`` before them."""
    confidence = (
        select(Segment.call_id, func.avg(Segment.confidence).label("confidence"))
        .group_by(Segment.call_id)
        .subquery()
    )
    rows = session.execute(
        select(Call.language, Call.status, confidence.c.confidence)
        .outerjoin(confidence, confidence.c.call_id == Call.id)
        .order_by(Call.processed_at.desc(), Call.id)
        .limit(thresholds.window * 2)
    ).all()
    recent, reference = rows[: thresholds.window], rows[thresholds.window :]
    enough = min(len(recent), len(reference)) >= thresholds.min_samples

    def mean(values: list[float]) -> float | None:
        return sum(values) / len(values) if values else None

    def share(group: Sequence[Any]) -> float:
        flagged = [r for r in group if r[1] == "flagged_for_review"]
        return len(flagged) / len(group) if group else 0.0

    found: list[Indicator] = []
    conf_r = mean([float(r[2]) for r in recent if r[2] is not None])
    conf_b = mean([float(r[2]) for r in reference if r[2] is not None])
    values: dict[str, tuple[float | None, float]] = {
        "confidence_drop": (
            None if conf_r is None or conf_b is None else round(conf_b - conf_r, 4),
            thresholds.confidence_drop,
        ),
        "language_psi": (
            round(psi(Counter(str(r[0]) for r in recent), Counter(str(r[0]) for r in reference)), 4)
            if recent and reference
            else None,
            thresholds.language_psi,
        ),
        "review_share_increase": (
            round(share(recent) - share(reference), 4) if recent and reference else None,
            thresholds.review_share_increase,
        ),
    }
    for name, (value, limit) in values.items():
        flagged = enough and value is not None and value > limit
        found.append(
            Indicator(
                name=name,  # type: ignore[arg-type]
                value=value,
                threshold=limit,
                recent_calls=len(recent),
                reference_calls=len(reference),
                flagged=flagged,
                state="insufficient_data"
                if not enough or value is None
                else ("flagged" if flagged else "normal"),
            )  # fmt: skip
        )
    return found


class Alarm(Frozen):
    name: str
    value: float | None
    threshold: float
    samples: int
    state: Literal["firing", "normal", "insufficient_data"]


def alarm(name: str, value: float | None, threshold: float, samples: int, minimum: int) -> Alarm:
    if value is None or samples < minimum:
        return Alarm(name=name, value=value, threshold=threshold, samples=samples,
                     state="insufficient_data")  # fmt: skip
    state: Literal["firing", "normal"] = "firing" if value > threshold else "normal"
    return Alarm(name=name, value=value, threshold=threshold, samples=samples, state=state)
