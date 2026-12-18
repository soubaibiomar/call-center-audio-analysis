"""One contract per model family (STEP_37): what it learns from, how it is scored, how it is
trained, and why it is or is not learning yet.

Every family has its own registry name, label source and metric, so one family can improve
while another gets worse without the two being mixed up. A family is "trained" only when a
gradient-based training run completed and was recorded; feedback forms alone never count.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Family = Literal["asr", "diarization", "emotion", "qa"]
Status = Literal["trained", "ready_to_train", "collecting_labels", "no_trainer"]
Validation = Literal["validated", "not_validated"]


class FamilyContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    family: Family
    name: str
    task: str
    label_source: str = Field(description="Where verified labels are kept")
    label_unit: str
    metric: str
    lower_is_better: bool
    evaluation: str = Field(description="Python function that computes the metric")
    trainer: str | None = Field(description="Python module that trains, or None if none exists")
    min_train_labels: int = Field(ge=1)
    min_eval_labels: int = Field(ge=1)
    fixed_blockers: tuple[str, ...] = ()


CONTRACTS: dict[Family, FamilyContract] = {
    "asr": FamilyContract(
        family="asr",
        name="Speech recognition",
        task="Turn call audio into text (Whisper)",
        label_source="Approved call reviews: corrected segment text (call_annotations.payload)",
        label_unit="reviewed calls",
        metric="Word error rate",
        lower_is_better=True,
        evaluation="ml.evaluation.evaluate_asr",
        trainer="ml.training.train_asr",
        min_train_labels=50,
        min_eval_labels=20,
    ),
    "diarization": FamilyContract(
        family="diarization",
        name="Speaker separation",
        task="Say which speaker (agent or customer) talks when",
        label_source="Approved call reviews: speaker role per segment, with segment times",
        label_unit="verified speaker turns",
        metric="Speaker-time error rate (share of speech time given the wrong role)",
        lower_is_better=True,
        evaluation="ml.evaluation.diarization.role_error_rate",
        trainer=None,
        min_train_labels=500,
        min_eval_labels=200,
        fixed_blockers=(
            "No trainer: adapting the speaker model is not implemented in this project.",
            "Segment times come from the transcription model; no person verified the boundaries.",
        ),
    ),
    "emotion": FamilyContract(
        family="emotion",
        name="Emotion",
        task="Label each customer segment as neutral, happy, angry or sad",
        label_source="Adjudicated emotion items with training consent (emotion_items)",
        label_unit="adjudicated segments",
        metric="Macro-F1 over four classes",
        lower_is_better=False,
        evaluation="ml.evaluation.emotion.metrics",
        trainer=None,
        min_train_labels=400,
        min_eval_labels=200,
        fixed_blockers=(
            "No trainer: adapting the emotion model is not implemented in this project.",
            "The licensed acted and media emotion datasets expired on 2026-11-28 and were not "
            "renewed, so they cannot be used for training or evaluation.",
        ),
    ),
    "qa": FamilyContract(
        family="qa",
        name="Quality scoring (language model)",
        task="Score a call from 1 to 5 against the QA rubric",
        label_source="Approved call reviews: reviewer QA score overrides with a reason",
        label_unit="QA score overrides",
        metric="Mean absolute difference from the reviewer's score",
        lower_is_better=True,
        evaluation="ml.evaluation.qa_agreement.agreement",
        trainer=None,
        min_train_labels=200,
        min_eval_labels=100,
        fixed_blockers=(
            "No trainer: scores come from a prompted language model whose weights this project "
            "does not change.",
        ),
    ),
}


class LabelCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    train: int = Field(ge=0, description="Verified labels allowed for training")
    evaluation: int = Field(ge=0, description="Verified labels kept for evaluation only")
    unusable: int = Field(ge=0, description="Kept, but uncertain or without training consent")


class FamilyStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contract: FamilyContract
    labels: LabelCounts
    completed_runs: int = Field(ge=0)
    in_use_version: str | None
    status: Status
    validation: Validation
    blockers: list[str]


def assess(
    contract: FamilyContract, labels: LabelCounts, completed_runs: int, in_use: str | None
) -> FamilyStatus:
    """Status from facts only: a recorded run, a trainer that exists, and label counts."""
    blockers = list(contract.fixed_blockers)
    if labels.train < contract.min_train_labels:
        blockers.append(
            f"{labels.train} of {contract.min_train_labels} {contract.label_unit} allowed for "
            "training."
        )
    if labels.evaluation < contract.min_eval_labels:
        blockers.append(
            f"{labels.evaluation} of {contract.min_eval_labels} {contract.label_unit} kept for "
            "evaluation."
        )
    if completed_runs:
        status: Status = "trained"
    elif contract.trainer is None:
        status = "no_trainer"
    elif labels.train < contract.min_train_labels:
        status = "collecting_labels"
    else:
        status = "ready_to_train"
    validation: Validation = (
        "validated" if labels.evaluation >= contract.min_eval_labels else "not_validated"
    )
    return FamilyStatus(
        contract=contract,
        labels=labels,
        completed_runs=completed_runs,
        in_use_version=in_use,
        status=status,
        validation=validation,
        blockers=blockers,
    )
