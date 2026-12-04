"""Typed analytics responses; every ratio carries its numerator and denominator."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from services.api.analytics.definitions import Kind, Source


class AnalyticsFilters(BaseModel):
    date_from: date
    date_to: date
    language: str | None = None
    team: str | None = None
    agent_id: UUID | None = None
    model_version_id: str | None = None


class MetricValue(BaseModel):
    id: str
    label: str
    kind: Kind
    source: Source
    numerator_definition: str
    denominator_definition: str
    numerator: float | None = None
    denominator: int | None = None
    value: float | None = None
    n: int = Field(ge=0)
    p50: float | None = None
    p95: float | None = None
    note: str | None = None


class BreakdownRow(BaseModel):
    key: str
    label: str
    calls: int = Field(ge=0)
    analysed: int = Field(ge=0)
    ai_qa_scored: int = Field(ge=0)
    reviewed: int = Field(ge=0)
    ai_resolution_known: int = Field(ge=0)
    ai_resolved: int = Field(ge=0)
    verified_known: int = Field(ge=0)
    verified_resolved: int = Field(ge=0)
    ai_qa_mean: float | None = None
    model_versions: int = Field(ge=0)


class TrendBucket(BaseModel):
    bucket: date
    calls: int = Field(ge=0)
    analysed: int = Field(ge=0)
    ai_qa_scored: int = Field(ge=0)
    reviewed: int = Field(ge=0)
    ai_resolution_known: int = Field(ge=0)
    ai_resolved: int = Field(ge=0)
    verified_known: int = Field(ge=0)
    verified_resolved: int = Field(ge=0)
    model_versions: int = Field(ge=0)
    comparable: bool


class Reconciliation(BaseModel):
    calls_total: int = Field(ge=0)
    by_status: dict[str, int]
    status_sum_matches: bool
    trend_sum_matches: bool


class AnalyticsSummary(BaseModel):
    scope: Literal["owned_calls", "tenant"]
    role: Literal["agent", "supervisor", "admin"]
    filters: AnalyticsFilters
    bucket: Literal["day", "week"]
    timezone: Literal["UTC"] = "UTC"
    metrics: list[MetricValue]
    trend: list[TrendBucket]
    by_agent: list[BreakdownRow]
    by_team: list[BreakdownRow]
    by_language: list[BreakdownRow]
    by_model_version: list[BreakdownRow]
    reconciliation: Reconciliation
    mixed_model_versions: bool
    generated_at: datetime


class AnalyticsCallRow(BaseModel):
    call_id: UUID
    processed_at: datetime
    agent_id: UUID
    agent_name: str
    team: str | None
    language: str
    status: str
    ai_qa_score: float | None
    ai_resolution: str | None
    review_state: str | None
    verified_resolution: str | None
    model_version_id: str | None


class AnalyticsCallPage(BaseModel):
    segment: str
    total: int = Field(ge=0)
    limit: int
    offset: int
    items: list[AnalyticsCallRow]
