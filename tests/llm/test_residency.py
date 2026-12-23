"""Nothing leaves the machine unless two settings and active redaction all agree."""

from unittest.mock import MagicMock, patch

import pytest

from src.agents.summarization import SummarizationError, run_summarization
from src.services.model_runs import capture_model_runs
from src.utils.config import load_config
from src.utils.llm_factory import (
    CLOUD_PROVIDERS,
    CloudEgressPolicyError,
    get_llm,
    redacted_egress,
)
from tests.conftest import make_summary, make_transcription


@pytest.fixture(autouse=True)
def no_opt_in(monkeypatch):
    for name in ("ALLOW_CLOUD_LLM_EGRESS", "REQUIRE_PII_REDACTION_FOR_CLOUD_LLM", "LLM_PROVIDER"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("provider", sorted(CLOUD_PROVIDERS))
def test_cloud_is_blocked_until_every_condition_holds(monkeypatch, provider):
    with redacted_egress(), pytest.raises(CloudEgressPolicyError, match="ALLOW_CLOUD_LLM_EGRESS"):
        get_llm(provider)
    monkeypatch.setenv("ALLOW_CLOUD_LLM_EGRESS", "true")
    with pytest.raises(CloudEgressPolicyError):  # a caller that does not redact
        get_llm(provider)
    for value in ("false", "0", "", "maybe"):
        monkeypatch.setenv("REQUIRE_PII_REDACTION_FOR_CLOUD_LLM", value)
        with redacted_egress(), pytest.raises(CloudEgressPolicyError):
            get_llm(provider)


def test_the_default_provider_is_local():
    with (
        patch("src.utils.llm_factory.require_local_model"),
        patch("langchain_openai.ChatOpenAI") as local,
    ):
        assert get_llm() is local.return_value
    assert "127.0.0.1" in str(local.call_args.kwargs["base_url"])
    assert load_config().llm_provider == "ollama"


def model(result):
    llm = MagicMock()
    llm.model_name = "hosted"
    llm.with_structured_output.return_value = llm
    llm.invoke.return_value = result
    return llm


def test_messages_to_a_cloud_model_are_redacted_and_local_ones_are_not(monkeypatch):
    monkeypatch.setenv("ALLOW_CLOUD_LLM_EGRESS", "true")
    transcript = make_transcription()
    private = "Je m'appelle Karim Alaoui, CIN AB123456, 12 rue des Orangers."
    transcript.segments[0].text = transcript.full_text = private
    sent = {}
    for provider in ("groq", "ollama"):
        llm = model(make_summary(call_id=transcript.call_id))
        with patch("src.agents.summarization.get_llm", return_value=llm):
            run_summarization(transcript, provider=provider)
        sent[provider] = str(llm.invoke.call_args)
    for value in ("Karim Alaoui", "AB123456", "rue des Orangers"):
        assert value not in sent["groq"] and value in sent["ollama"]


def test_a_blocked_call_stops_at_once_with_a_safe_code():
    with capture_model_runs() as events, pytest.raises(SummarizationError):
        run_summarization(make_transcription(), provider="groq", max_retries=3)
    assert [e.error_code for e in events] == ["cloud_egress_blocked"]


def test_config_repr_hides_secrets(monkeypatch):
    names = ("OPENAI_API_KEY", "LANGCHAIN_API_KEY", "DB_ENCRYPTION_KEY")
    for name in names:
        monkeypatch.setenv(name, f"synthetic-{name}")
    config = load_config()
    assert config.openai_api_key == "synthetic-OPENAI_API_KEY"  # pragma: allowlist secret
    assert "synthetic-" not in repr(config) + str(config)
