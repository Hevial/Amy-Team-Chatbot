"""Tests for app/tts.py, written from the expected behavior rather than from the code.

ElevenLabs is never called: the client is replaced by a fake that records what it
receives and returns (or fails with) whatever each test needs.
"""

import asyncio
import contextlib
import gc
from types import SimpleNamespace

import httpx
import pytest
from elevenlabs.core.api_error import ApiError

import app.tts as tts_module
from app.config import settings
from app.tts import (
    TextToSpeechService,
    TTSBusyError,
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
def tts_settings(monkeypatch):
    """Known settings, so the tests don't depend on the local .env file."""
    monkeypatch.setattr(settings, "enable_tts", True)
    monkeypatch.setattr(settings, "elevenlabs_api_key", "test-key")
    monkeypatch.setattr(settings, "elevenlabs_voice_id", "voice-a")
    monkeypatch.setattr(settings, "elevenlabs_model", "model-a")
    monkeypatch.setattr(settings, "tts_max_chars", 3000)
    monkeypatch.setattr(settings, "tts_max_concurrency", 2)


@pytest.fixture
def service(tts_settings):
    """A TextToSpeechService with the ElevenLabs client replaced by a fake."""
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
        pytest.param("Bans come first [1][3].", "Bans come first.", id="citations"),
        pytest.param("**Bans** first [2], then picks.", "Bans first, then picks.", id="bold-cited"),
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
        pytest.param("The first pick is picks[1]", id="index-not-a-citation"),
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

# The body ElevenLabs sends when the account already has its maximum of requests
# running in parallel (2 on the free plan), copied from a real response.
CONCURRENT_LIMIT_BODY = {
    "detail": {
        "type": "rate_limit_error",
        "code": "concurrent_limit_exceeded",
        "message": "Too many concurrent requests.",
        "status": "too_many_concurrent_requests",
    }
}
QUOTA_BODY = {
    "detail": {
        "type": "quota_error",
        "code": "quota_exceeded",
        "message": "You have exceeded your quota.",
        "status": "quota_exceeded",
    }
}


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        # A 429 means "busy, try again soon", unless the credits have run out.
        pytest.param(
            ApiError(status_code=429, body=CONCURRENT_LIMIT_BODY),
            TTSBusyError,
            id="concurrent-limit-429",
        ),
        pytest.param(
            ApiError(
                status_code=429,
                body={"detail": {"code": "system_busy", "status": "system_busy"}},
            ),
            TTSBusyError,
            id="system-busy-429",
        ),
        pytest.param(ApiError(status_code=429, body=None), TTSBusyError, id="bare-429"),
        pytest.param(
            ApiError(status_code=429, body="Too Many Requests"),
            TTSBusyError,
            id="text-body-429",
        ),
        pytest.param(
            ApiError(status_code=429, body=QUOTA_BODY), TTSQuotaError, id="quota-exceeded-429"
        ),
        pytest.param(
            ApiError(status_code=401, body=QUOTA_BODY), TTSQuotaError, id="quota-exceeded-401"
        ),
        pytest.param(
            ApiError(status_code=401, body={"detail": {"status": "quota_exceeded"}}),
            TTSQuotaError,
            id="quota-exceeded-401-status-only",
        ),
        pytest.param(
            ApiError(status_code=401, body="Unauthorized"),
            TTSProviderError,
            id="text-body-401",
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
        pytest.param(
            ApiError(status_code=500, body={"error": "Internal Server Error"}),
            TTSProviderError,
            id="server-500-without-detail",
        ),
        pytest.param(ConnectionError("network down"), TTSProviderError, id="no-network"),
        pytest.param(httpx.ReadTimeout("timed out"), TTSProviderError, id="timeout"),
    ],
)
@pytest.mark.asyncio
async def test_failures_are_mapped_to_tts_errors(service, error, expected):
    use_fake(service, chunks=(), error=error)
    with pytest.raises(expected) as excinfo:
        await service.synthesize("Hello")
    # Exactly this class: pytest.raises also accepts subclasses, and the route
    # answers busy (503) and quota (429) differently.
    assert type(excinfo.value) is expected


