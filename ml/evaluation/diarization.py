"""Speaker-role error on verified turns (STEP_37 evaluation contract for diarization).

This is the share of reference speech time that the system gives to the wrong role. It is a
simplified diarization error rate: it ignores overlapping speech and counts missed speech as
an error, because the reference here has two roles and no overlap annotation.
"""

from __future__ import annotations

from collections.abc import Sequence

from ml.training.labels import TurnLabel


def _overlap(a: TurnLabel, b: TurnLabel) -> float:
    return max(0.0, min(a.end, b.end) - max(a.start, b.start))


def role_error_rate(reference: Sequence[TurnLabel], hypothesis: Sequence[TurnLabel]) -> float:
    """Only usable reference turns count; a reference with no usable time is an error."""
    scored = [turn for turn in reference if turn.usable]
    total = sum(turn.end - turn.start for turn in scored)
    if total <= 0:
        raise ValueError("no usable reference speech")
    correct = sum(
        _overlap(ref, hyp) for ref in scored for hyp in hypothesis if hyp.role == ref.role
    )
    return round(1 - min(correct, total) / total, 6)
