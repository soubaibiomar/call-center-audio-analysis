"""States, actions and API schemas for model deployment decisions."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from ml.registry.gates import GateReport
from services.reviews.contracts import Strict

State = Literal[
    "candidate", "evaluated", "approved", "shadow", "canary", "deployed", "retired", "rejected"
]
Action = Literal["evaluate", "approve", "reject", "shadow", "canary", "deploy", "rollback"]
# "install" and "replace" are written by the system, never requested through the API.
RecordedAction = Literal[
    "evaluate", "approve", "reject", "shadow", "canary", "deploy", "rollback", "install", "replace",
    "restore",
]  # fmt: skip

# From which states a person may request each action.
ALLOWED_FROM: dict[Action, frozenset[State]] = {
    "evaluate": frozenset({"candidate", "evaluated"}),
    "approve": frozenset({"evaluated"}),
    "reject": frozenset({"candidate", "evaluated", "approved", "shadow", "canary"}),
    "shadow": frozenset({"approved", "canary"}),
    "canary": frozenset({"approved", "shadow"}),
    # Full traffic only after the model has seen real calls in shadow or canary.
    "deploy": frozenset({"shadow", "canary"}),
    "rollback": frozenset({"deployed"}),
}


class DecisionRequest(Strict):
    action: Action
    # The hash the person saw on screen: a decision never applies to other weights.
    expected_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    reason: str = Field(min_length=10, max_length=500)
    percent: int | None = Field(default=None, ge=1, le=50)

    @model_validator(mode="after")
    def percent_is_for_canaries(self) -> Self:
        if (self.action == "canary") != (self.percent is not None):
            raise ValueError("a canary, and only a canary, needs a percentage")
        if len(self.reason.strip()) < 10:
            raise ValueError("explain the decision")
        return self


class DecisionView(Strict):
    action: RecordedAction
    from_state: State
    to_state: State
    reason: str
    percent: int | None
    actor_user_id: UUID
    checksum_sha256: str
    created_at: datetime


class Blocked(Strict):
    action: Action
    reason: str


class DeploymentView(Strict):
    id: UUID
    family: str
    version: str
    checksum_sha256: str
    state: State
    percent: int | None
    gates: GateReport | None
    allowed: list[Action]
    blocked: list[Blocked]
    history: list[DecisionView]


class DeploymentPage(Strict):
    items: list[DeploymentView]


class ServingPlan(Strict):
    """What a worker should load. Empty when nobody has approved anything."""

    family: str
    champion_id: UUID | None = None
    champion_sha256: str | None = None
    champion_version: str | None = None
    # Hash of the converted file a worker loads. None means it was never recorded: not servable.
    champion_runtime_sha256: str | None = None
    challenger_id: UUID | None = None
    challenger_sha256: str | None = None
    challenger_version: str | None = None
    challenger_runtime_sha256: str | None = None
    # The version the champion replaced: the last approved model to fall back to.
    baseline_id: UUID | None = None
    baseline_version: str | None = None
    baseline_runtime_sha256: str | None = None
    mode: Literal["off", "shadow", "canary"] = "off"
    percent: int = 0
