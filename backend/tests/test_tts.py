"""Tests for app/tts.py, written from the expected behavior rather than from the code.

ElevenLabs is never called: the client is replaced by a fake that records what it
receives and returns (or fails with) whatever each test needs.
"""

from types import SimpleNamespace

import httpx
import pytest
from elevenlabs.core.api_error import ApiError

import app.tts as tts_module
from app.config import settings
from app.tts import (
    TextToSpeechService,
    TTSProviderError,
    TTSQuotaError,
    TTSUnavailableError,
    clean_text_for_speech,
)


class FakeTextToSpeech:
    """Stands in for client.text_to_speech.

    It records the arguments of every call, yields the given chunks, then raises
    `error` if one is set. With chunks, the error models a stream cut off halfway;
    with chunks=(), a request that fails before any audio arrives.
    """

    def __init__(self, chunks=(b"fake-", b"mp3"), error=None):
        self.chunks = chunks
        self.error = error
        self.calls = []

    async def convert(self, **kwargs):
        self.calls.append(kwargs)
        for chunk in self.chunks:
            yield chunk
        if self.error:
            raise self.error


@pytest.fixture
def service(monkeypatch):
    """A TextToSpeechService with known settings and the ElevenLabs client replaced by a fake."""
    monkeypatch.setattr(settings, "enable_tts", True)
    monkeypatch.setattr(settings, "elevenlabs_api_key", "test-key")
    monkeypatch.setattr(settings, "elevenlabs_voice_id", "voice-a")
    monkeypatch.setattr(settings, "elevenlabs_model", "model-a")
    monkeypatch.setattr(settings, "tts_max_chars", 3000)
    svc = TextToSpeechService()
    svc.client = SimpleNamespace(text_to_speech=FakeTextToSpeech())
    return svc


def use_fake(service, **kwargs) -> FakeTextToSpeech:
    """Give the service a new fake ElevenLabs and return it, to inspect its calls."""
    fake = FakeTextToSpeech(**kwargs)
    service.client.text_to_speech = fake
    return fake


# ---- Cleaning: the voice reads the words, never the Markdown symbols ----


@pytest.mark.parametrize(
    ("markdown", "expected"),
    [
        pytest.param("**Group stage:** Bo3", "Group stage: Bo3", id="bold"),
        pytest.param("*italic*", "italic", id="italic"),
        pytest.param("***both***", "both", id="bold-italic"),
        pytest.param("__bold__ and _italic_", "bold and italic", id="underscore-emphasis"),
        pytest.param("~~old~~ new", "old new", id="strikethrough"),
        pytest.param("`top_k`", "top_k", id="inline-code"),
        pytest.param("# Rules", "Rules", id="heading"),
        pytest.param("## **Rules**", "Rules", id="bold-heading"),
        pytest.param("> quote", "quote", id="blockquote"),
        pytest.param("- one\n- two", "one\ntwo", id="dash-list"),
        pytest.param("* one\n* two", "one\ntwo", id="star-list"),
        pytest.param("+ one\n+ two", "one\ntwo", id="plus-list"),
        pytest.param("- a\n  - b", "a\nb", id="nested-list"),
        pytest.param("[rules](https://x.y)", "rules", id="link"),
        pytest.param("![logo](logo.png)", "logo", id="image"),
        pytest.param("Hi\n---\nBye", "Hi\nBye", id="dash-rule"),
        pytest.param("Hi\n***\nBye", "Hi\nBye", id="star-rule"),
        pytest.param(
            "| Team | Score |\n|---|---|\n| Amnesia | 3 |", "Team Score\nAmnesia 3", id="table"
        ),
        pytest.param(
            "| Team | Score |\n| :--- | ---: |\n| Amnesia | 3 |",
            "Team Score\nAmnesia 3",
            id="aligned-table",
        ),
        pytest.param("Hi\n```python\nx = 1\n```\nBye", "Hi\nBye", id="code-block"),
        pytest.param("Hi\n```python\nx = 1", "Hi", id="unclosed-code-block"),
        pytest.param("Hello   world", "Hello world", id="extra-spaces"),
        pytest.param("a\n\n\nb", "a\nb", id="empty-lines"),
    ],
)
def test_clean_text_strips_markdown(markdown, expected):
    assert clean_text_for_speech(markdown) == expected


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("Score 2-1 in the final", id="dash-in-text"),
        pytest.param("2 * 3 * 4", id="multiplication"),
        pytest.param("my_team_name and top_k", id="snake-case"),
        pytest.param("50% - 50%", id="spaced-dash"),
        pytest.param("1. First\n2. Second", id="numbered-list"),
        pytest.param("Best of 3 (Bo3)", id="parentheses"),
        pytest.param("Perché è così? 🎮", id="accents-and-emoji"),
    ],
)
def test_clean_text_keeps_plain_text(text):
    assert clean_text_for_speech(text) == text


