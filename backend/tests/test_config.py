import os

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_settings_default():
    """Test that default settings are loaded correctly."""
    os.environ["GOOGLE_API_KEY"] = "fake-key"
    os.environ["LLM_MODEL"] = "gemini-2.0-flash"
    os.environ["EMBEDDING_MODEL"] = "text-embedding-004"
    os.environ["ENABLE_GOOGLE_SEARCH"] = "true"

    settings = Settings()
    assert settings.google_api_key == "fake-key"
    assert settings.llm_model == "gemini-2.0-flash"
    assert settings.embedding_model == "text-embedding-004"
    assert settings.enable_google_search is True
    assert settings.google_cloud_location == "europe-west1"


def test_tts_max_concurrency_defaults_to_the_free_plan_limit(monkeypatch):
    monkeypatch.delenv("TTS_MAX_CONCURRENCY", raising=False)
    assert Settings(_env_file=None).tts_max_concurrency == 2


@pytest.mark.parametrize("value", ["0", "-1"])
def test_tts_max_concurrency_must_allow_at_least_one_call(monkeypatch, value):
    """With 0 slots every request would wait forever: refuse it at startup."""
    monkeypatch.setenv("TTS_MAX_CONCURRENCY", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_llm_timeout_defaults_to_one_minute(monkeypatch):
    monkeypatch.delenv("LLM_TIMEOUT_SECONDS", raising=False)
    assert Settings(_env_file=None).llm_timeout_seconds == 60


@pytest.mark.parametrize("value", ["0", "-1"])
def test_llm_timeout_must_be_at_least_one_second(monkeypatch, value):
    """A zero timeout would make every Gemini call fail at once: refuse it at startup."""
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