@pytest.mark.asyncio
async def test_paid_voice_error_explains_the_cause(service):
    """A 402 means the configured voice is not usable on this plan: say so in the logs."""
    error = ApiError(status_code=402, body={"detail": {"status": "paid_plan_required"}})
    use_fake(service, chunks=(), error=error)
    with pytest.raises(TTSProviderError, match="paid"):
        await service.synthesize("Hello")


@pytest.mark.parametrize(
    ("body", "code"),
    [
        pytest.param(CONCURRENT_LIMIT_BODY, "concurrent_limit_exceeded", id="busy"),
        pytest.param(QUOTA_BODY, "quota_exceeded", id="quota"),
    ],
)
@pytest.mark.asyncio
async def test_rate_limit_is_logged_in_one_short_line(service, caplog, body, code):
    """The log says what happened (status and code), without the response headers."""
    error = ApiError(status_code=429, headers={"x-trace-id": "trace-123"}, body=body)
    use_fake(service, chunks=(), error=error)
    with caplog.at_level("WARNING"), pytest.raises((TTSBusyError, TTSQuotaError)):
        await service.synthesize("Hello")

    messages = [record.getMessage() for record in caplog.records]
    assert any("429" in message and code in message for message in messages)
    assert "trace-123" not in caplog.text


@pytest.mark.parametrize(
    ("fake", "expected"),
    [
        pytest.param(
            {"chunks": (), "error": ApiError(status_code=500, body=None)},
            TTSProviderError,
            id="provider-error",
        ),
        pytest.param(
            {"chunks": (), "error": ApiError(status_code=429, body=CONCURRENT_LIMIT_BODY)},
            TTSBusyError,
            id="busy",
        ),
        pytest.param(
            {"chunks": (b"half-",), "error": ConnectionError("connection reset")},
            TTSProviderError,
            id="stream-cut-off-halfway",
        ),
        # A successful response with no audio would play as 0 seconds of silence.
        pytest.param({"chunks": ()}, TTSProviderError, id="empty-audio"),
    ],
)
@pytest.mark.asyncio
async def test_failure_is_an_error_and_not_cached(service, fake, expected):
    """The next request for the same text must call ElevenLabs again."""
    use_fake(service, **fake)
    with pytest.raises(expected):
        await service.synthesize("Hello")

    retry = use_fake(service)
    assert await service.synthesize("Hello") == b"fake-mp3"
    assert len(retry.calls) == 1


# ---- Concurrency: at most tts_max_concurrency calls to ElevenLabs at once ----
# ElevenLabs rejects requests beyond the plan's parallel limit (2 on the free plan),
# and the limit is per account: every visitor shares it. Extra requests must wait
# their turn instead of failing.


class GatedTextToSpeech:
    """A fake ElevenLabs that holds every call until the test opens the gate.

    It counts the calls running at the same moment. Each call returns its own text
    as the audio, so every caller can check it got its own result. Texts listed in
    `errors` fail with that error once the gate opens.
    """

    def __init__(self, errors=None):
        self.gate = asyncio.Event()
        self.errors = errors or {}
        self.calls = []
        self.running = 0
        self.max_running = 0

    async def convert(self, **kwargs):
        self.calls.append(kwargs)
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        try:
            await self.gate.wait()
            if kwargs["text"] in self.errors:
                raise self.errors[kwargs["text"]]
            yield kwargs["text"].encode()
        finally:
            self.running -= 1


def limited_service(monkeypatch, limit, errors=None):
    """A service allowed `limit` calls at once, and the gated fake it calls."""
    monkeypatch.setattr(settings, "tts_max_concurrency", limit)
    svc = TextToSpeechService()
    fake = GatedTextToSpeech(errors)
    svc.client = SimpleNamespace(text_to_speech=fake)
    return svc, fake


