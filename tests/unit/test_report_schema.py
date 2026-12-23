"""The public report must satisfy the date-time format that the web client validates."""

import json
from datetime import UTC, datetime, timedelta, timezone

import pytest

from services.api.schemas import Report
from src.agents.report import compile_report
from tests.conftest import (
    make_intake_result,
    make_qa_scores,
    make_summary,
    make_transcription,
)


@pytest.mark.parametrize(
    ("stored", "public"),
    [
        (datetime(2026, 12, 23, 10, 23, 27), "2026-12-23T10:23:27Z"),
        (datetime(2026, 12, 23, 10, 23, 27, tzinfo=UTC), "2026-12-23T10:23:27Z"),
        (
            datetime(2026, 12, 23, 11, 23, 27, tzinfo=timezone(timedelta(hours=1))),
            "2026-12-23T11:23:27+01:00",
        ),
    ],
)
def test_processed_at_always_carries_an_offset(stored: datetime, public: str) -> None:
    report = compile_report(
        make_intake_result(), make_transcription(), make_summary(), make_qa_scores(), "trace"
    )
    report.processed_at = stored
    assert json.loads(Report.from_report(report).model_dump_json())["processed_at"] == public
