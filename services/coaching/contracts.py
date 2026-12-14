"""Typed coaching API contracts (STEP_30)."""

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from services.reviews.contracts import Strict

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=600)]
TaskStatus = Literal["not_started", "in_progress", "done"]


class CoachingRequest(Strict):
    agent_id: UUID | None = None
    team: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
        | None
    ) = None
    date_from: date
    date_to: date

    @model_validator(mode="after")
    def one_scope(self) -> "CoachingRequest":
        if (self.agent_id is None) == (self.team is None):
            raise ValueError("Choose exactly one agent or one team")
        if self.date_from > self.date_to or (self.date_to - self.date_from).days > 180:
            raise ValueError("Window must be ordered and at most 181 days")
        return self


class EvidenceCallView(Strict):
    call_id: UUID
    agent_id: UUID
    processed_at: datetime
    scores: dict[str, int]
    justifications: dict[str, str]
    human_qa: float | None
    verified_outcome: str | None
    still_approved: bool


class ThemeView(Strict):
    theme_id: str
    kind: Literal["strength", "improvement"]
    dimension: str
    title: str
    summary: str
    cited_call_ids: list[UUID]
    suggested_exercise: str | None
    confidence: Literal["low", "medium", "high"]
    support: int
    reviewed_calls: int
    task_status: TaskStatus | None


class Grounding(Strict):
    proposed: int
    accepted: int
    rejected: list[dict[str, str]]


class CoachingPlanView(Strict):
    id: UUID
    scope_type: Literal["agent", "team"]
    agent_id: UUID | None
    agent_name: str | None
    team: str | None
    window_start: date
    window_end: date
    state: Literal["draft", "approved", "rejected"]
    revision: int
    generator: str
    model_id: str | None
    prompt_revision: str
    abstain_reason: str | None
    themes: list[ThemeView]
    evidence: list[EvidenceCallView]
    evidence_digest: str
    evidence_current: bool
    grounding: Grounding
    created_by: UUID
    created_at: datetime
    decided_by: UUID | None
    decided_at: datetime | None
    decision_rationale: str | None
    # STEP_31: themes whose latest reviewed evaluation found an unsupported claim; approval
    # is refused until they are removed, or revised and reviewed again.
    flagged_themes: list[str] = Field(default_factory=list)


class CoachingPlanSummary(Strict):
    id: UUID
    scope_type: Literal["agent", "team"]
    agent_id: UUID | None
    agent_name: str | None
    team: str | None
    window_start: date
    window_end: date
    state: Literal["draft", "approved", "rejected"]
    themes: int
    abstained: bool
    created_at: datetime


class CoachingPlanPage(Strict):
    items: list[CoachingPlanSummary]


class ThemeEdit(Strict):
    theme_id: Annotated[str, StringConstraints(pattern=r"^[si][0-9]{1,2}$")]
    title: Text | None = None
    summary: Text | None = None
    suggested_exercise: Text | None = None
    remove: bool = False
    task_status: TaskStatus | None = None


class PlanEdit(Strict):
    expected_revision: int = Field(ge=1)
    rationale: Reason
    themes: list[ThemeEdit] = Field(min_length=1, max_length=6)


class PlanDecision(Strict):
    expected_revision: int = Field(ge=1)
    action: Literal["approve", "reject"]
    rationale: Reason


class PlanEventView(Strict):
    revision: int
    action: str
    actor_id: UUID
    created_at: datetime
    rationale: str | None
    changes: list[dict[str, str]]


class PlanHistory(Strict):
    items: list[PlanEventView]


class CoachingMetrics(Strict):
    """Process counts over this tenant's plans; not a measure of agent improvement."""

    plans: int
    abstained: int
    drafts: int
    approved: int
    rejected: int
    approval_rate: float | None
    themes_proposed: int
    themes_accepted: int
    evidence_support_rate: float | None
    review_hours_p50: float | None
    review_hours_p95: float | None
    decisions: int