async def let_tasks_run():
    """Give every started task the chance to run until it blocks."""
    for _ in range(20):
        await asyncio.sleep(0)


@pytest.mark.parametrize("limit", [1, 2, 3])
@pytest.mark.asyncio
async def test_no_more_than_the_limit_call_elevenlabs_at_once(tts_settings, monkeypatch, limit):
    svc, fake = limited_service(monkeypatch, limit)
    texts = [f"text {i}" for i in range(5)]

    tasks = [asyncio.create_task(svc.synthesize(text)) for text in texts]
    await let_tasks_run()
    assert fake.running == limit  # the others are waiting, not failing

    fake.gate.set()
    async with asyncio.timeout(2):
        results = await asyncio.gather(*tasks)

    assert fake.max_running == limit
    assert len(fake.calls) == len(texts)  # every waiting request got its turn
    assert results == [text.encode() for text in texts]  # each one got its own audio


@pytest.mark.asyncio
async def test_cached_audio_does_not_wait_for_a_free_slot(tts_settings, monkeypatch):
    svc, fake = limited_service(monkeypatch, 2)
    fake.gate.set()
    await svc.synthesize("cached")

    fake.gate.clear()  # from now on, new calls to ElevenLabs hang
    slow = [asyncio.create_task(svc.synthesize(f"slow {i}")) for i in range(2)]
    await let_tasks_run()
    assert fake.running == 2  # both slots are taken

    async with asyncio.timeout(1):
        assert await svc.synthesize("cached") == b"cached"

    fake.gate.set()
    async with asyncio.timeout(2):
        await asyncio.gather(*slow)


@pytest.mark.asyncio
async def test_failed_calls_give_their_slot_back(tts_settings, monkeypatch):
    """If a failure kept its slot, two failures would block the voice for good."""
    errors = {
        "server error": ApiError(status_code=500, body=None),
        "busy": ApiError(status_code=429, body=CONCURRENT_LIMIT_BODY),
        "cut off": ConnectionError("connection reset"),
    }
    svc, fake = limited_service(monkeypatch, 2, errors)
    fake.gate.set()

    for text in errors:
        with pytest.raises((TTSProviderError, TTSBusyError)):
            await svc.synthesize(text)

    async with asyncio.timeout(1):
        assert await svc.synthesize("works") == b"works"


@pytest.mark.asyncio
async def test_cancelled_request_gives_its_slot_back(tts_settings, monkeypatch):
    """A cancelled request (the client went away) must not keep its slot."""
    svc, fake = limited_service(monkeypatch, 1)

    cancelled = asyncio.create_task(svc.synthesize("cancelled"))
    await let_tasks_run()
    cancelled.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await cancelled

    fake.gate.set()
    async with asyncio.timeout(1):
        assert await svc.synthesize("next") == b"next"


# ---- Identical requests in flight share one call to ElevenLabs ----
# The cache helps only once the audio is ready. Until then, every click on the same
# answer would pay for the same audio again (seen in the logs: 1502 characters
# synthesized twice while a user clicked repeatedly).


async def start(svc, *texts):
    """Start one request per text, and let them all reach ElevenLabs or the queue."""
    tasks = [asyncio.create_task(svc.synthesize(text)) for text in texts]
    await let_tasks_run()
    return tasks


async def cancel(task):
    """Cancel a request as FastAPI does when the client goes away, and wait for it."""
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


@pytest.mark.asyncio
async def test_identical_requests_in_flight_share_one_call(tts_settings, monkeypatch):
    svc, fake = limited_service(monkeypatch, 2)
    tasks = await start(svc, "Hello", "Hello", "Hello")

    fake.gate.set()
    async with asyncio.timeout(2):
        results = await asyncio.gather(*tasks)

    assert len(fake.calls) == 1
    assert results == [b"Hello"] * 3


