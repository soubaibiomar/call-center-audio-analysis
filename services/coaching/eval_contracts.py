"""Typed contracts for blind human evaluation of coaching text (STEP_31)."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from services.reviews.contracts import Strict
from src.agents.coaching_eval import Criterion, ReasonCode, ReviewInput, Verdict


class SampleRequest(Strict):
    """Freeze up to ``per_arm`` items of each arm from this window for review."""

    date_from: date
    date_to: date
    per_arm: int = Field(default=10, ge=1, le=50)

    @model_validator(mode="after")
    def ordered(self) -> "SampleRequest":
        if self.date_from > self.date_to or (self.date_to - self.date_from).days > 180:
            raise ValueError("Window must be ordered and at most 181 days")
        return self


class SampleResult(Strict):
    created: dict[str, int]
    already_sampled: int
    items_total: int


class EvalEvidence(Strict):
    call_id: UUID
    processed_at: datetime
    scores: dict[str, int]
    justifications: dict[str, str]
    passages: list[str]


class QueueItem(Strict):
    """A blinded item: no arm, plan, generator or other reviewer's judgement."""

    id: UUID
    title: str
    summary: str
    suggested_exercise: str | None
    evidence: list[EvalEvidence]
    reviews_done: int


class RubricCriterionView(Strict):
    key: Criterion
    question: str
    anchors: dict[str, str]


class ReasonView(Strict):
    code: ReasonCode
    label: str


class RubricView(Strict):
    criteria: list[RubricCriterionView]
    reasons: list[ReasonView]
    failing_at_or_below: int


class QueuePage(Strict):
    items: list[QueueItem]
    remaining: int
    rubric: RubricView


class ReviewSubmit(Strict):
    scores: dict[Criterion, int]
    claims_total: int = Field(ge=1, le=20)
    claims_unsupported: int = Field(ge=0, le=20)
    verdict: Verdict
    reasons: list[ReasonCode] = Field(default_factory=list, max_length=7)
    comment: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
        | None
    ) = None

    @model_validator(mode="after")
    def rubric_consistent(self) -> "ReviewSubmit":
        self.as_input()  # raises ValueError (HTTP 422) on an inconsistent judgement
        return self

    def as_input(self) -> ReviewInput:
        return ReviewInput(
            scores=self.scores,
            claims_total=self.claims_total,
            claims_unsupported=self.claims_unsupported,
            verdict=self.verdict,
            reasons=self.reasons,
        )


class ReviewReceipt(Strict):
    item_id: UUID
    reviews_done: int


class ReasonCount(Strict):
    reason: str
    label: str
    count: int


class AgreementView(Strict):
    pairs: int
    verdict_percent_agreement: float | None
    verdict_kappa: float | None
    verdict_kappa_ci95: list[float] | None
    verdict_disagreements: int
    criterion_weighted_kappa: dict[str, float | None]
    score_gaps_ge_2: dict[str, int]
    disagreement_reasons: list[ReasonCount]


class ArmView(Strict):
    arm: Literal["grounded", "baseline"]
    items: int
    reviews: int
    double_reviewed: int
    acceptance_rate: float | None
    item_acceptance_rate: float | None
    claims_total: int
    claims_unsupported: int
    factual_support_rate: float | None
    items_flagged_unsupported: int
    mean_scores: dict[str, float | None]
    agreement: AgreementView


class EvalReport(Strict):
    """Reviewer judgements per arm; associational, never a causal effect estimate."""

    rubric: RubricView
    arms: list[ArmView]
    agreement: AgreementView
    reviewers: int
    caveats: list[str]
    generated_at: datetime
