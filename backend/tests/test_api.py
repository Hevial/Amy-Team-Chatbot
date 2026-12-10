import asyncio
import json
import threading
import time

import httpx
import pytest
from elevenlabs.core.api_error import ApiError
from fastapi.testclient import TestClient

import app.main as main_module
from app.engine import LLMBusyError, LLMRateLimitError
from app.main import FRONTEND_DIST_DIR, app
from app.tts import TTSBusyError, TTSProviderError, TTSQuotaError

client = TestClient(app)


def test_health_check():
    """Test the /health endpoint."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert "version" in data
    assert "documents_indexed" in data


def test_query_without_engine():
    """Test the /query endpoint when the engine is not initialized."""
    # TestClient doesn't automatically trigger lifespan events unless used as context manager.
    # So query_engine is None. We expect a 503.
    response = client.post("/query", json={"question": "Test question", "top_k": 3})
    assert response.status_code == 503
    assert "Query engine is not initialized" in response.json()["detail"]


RULES = {"number": 1, "text": "Bans happen before picks.", "file_name": "rules.md", "score": 0.9}
PATCH = {"number": 2, "text": "Timers were reduced.", "file_name": "patch.md", "score": 0.7}
WEB = {"title": "Patch notes", "url": "https://example.com/patch"}


class FakeAnswer:
    """Stands in for AnswerStream: gives its pieces, then optionally fails."""

    def __init__(self, pieces, error=None):
        self.sources = [RULES, PATCH]
        self.web_sources = [WEB]
        self.pieces = pieces
        self.error = error
        self.closed = False
        # Kept here, so the iterator outlives whoever reads it: only an explicit close(),
        # not Python freeing it, can set `closed`.
        self._iterator = self._read()

    def __iter__(self):
        return self._iterator

    def _read(self):
        try:
            yield from self.pieces
            if self.error:
                raise self.error
        finally:
            self.closed = True

    def cited_sources(self):
        return [RULES]


class FakeQueryEngine:
    """Stands in for HybridRAGEngine: returns a fixed answer or fails.

    `error` fails before any text (like a busy Gemini); `error_halfway` fails after the
    first piece of a streamed answer.
    """

    def __init__(self, error=None, error_halfway=None):
        self.error = error
        self.error_halfway = error_halfway
        self.history = None

    def query(self, question, enable_google_search=False, top_k=None, history=()):
        self.history = history
        if self.error:
            raise self.error
        return "Bans come first [1].", [RULES], [WEB]

    def stream(self, question, enable_google_search=False, top_k=None, history=()):
        self.history = history
        if self.error:
            raise self.error
        return FakeAnswer(["Bans come ", "first [1]."], self.error_halfway)


@pytest.fixture
def fake_engine(monkeypatch):
    """Install a working fake query engine in the app and return it."""
    fake = FakeQueryEngine()
    monkeypatch.setattr(main_module, "query_engine", fake)
    return fake


def test_query_returns_the_answer_and_its_sources(fake_engine):
    response = client.post("/query", json={"question": "What comes first?"})
    assert response.status_code == 200
    data = response.json()
    assert data["answer"] == "Bans come first [1]."
    assert [s["source_type"] for s in data["sources"]] == ["document", "web"]
    assert data["sources"][0]["file_name"] == "rules.md"
    # The id matches the [1] in the answer.
    assert data["sources"][0]["id"] == 1
    assert data["sources"][1]["url"] == "https://example.com/patch"
    assert data["sources"][1]["id"] is None


@pytest.mark.parametrize(
    ("error", "expected_status", "says"),
    [
        # Gemini overloaded: not the user's fault, retrying soon should work.
        pytest.param(LLMBusyError("internal detail"), 503, "busy", id="busy"),
        # Rate limit or quota: retrying right away won't help.
        pytest.param(LLMRateLimitError("internal detail"), 429, "too many", id="rate-limit"),
        pytest.param(RuntimeError("internal detail"), 500, "error", id="unexpected"),
    ],
)
def test_query_errors_explain_the_cause_without_internal_details(
    fake_engine, error, expected_status, says
):
    fake_engine.error = error
    response = client.post("/query", json={"question": "What comes first?"})
    assert response.status_code == expected_status
    detail = response.json()["detail"].lower()
    assert says in detail
    assert "internal detail" not in detail


def test_query_busy_says_when_to_retry(fake_engine):
    fake_engine.error = LLMBusyError("internal detail")
    response = client.post("/query", json={"question": "What comes first?"})
    assert int(response.headers["retry-after"]) > 0


def test_query_provider_error_text_is_not_mistaken_for_a_rate_limit(fake_engine):
    """Only a real rate-limit error gives 429, not any error whose text contains '429'."""
    fake_engine.error = RuntimeError("Document 429 RESOURCE_EXHAUSTED could not be parsed")
    response = client.post("/query", json={"question": "What comes first?"})
    assert response.status_code == 500


@pytest.mark.parametrize("error_class", [LLMBusyError, LLMRateLimitError])
def test_query_provider_errors_are_not_logged_as_crashes(fake_engine, caplog, error_class):
    """Gemini being busy is expected: the engine already logged one line, no traceback here."""
    fake_engine.error = error_class("Gemini is busy.")
    with caplog.at_level("INFO"):
        client.post("/query", json={"question": "What comes first?"})
    assert all(r.exc_info is None for r in caplog.records)
    assert not [r for r in caplog.records if r.levelname in ("ERROR", "CRITICAL")]


class SlowQueryEngine:
    """A query engine that blocks like a real Gemini call, until the test releases it."""

    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()

    def query(self, question, enable_google_search=False, top_k=None, history=()):
        self.started.set()
        # Bounded wait: if the server is blocked, the test fails instead of hanging.
        # Generous, so a slow CI machine cannot finish the query before /health returns.
        self.release.wait(timeout=10)
        return "Bans come first.", [], []


@pytest.mark.asyncio
async def test_a_slow_query_does_not_block_other_requests(monkeypatch):
    """While one question waits for Gemini, the server keeps answering other requests."""
    engine = SlowQueryEngine()
    monkeypatch.setattr(main_module, "query_engine", engine)
    monkeypatch.setattr(main_module, "get_indexed_document_count", lambda: 1)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as async_client:
        query = asyncio.create_task(
            async_client.post("/query", json={"question": "What comes first?"})
        )
        assert await asyncio.to_thread(engine.started.wait, 2)

        health = await async_client.get("/health")
        assert health.status_code == 200
        assert not query.done(), "/health had to wait for the question to finish"

        engine.release.set()
        response = await query

    assert response.status_code == 200
    assert response.json()["answer"] == "Bans come first."


# ---- /query/stream ----


def read_events(response) -> list[tuple[str, dict]]:
    """Parse a Server-Sent Events body into (event name, JSON data) pairs."""
    events = []
    for block in response.text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.split("\n"))
        events.append((fields["event"], json.loads(fields["data"])))
    return events


def test_stream_sends_sources_then_the_text_then_done(fake_engine):
    response = client.post("/query/stream", json={"question": "What comes first?"})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    events = read_events(response)
    assert [name for name, _ in events] == ["sources", "delta", "delta", "done"]

    sources = events[0][1]["sources"]
    assert [(s["id"], s["file_name"]) for s in sources] == [(1, "rules.md"), (2, "patch.md")]
    assert "".join(data["text"] for name, data in events if name == "delta") == (
        "Bans come first [1]."
    )
    done = events[-1][1]
    assert done["cited_ids"] == [1]
    assert [w["url"] for w in done["web_sources"]] == ["https://example.com/patch"]
    assert done["query_time_ms"] >= 0


def test_stream_sends_long_excerpts_shortened(fake_engine, monkeypatch):
    monkeypatch.setitem(RULES, "text", "x" * 2000)
    response = client.post("/query/stream", json={"question": "What comes first?"})
    excerpt = read_events(response)[0][1]["sources"][0]["text"]
    assert excerpt == "x" * 500 + "..."


def test_stream_without_engine_returns_503():
    response = client.post("/query/stream", json={"question": "Test question"})
    assert response.status_code == 503


@pytest.mark.parametrize(
    ("error", "expected_status", "says"),
    [
        pytest.param(LLMBusyError("internal detail"), 503, "busy", id="busy"),
        pytest.param(LLMRateLimitError("internal detail"), 429, "too many", id="rate-limit"),
        pytest.param(RuntimeError("internal detail"), 500, "error", id="unexpected"),
    ],
)
def test_stream_errors_before_any_text_keep_their_http_status(
    fake_engine, error, expected_status, says
):
    """Nothing was sent yet: the frontend gets the same errors as from /query."""
    fake_engine.error = error
    response = client.post("/query/stream", json={"question": "What comes first?"})
    assert response.status_code == expected_status
    detail = response.json()["detail"].lower()
    assert says in detail
    assert "internal detail" not in detail


def test_stream_busy_before_any_text_says_when_to_retry(fake_engine):
    fake_engine.error = LLMBusyError("internal detail")
    response = client.post("/query/stream", json={"question": "What comes first?"})
    assert int(response.headers["retry-after"]) > 0


@pytest.mark.parametrize(
    ("error", "says"),
    [
        pytest.param(LLMBusyError("internal detail"), "busy", id="busy"),
        pytest.param(LLMRateLimitError("internal detail"), "too many", id="rate-limit"),
        pytest.param(RuntimeError("internal detail"), "error", id="unexpected"),
    ],
)
def test_stream_failure_halfway_ends_with_an_error_event(fake_engine, error, says):
    """The status (200) is already sent: the failure is reported inside the stream."""
    fake_engine.error_halfway = error
    response = client.post("/query/stream", json={"question": "What comes first?"})

    assert response.status_code == 200
    events = read_events(response)
    assert [name for name, _ in events] == ["sources", "delta", "delta", "error"]
    detail = events[-1][1]["detail"].lower()
    assert says in detail
    assert "internal detail" not in detail


def test_stream_unexpected_failure_halfway_is_logged(fake_engine, caplog):
    fake_engine.error_halfway = RuntimeError("bug")
    with caplog.at_level("ERROR"):
        client.post("/query/stream", json={"question": "What comes first?"})
    assert any(r.exc_info for r in caplog.records if r.levelname == "ERROR")


@pytest.mark.asyncio
async def test_stream_stops_reading_the_answer_when_the_user_leaves():
    """Leaving closes the events; the answer must then stop reading from Gemini."""
    answer = FakeAnswer(["Bans ", "come ", "first."])
    events = main_module._answer_events(answer, time.perf_counter())

    assert (await anext(events)).startswith("event: sources")
    assert (await anext(events)).startswith("event: delta")
    await events.aclose()

    assert answer.closed


# ---- Conversation history ----

BOTH_ENDPOINTS = pytest.mark.parametrize("path", ["/query", "/query/stream"])


@BOTH_ENDPOINTS
def test_history_reaches_the_engine(fake_engine, path):
    history = [{"question": "Q1", "answer": "A1"}, {"question": "Q2", "answer": "A2"}]
    response = client.post(path, json={"question": "Now?", "history": history})
    assert response.status_code == 200
    assert [exchange.model_dump() for exchange in fake_engine.history] == history


@BOTH_ENDPOINTS
def test_history_is_optional(fake_engine, path):
    assert client.post(path, json={"question": "Now?"}).status_code == 200
    assert fake_engine.history == []


@BOTH_ENDPOINTS
def test_a_long_history_is_not_refused(fake_engine, path):
    """The engine leaves out what is too much: the user must not see an error."""
    history = [{"question": "q" * 30_000, "answer": "a" * 30_000}] * 20
    response = client.post(path, json={"question": "Now?", "history": history})
    assert response.status_code == 200


@BOTH_ENDPOINTS
def test_an_exchange_without_its_answer_is_refused(fake_engine, path):
    response = client.post(path, json={"question": "Now?", "history": [{"question": "Q1"}]})
    assert response.status_code == 422


def test_frontend_dist_dir_points_at_frontend():
    """The React build path must resolve inside the frontend project.

    The build itself does not exist in CI, but its parent folder does: if the
    repository layout changes, this fails instead of the UI silently going missing.
    """
    assert (FRONTEND_DIST_DIR.parent / "package.json").is_file()


# ---- /tts ----


class FakeTTSService:
    """Stands in for TextToSpeechService: records the texts and returns audio or fails."""

    def __init__(self, audio=b"fake-mp3", error=None):
        self.audio = audio
        self.error = error
        self.texts = []

    async def synthesize(self, text):
        self.texts.append(text)
        if self.error:
            raise self.error
        return self.audio


@pytest.fixture
def fake_tts(monkeypatch):
    """Install a working fake TTS service in the app and return it."""
    fake = FakeTTSService()
    monkeypatch.setattr(main_module, "tts_service", fake)
    return fake


def test_health_reports_tts_disabled(monkeypatch):
    monkeypatch.setattr(main_module, "tts_service", None)
    assert client.get("/health").json()["tts_enabled"] is False


def test_health_reports_tts_enabled(fake_tts):
    assert client.get("/health").json()["tts_enabled"] is True


def test_tts_without_service_returns_503(monkeypatch):
    monkeypatch.setattr(main_module, "tts_service", None)
    response = client.post("/tts", json={"text": "Hello"})
    assert response.status_code == 503
    assert response.json()["detail"]


def test_tts_returns_mp3_audio(fake_tts):
    response = client.post("/tts", json={"text": "Hello"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("audio/mpeg")
    assert response.content == b"fake-mp3"


def test_tts_passes_the_raw_text_to_the_service(fake_tts):
    """Cleaning the Markdown is the service's job, not the route's."""
    client.post("/tts", json={"text": "**Hello**"})
    assert fake_tts.texts == ["**Hello**"]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"text": ""}, id="empty-text"),
        pytest.param({}, id="missing-text"),
        pytest.param({"text": None}, id="null-text"),
        pytest.param({"text": 123}, id="number-text"),
        pytest.param({"text": "x" * 20_001}, id="over-request-limit"),
    ],
)
def test_tts_rejects_invalid_requests_before_the_service(fake_tts, body):
    response = client.post("/tts", json=body)
    assert response.status_code == 422
    assert fake_tts.texts == []


def test_tts_accepts_text_at_the_request_limit(fake_tts):
    response = client.post("/tts", json={"text": "x" * 20_000})
    assert response.status_code == 200


def test_tts_reports_text_problems_to_the_user(fake_tts):
    """A 422 tells the user what to fix, so the message must reach them."""
    fake_tts.error = ValueError("Text exceeds maximum length of 3000 characters.")
    response = client.post("/tts", json={"text": "Hello"})
    assert response.status_code == 422
    assert "maximum length" in response.json()["detail"]


@pytest.mark.parametrize(
    ("error", "expected_status", "says", "does_not_say"),
    [
        # Out of credits: retrying soon won't help.
        pytest.param(TTSQuotaError("internal detail"), 429, "quota", "busy", id="quota"),
        # Busy, not out of credits: the user can retry in a moment.
        pytest.param(TTSBusyError("internal detail"), 503, "busy", "quota", id="busy"),
        pytest.param(TTSProviderError("internal detail"), 502, "failed", "quota", id="provider"),
    ],
)
def test_tts_errors_explain_the_cause_without_internal_details(
    fake_tts, error, expected_status, says, does_not_say
):
    """The user learns what happened; provider details go to the logs only."""
    fake_tts.error = error
    response = client.post("/tts", json={"text": "Hello"})
    assert response.status_code == expected_status
    assert response.headers["content-type"].startswith("application/json")
    detail = response.json()["detail"].lower()
    assert says in detail
    assert does_not_say not in detail
    assert "internal detail" not in detail


def test_tts_busy_says_when_to_retry(fake_tts):
    fake_tts.error = TTSBusyError("internal detail")
    response = client.post("/tts", json={"text": "Hello"})
    assert int(response.headers["retry-after"]) > 0


@pytest.mark.parametrize("error_class", [TTSBusyError, TTSQuotaError])
def test_tts_rate_limit_log_has_no_response_headers(fake_tts, caplog, error_class):
    """The provider error behind ours carries every response header: keep it out of the log."""
    error = error_class("ElevenLabs is busy.")
    error.__cause__ = ApiError(
        status_code=429,
        headers={"x-trace-id": "trace-123"},
        body={"detail": {"code": "concurrent_limit_exceeded"}},
    )
    fake_tts.error = error
    with caplog.at_level("WARNING"):
        client.post("/tts", json={"text": "Hello"})
    assert "trace-123" not in caplog.text


def test_tts_unexpected_error_returns_500_without_details(fake_tts):
    fake_tts.error = RuntimeError("internal detail")
    response = TestClient(app, raise_server_exceptions=False).post("/tts", json={"text": "Hello"})
    assert response.status_code == 500
    assert "internal detail" not in response.text


def test_tts_only_accepts_post():
    assert client.get("/tts").status_code == 405