@pytest.mark.asyncio
async def test_requests_with_the_same_spoken_text_share_one_call(tts_settings, monkeypatch):
    """The Markdown differs, the words the voice reads do not."""
    svc, fake = limited_service(monkeypatch, 2)
    tasks = await start(svc, "**Hello**", "Hello", "_Hello_")

    fake.gate.set()
    async with asyncio.timeout(2):
        results = await asyncio.gather(*tasks)

    assert len(fake.calls) == 1
    assert results == [b"Hello"] * 3


@pytest.mark.asyncio
async def test_different_requests_in_flight_are_not_merged(tts_settings, monkeypatch):
    svc, fake = limited_service(monkeypatch, 2)
    tasks = await start(svc, "first", "second")

    fake.gate.set()
    async with asyncio.timeout(2):
        results = await asyncio.gather(*tasks)

    assert len(fake.calls) == 2
    assert results == [b"first", b"second"]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        pytest.param(ApiError(status_code=500, body=None), TTSProviderError, id="provider"),
        pytest.param(
            ApiError(status_code=429, body=CONCURRENT_LIMIT_BODY), TTSBusyError, id="busy"
        ),
    ],
)
@pytest.mark.asyncio
async def test_shared_failure_reaches_every_waiter_and_is_retried(
    tts_settings, monkeypatch, error, expected
):
    svc, fake = limited_service(monkeypatch, 2, {"Hello": error})
    tasks = await start(svc, "Hello", "Hello", "Hello")

    fake.gate.set()
    async with asyncio.timeout(2):
        results = await asyncio.gather(*tasks, return_exceptions=True)

    assert len(fake.calls) == 1
    assert all(type(result) is expected for result in results)

    # The failed call must not stay "in flight": the next request tries again.
    fake.errors.clear()
    async with asyncio.timeout(1):
        assert await svc.synthesize("Hello") == b"Hello"
    assert len(fake.calls) == 2


@pytest.mark.asyncio
async def test_one_waiter_leaving_does_not_cancel_the_others(tts_settings, monkeypatch):
    svc, fake = limited_service(monkeypatch, 2)
    leaving, staying = await start(svc, "Hello", "Hello")

    await cancel(leaving)
    fake.gate.set()
    async with asyncio.timeout(2):
        assert await staying == b"Hello"

    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_audio_is_cached_even_if_every_waiter_left(tts_settings, monkeypatch):
    """The credits are spent anyway: the next click must get that audio for free."""
    svc, fake = limited_service(monkeypatch, 2)
    (leaving,) = await start(svc, "Hello")

    await cancel(leaving)
    fake.gate.set()
    await let_tasks_run()  # the call goes on without anyone waiting for it

    async with asyncio.timeout(1):
        assert await svc.synthesize("Hello") == b"Hello"
    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_failure_nobody_waits_for_is_not_reported_as_unhandled(
    tts_settings, monkeypatch, caplog
):
    """asyncio logs "Task exception was never retrieved" for a failed task nobody awaited."""
    svc, fake = limited_service(monkeypatch, 2, {"Hello": ApiError(status_code=500, body=None)})
    (leaving,) = await start(svc, "Hello")

    await cancel(leaving)
    fake.gate.set()
    await let_tasks_run()
    gc.collect()  # the message is logged when the failed task is garbage-collected

    assert "never retrieved" not in caplog.text


@pytest.mark.asyncio
async def test_merged_requests_take_one_slot(tts_settings, monkeypatch):
    svc, fake = limited_service(monkeypatch, 2)
    texts = ["same", "same", "same", "other", "third"]
    tasks = await start(svc, *texts)

    fake.gate.set()
    async with asyncio.timeout(2):
        results = await asyncio.gather(*tasks)

    assert len(fake.calls) == 3
    assert fake.max_running == 2
    assert results == [text.encode() for text in texts]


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
