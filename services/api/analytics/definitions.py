"""Single source of truth for operational metric definitions (STEP_29).

Every metric states its grain, numerator, denominator and source so that two numbers with
similar labels can never silently use different populations. ``docs/analytics/
METRIC_DEFINITIONS.md`` and the dashboard tooltips are written from this catalogue, and a
test checks that the document lists every id defined here.

Grain: one row per stored call (``calls``), bucketed by the UTC date of ``processed_at``.
"Analysed" calls are those whose pipeline finished (``completed`` or ``flagged_for_review``);
``failed`` calls are counted but excluded from rate denominators.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Source = Literal["records", "ai_estimate", "human_verified"]
Kind = Literal["count", "ratio", "mean", "minutes", "hours"]


@dataclass(frozen=True)
class Metric:
    id: str
    label: str
    kind: Kind
    source: Source
    numerator: str
    denominator: str


CATALOGUE: tuple[Metric, ...] = (
    Metric("calls_total", "Calls in scope", "count", "records",
           "calls matching scope and filters, any status", "—"),
    Metric("analysed_calls", "Analysed calls", "count", "records",
           "status completed or flagged_for_review", "—"),
    Metric("failed_calls", "Failed analyses", "count", "records", "status failed", "—"),
    Metric("duplicate_audio_calls", "Calls sharing audio with another call", "count", "records",
           "analysed or failed calls whose submitted audio SHA-256 matches another call in scope",
           "—"),
    Metric("ai_qa_coverage", "AI QA coverage", "ratio", "ai_estimate",
           "analysed calls with an AI QA score", "analysed calls"),
    Metric("ai_flag_rate", "AI review flag rate", "ratio", "ai_estimate",
           "calls with status flagged_for_review", "analysed calls"),
    Metric("human_review_coverage", "Human review coverage", "ratio", "human_verified",
           "analysed calls whose review is independently approved", "analysed calls"),
    Metric("reviews_in_progress", "Reviews in progress", "count", "records",
           "reviews in draft or submitted state", "—"),
    Metric("reviewed_audio_minutes", "Reviewed audio minutes", "minutes", "human_verified",
           "sum of audio durations attested as played by the reviewer of approved reviews",
           "—"),
    Metric("review_turnaround", "Review turnaround (submit → decision)", "hours", "records",
           "hours from first submission to the approving or rejecting decision", "decided reviews"),
    Metric("ai_resolution_rate", "AI-estimated resolution", "ratio", "ai_estimate",
           "analysed calls the model labelled resolved",
           "analysed calls with any AI resolution label"),
    Metric("ai_escalation_rate", "AI-estimated escalation", "ratio", "ai_estimate",
           "analysed calls the model labelled escalated",
           "analysed calls with any AI resolution label"),
    Metric("verified_resolution_rate", "Verified resolution", "ratio", "human_verified",
           "approved reviews whose reviewer verified the outcome as resolved",
           "approved reviews with a verified outcome"),
    Metric("verified_escalation_rate", "Verified escalation", "ratio", "human_verified",
           "approved reviews whose verified outcome is escalated",
           "approved reviews with a verified outcome"),
    Metric("ai_verified_agreement", "AI vs verified outcome agreement", "ratio", "human_verified",
           "approved reviews where the AI label equals the verified outcome",
           "approved reviews with both an AI label and a verified outcome"),
    Metric("ai_qa_mean", "Mean AI QA score (0–5)", "mean", "ai_estimate",
           "sum of AI QA scores; reported only when one model version is in range",
           "analysed calls with an AI QA score"),
    Metric("human_qa_mean", "Mean reviewer QA override (1–5)", "mean", "human_verified",
           "sum of approved reviewer QA override scores", "approved reviews with an override"),
)  # fmt: skip

BY_ID = {metric.id: metric for metric in CATALOGUE}

# Drill-down segments: each maps to exactly one metric's numerator or denominator population.
SEGMENTS = (
    "all",
    "analysed",
    "failed",
    "ai_qa_scored",
    "flagged",
    "reviewed",
    "ai_resolution_known",
    "ai_resolved",
    "ai_escalated",
    "verified_known",
    "verified_resolved",
)
