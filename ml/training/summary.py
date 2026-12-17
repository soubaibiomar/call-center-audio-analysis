"""Aggregate record of a training run for the platform. No PyTorch, text or sample names."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from src.datasets.manifest import Digest, Language, StrictModel, Token


class Summary(StrictModel):
    # Read back from JSON; unknown fields stay forbidden.
    model_config = ConfigDict(strict=False)


class EpochLoss(Summary):
    epoch: float = Field(ge=0)
    training_loss: float
    validation_loss: float


class SliceScore(Summary):
    slice: str = Field(min_length=1, max_length=120)
    language: Language
    clips: int = Field(ge=1)
    reference_words: int = Field(ge=1)
    baseline_word_errors: int = Field(ge=0)
    candidate_word_errors: int = Field(ge=0)
    baseline_wer: float = Field(ge=0)
    candidate_wer: float = Field(ge=0)
    baseline_cer: float = Field(ge=0)
    candidate_cer: float = Field(ge=0)


class TrainingSummary(Summary):
    schema_version: Literal["training-summary-v1"] = "training-summary-v1"
    name: Token
    base_model: str = Field(max_length=200)
    base_revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    model_sha256: Digest
    dataset_name: Token
    dataset_sha256: Digest
    train_samples: int = Field(ge=1)
    validation_samples: int = Field(ge=1)
    trainable_parameters: int = Field(ge=1)
    total_parameters: int = Field(ge=1)
    optimizer_steps: int = Field(ge=1)
    epochs: float = Field(gt=0)
    train_seconds: float = Field(ge=0)
    device: str = Field(max_length=100)
    peak_vram_mib: int | None = Field(default=None, ge=0)
    training_loss_before: float
    validation_loss_before: float
    losses: tuple[EpochLoss, ...] = Field(min_length=1, max_length=50)
    test_slice: str
    slices: tuple[SliceScore, ...] = Field(min_length=1, max_length=20)
    verdict: Literal["better_on_test", "no_difference", "worse_on_test"]
    recommendation: Literal["eligible_for_review", "do_not_promote"]
    sufficient_evidence: bool

    @model_validator(mode="after")
    def decision_matches_scores(self) -> TrainingSummary:
        test = next((s for s in self.slices if s.slice == self.test_slice), None)
        if test is None:
            raise ValueError("the test slice has no score")
        change = test.candidate_word_errors - test.baseline_word_errors
        expected = (
            "no_difference" if change == 0 else "better_on_test" if change < 0 else "worse_on_test"
        )
        worse = any(s.candidate_word_errors > s.baseline_word_errors for s in self.slices)
        if self.verdict != expected or (
            self.recommendation == "eligible_for_review"
            and (change >= 0 or worse or not self.sufficient_evidence)
        ):
            raise ValueError("the recommendation contradicts the scores")
        return self


def summarize(run_path: Path, evaluation_path: Path) -> TrainingSummary:
    """Join the run receipt and its evaluation, refusing files from different runs."""
    run = json.loads(run_path.read_text(encoding="utf-8"))
    evaluation = json.loads(evaluation_path.read_text(encoding="utf-8"))
    if (
        run["status"] != "completed"
        or run["dataset"]["sha256"] != evaluation["dataset_sha256"]
        or run["model_sha256"] != evaluation["models"]["candidate"]["weights_sha256"]
        or run["config"]["weights_sha256"] != evaluation["models"]["baseline"]["weights_sha256"]
    ):
        raise ValueError("the evaluation does not belong to this completed run")
    candidate = {s["slice"]: s for s in evaluation["candidate"]}
    comparison = evaluation["comparison"]
    return TrainingSummary(
        name=run["config"]["name"],
        base_model=run["config"]["base_repo"],
        base_revision=run["config"]["base_revision"],
        model_sha256=run["model_sha256"],
        dataset_name=run["dataset"]["name"],
        dataset_sha256=run["dataset"]["sha256"],
        train_samples=run["dataset"]["train_samples"],
        validation_samples=run["dataset"]["validation_samples"],
        trainable_parameters=run["parameters"]["trainable"],
        total_parameters=run["parameters"]["total"],
        optimizer_steps=run["optimizer_steps"],
        epochs=run["epochs"],
        train_seconds=run["train_seconds"],
        device=run["device"],
        peak_vram_mib=run["peak_vram_mib"],
        training_loss_before=run["training_loss_before"],
        validation_loss_before=run["validation_loss_before"],
        losses=tuple(EpochLoss(**row) for row in run["history"]),
        test_slice=comparison["test_slice"],
        slices=tuple(
            SliceScore(
                slice=b["slice"],
                language=b["language"],
                clips=b["clips"],
                reference_words=b["reference_words"],
                baseline_word_errors=b["word_errors"],
                candidate_word_errors=candidate[b["slice"]]["word_errors"],
                baseline_wer=b["wer"],
                candidate_wer=candidate[b["slice"]]["wer"],
                baseline_cer=b["cer"],
                candidate_cer=candidate[b["slice"]]["cer"],
            )
            for b in evaluation["baseline"]
        ),
        verdict=comparison["verdict"],
        recommendation=comparison["recommendation"],
        sufficient_evidence=comparison["sufficient_evidence"],
    )