def test_clean_text_drops_bare_urls():
    """A voice reading a URL spells it out character by character."""
    result = clean_text_for_speech("Read the rules at https://amnesia.gg/rules today")
    assert "http" not in result
    assert "amnesia.gg" not in result
    assert result.startswith("Read the rules at")
    assert result.endswith("today")


def test_clean_text_drops_html_tags():
    """Gemini sometimes puts <br> inside table cells."""
    result = clean_text_for_speech("Line one<br>Line two")
    assert "<" not in result
    assert ">" not in result
    assert "Line one" in result
    assert "Line two" in result
    assert "oneLine" not in result  # the two parts must not be glued together


# ---- Input limits ----


@pytest.mark.asyncio
async def test_limit_applies_to_cleaned_text(service, monkeypatch):
    """Markdown symbols are not spoken, so they must not count against the limit."""
    monkeypatch.setattr(settings, "tts_max_chars", 5)
    assert await service.synthesize("**Hello**") == b"fake-mp3"


@pytest.mark.asyncio
async def test_text_at_exact_limit_is_accepted(service, monkeypatch):
    monkeypatch.setattr(settings, "tts_max_chars", 5)
    assert await service.synthesize("Hello") == b"fake-mp3"


@pytest.mark.asyncio
async def test_text_over_limit_is_rejected_without_calling_elevenlabs(service, monkeypatch):
    monkeypatch.setattr(settings, "tts_max_chars", 5)
    fake = use_fake(service)
    with pytest.raises(ValueError, match="maximum length"):
        await service.synthesize("Hello!")
    assert fake.calls == []


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("   \n  ", id="whitespace"),
        pytest.param("**  **", id="markdown-only"),
        pytest.param("---", id="rule-only"),
        pytest.param("```\nprint('hi')\n```", id="code-only"),
    ],
)
@pytest.mark.asyncio
async def test_nothing_to_say_is_rejected_without_calling_elevenlabs(service, text):
    fake = use_fake(service)
    with pytest.raises(ValueError, match="empty"):
        await service.synthesize(text)
    assert fake.calls == []


# ---- What is sent to ElevenLabs, and what comes back ----


@pytest.mark.asyncio
async def test_sends_cleaned_text_with_configured_voice_and_model(service):
    fake = use_fake(service)
    await service.synthesize("**Hello** world")
    assert len(fake.calls) == 1
    call = fake.calls[0]
    assert call["text"] == "Hello world"
    assert call["voice_id"] == "voice-a"
    assert call["model_id"] == "model-a"


@pytest.mark.asyncio
async def test_requests_mp3_audio(service):
    """The /tts route serves audio/mpeg, so ElevenLabs must be asked for MP3."""
    fake = use_fake(service)
    await service.synthesize("Hello")
    assert fake.calls[0]["output_format"].startswith("mp3_")


@pytest.mark.asyncio
async def test_returns_all_chunks_joined_in_order(service):
    use_fake(service, chunks=(b"a", b"b", b"c"))
    assert await service.synthesize("Hello") == b"abc"


# ---- Cache ----


@pytest.mark.asyncio
async def test_same_text_is_generated_once(service):
    fake = use_fake(service)
    first = await service.synthesize("Hello")
    second = await service.synthesize("Hello")
    assert first == second == b"fake-mp3"
    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_same_spoken_text_with_different_markdown_is_generated_once(service):
    fake = use_fake(service)
    await service.synthesize("**Hello**")
    await service.synthesize("Hello")
    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_different_texts_are_generated_separately(service):
    fake = use_fake(service)
    await service.synthesize("Hello")
    await service.synthesize("Goodbye")
    assert len(fake.calls) == 2


@pytest.mark.parametrize("setting", ["elevenlabs_voice_id", "elevenlabs_model"])
@pytest.mark.asyncio
async def test_changing_voice_or_model_does_not_reuse_cached_audio(service, monkeypatch, setting):
    fake = use_fake(service)
    await service.synthesize("Hello")
    monkeypatch.setattr(settings, setting, "something-else")
    await service.synthesize("Hello")
    assert len(fake.calls) == 2


