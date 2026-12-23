import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.agents.report import compile_report
from src.agents.transcription import _check_cache, _save_cache, run_transcription
from src.graph.state import TranscriptionResult
from tests.conftest import make_intake_result, make_qa_scores, make_summary


def _make_mock_segment(text, start, end, avg_logprob=-0.1, no_speech_prob=0.05):
    seg = MagicMock()
    seg.text = text
    seg.start = start
    seg.end = end
    seg.avg_logprob = avg_logprob
    seg.no_speech_prob = no_speech_prob
    return seg


class TestRunTranscription:
    @patch("src.agents.transcription._get_whisper_model")
    def test_successful_transcription(self, mock_get_model: MagicMock) -> None:
        mock_model = MagicMock()
        mock_get_model.return_value = mock_model

        seg1 = _make_mock_segment("Hello.", 0.0, 1.0, -0.1)
        seg2 = _make_mock_segment("I have a billing issue.", 1.0, 3.0, -0.2)
        mock_info = MagicMock()
        mock_model.transcribe.return_value = (
            iter([seg1, seg2]),
            mock_info,
        )

        intake = make_intake_result()
        result = run_transcription(intake, confidence_threshold=0.3, halt_ratio=0.8)

        assert isinstance(result, TranscriptionResult)
        assert result.call_id == intake.call_id
        assert len(result.segments) == 2
        assert result.flagged_for_review is False

    @patch("src.agents.transcription._get_whisper_model")
    def test_flags_low_confidence_call(self, mock_get_model: MagicMock) -> None:
        mock_model = MagicMock()
        mock_get_model.return_value = mock_model

        seg1 = _make_mock_segment("mumble", 0.0, 1.0, -2.0, no_speech_prob=0.8)
        seg2 = _make_mock_segment("mumble", 1.0, 2.0, -2.5, no_speech_prob=0.9)
        mock_info = MagicMock()
        mock_model.transcribe.return_value = (
            iter([seg1, seg2]),
            mock_info,
        )

        intake = make_intake_result()
        result = run_transcription(intake, confidence_threshold=0.3, halt_ratio=0.5)

        assert result.flagged_for_review is True


class TestSpokenLanguage:
    @pytest.mark.parametrize(
        ("detected", "probability", "expected"),
        [("fr", 0.98, "fr"), ("en", 0.5, "en"), ("nn", 0.31, None)],
    )
    @patch("src.agents.transcription._get_whisper_model")
    def test_detected_language_reaches_the_report(
        self, get_model: MagicMock, detected: str, probability: float, expected: str | None
    ) -> None:
        whisper = get_model.return_value
        whisper.transcribe.return_value = (
            iter([_make_mock_segment("Bonjour.", 0.0, 1.0)]),
            SimpleNamespace(language=detected, language_probability=probability),
        )
        intake = make_intake_result()
        result = run_transcription(intake)

        # English must never be forced on a caller who speaks another language.
        assert whisper.transcribe.call_args.kwargs["language"] is None
        assert result.language == expected
        report = compile_report(intake, result, make_summary(), make_qa_scores(), "trace")
        assert json.loads(report.model_dump_json())["language"] == expected

    @patch("src.agents.transcription._get_whisper_model")
    def test_silence_has_no_language(self, get_model: MagicMock) -> None:
        get_model.return_value.transcribe.return_value = (
            iter([]),
            SimpleNamespace(language="en", language_probability=0.99),
        )
        assert run_transcription(make_intake_result()).language is None

    def test_cache_keeps_the_language_and_the_public_transcript_hides_it(self) -> None:
        intake = make_intake_result()
        result = TranscriptionResult(
            call_id=intake.call_id,
            full_text="Bonjour.",
            segments=[],
            overall_confidence=0.9,
            flagged_for_review=False,
            language="fr",
        )
        with patch("src.database.connection.get_session") as get_session:
            _save_cache("a" * 64, result, MagicMock())
            entry = get_session.return_value.add.call_args.args[0]
            query = get_session.return_value.query.return_value
            query.filter_by.return_value.first.return_value = entry
            cached = _check_cache("a" * 64, MagicMock())
        assert cached is not None
        assert cached.language == "fr"
        assert "language" not in result.model_dump()
        schema = TranscriptionResult.model_json_schema(mode="serialization")
        assert "language" not in schema["properties"]
