"""Agreement between model QA scores and reviewer overrides (STEP_37 evaluation contract)."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from ml.training.labels import QALabel


class Agreement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pairs: int
    mean_absolute_difference: float
    within_half_point: float


def agreement(labels: Sequence[QALabel]) -> Agreement:
    """Only overrides that also kept the model's score can be compared."""
    pairs = [(label.score, label.model_score) for label in labels if label.model_score is not None]
    if not pairs:
        raise ValueError("no override has a model score to compare with")
    differences = [abs(human - model) for human, model in pairs]
    return Agreement(
        pairs=len(pairs),
        mean_absolute_difference=round(sum(differences) / len(pairs), 4),
        within_half_point=round(sum(d <= 0.5 for d in differences) / len(pairs), 4),
    )