@pytest.mark.asyncio
async def test_full_cache_drops_the_oldest_entry(service, monkeypatch):
    monkeypatch.setattr(tts_module, "CACHE_SIZE", 2)
    fake = use_fake(service)
    for text in ("a", "b", "c"):  # "a" no longer fits
        await service.synthesize(text)
    await service.synthesize("c")
    await service.synthesize("b")
    assert len(fake.calls) == 3  # "b" and "c" were still cached
    await service.synthesize("a")
    assert len(fake.calls) == 4  # "a" had to be generated again


@pytest.mark.asyncio
async def test_full_cache_keeps_recently_used_entries(service, monkeypatch):
    monkeypatch.setattr(tts_module, "CACHE_SIZE", 2)
    fake = use_fake(service)
    await service.synthesize("a")
    await service.synthesize("b")
    await service.synthesize("a")  # "a" is now the most recently used
    await service.synthesize("c")  # so "b" is the one to drop
    await service.synthesize("a")
    assert len(fake.calls) == 3  # "a" was still cached
    await service.synthesize("b")
    assert len(fake.calls) == 4  # "b" had to be generated again


# ---- Failures: mapped to our own errors, and never cached ----


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        pytest.param(
            ApiError(status_code=429, body={"detail": {"status": "too_many_concurrent_requests"}}),
            TTSQuotaError,
            id="rate-limit-429",
        ),
        pytest.param(
            ApiError(status_code=401, body={"detail": {"status": "quota_exceeded"}}),
            TTSQuotaError,
            id="quota-exceeded-401",
        ),
        pytest.param(
            ApiError(status_code=401, body={"detail": {"status": "invalid_api_key"}}),
            TTSProviderError,
            id="invalid-key-401",
        ),
        pytest.param(
            ApiError(status_code=402, body={"detail": {"status": "paid_plan_required"}}),
            TTSProviderError,
            id="paid-plan-402",
        ),
        pytest.param(
            ApiError(status_code=400, body={"detail": {"status": "invalid_request"}}),
            TTSProviderError,
            id="bad-request-400",
        ),
        pytest.param(ApiError(status_code=500, body=None), TTSProviderError, id="server-500"),
        pytest.param(ConnectionError("network down"), TTSProviderError, id="no-network"),
        pytest.param(httpx.ReadTimeout("timed out"), TTSProviderError, id="timeout"),
    ],
)
@pytest.mark.asyncio
async def test_failures_are_mapped_to_tts_errors(service, error, expected):
    use_fake(service, chunks=(), error=error)
    with pytest.raises(expected):
        await service.synthesize("Hello")


@pytest.mark.asyncio
async def test_paid_voice_error_explains_the_cause(service):
    """A 402 means the configured voice is not usable on this plan: say so in the logs."""
    error = ApiError(status_code=402, body={"detail": {"status": "paid_plan_required"}})
    use_fake(service, chunks=(), error=error)
    with pytest.raises(TTSProviderError, match="paid"):
        await service.synthesize("Hello")


@pytest.mark.asyncio
async def test_failure_is_not_cached(service):
    use_fake(service, chunks=(), error=ApiError(status_code=500, body=None))
    with pytest.raises(TTSProviderError):
        await service.synthesize("Hello")

    retry = use_fake(service)
    assert await service.synthesize("Hello") == b"fake-mp3"
    assert len(retry.calls) == 1


@pytest.mark.asyncio
async def test_stream_cut_off_halfway_is_an_error_and_not_cached(service):
    use_fake(service, chunks=(b"half-",), error=ConnectionError("connection reset"))
    with pytest.raises(TTSProviderError):
        await service.synthesize("Hello")

    retry = use_fake(service)
    assert await service.synthesize("Hello") == b"fake-mp3"
    assert len(retry.calls) == 1


@pytest.mark.asyncio
async def test_empty_audio_is_an_error_and_not_cached(service):
    """A successful response with no audio would play as 0 seconds of silence."""
    use_fake(service, chunks=())
    with pytest.raises(TTSProviderError):
        await service.synthesize("Hello")

    retry = use_fake(service)
    assert await service.synthesize("Hello") == b"fake-mp3"
    assert len(retry.calls) == 1


# ---- Configuration ----


@pytest.mark.parametrize(
    ("enabled", "api_key"),
    [
        pytest.param(False, "test-key", id="disabled"),
        pytest.param(True, None, id="no-key"),
        pytest.param(True, "", id="empty-key"),
    ],
)
def test_service_is_unavailable_without_tts_enabled_and_a_key(monkeypatch, enabled, api_key):
    monkeypatch.setattr(settings, "enable_tts", enabled)
    monkeypatch.setattr(settings, "elevenlabs_api_key", api_key)
    with pytest.raises(TTSUnavailableError):
        TextToSpeechService()
