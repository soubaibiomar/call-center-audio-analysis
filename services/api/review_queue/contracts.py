"""Typed contracts for the active-learning queue; no caller, owner or transcript text leaves."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from ml.active_learning.selection import Method, Restriction, Signal
from services.reviews.call_contracts import Digest
from services.reviews.contracts import Strict


class PermissionRequest(Strict):
    call_id: UUID
    consent_to_train: bool
    audio_sha256: Digest
    conversation_key: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
        | None
    ) = None
    evidence: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class PermissionView(Strict):
    id: UUID
    call_id: UUID
    consent_to_train: bool
    revoked: bool
    created_at: datetime


class PriorityItem(Strict):
    rank: int
    call_id: UUID
    processed_at: datetime
    language: str | None
    duration_seconds: float
    review_minutes: float
    score: float
    signals: dict[Signal, float | None]
    chips: list[Signal]
    reasons: list[str]
    uncertain: bool
    low_confidence_share: float


class QueueSettingsView(Strict):
    weights: dict[Signal, float]
    method: Method
    review_minutes_per_audio_minute: float
    low_confidence: float
    near_duplicate: float
    max_owner_share: float
    max_language_share: float
    language_target_minutes: float
    config_digest: str


class ActiveLearningQueue(Strict):
    items: list[PriorityItem]
    pool: int
    eligible: int
    already_labelled: int
    excluded: dict[Restriction, int]
    duplicates_skipped: int
    near_duplicates_skipped: int
    over_budget_skipped: int
    budget_minutes: float
    used_minutes: float
    caps_relaxed: bool
    disagreement_available: bool
    labelled_minutes_by_language: dict[str, float]
    settings: QueueSettingsView
    caveats: list[str] = Field(default_factory=list)
