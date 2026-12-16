"""API contracts for dataset versions. Aggregates and hashes only: no text, audio or names."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from ml.datasets.snapshot import Card, SourceRecord
from services.reviews.contracts import Strict


class DatasetVersionView(Strict):
    id: UUID
    card: Card
    permitted_percent: float
    status: Literal["current", "superseded", "expired"]
    registered_at: datetime


class DatasetVersionPage(Strict):
    items: list[DatasetVersionView]
    limit: int
    offset: int


class TrainingRecords(Strict):
    """Every reviewed call as a snapshot candidate, with its rights as of now."""

    records: list[SourceRecord]
    truncated: bool
