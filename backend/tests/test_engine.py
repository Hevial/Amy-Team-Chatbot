"""
Tests for HybridRAGEngine: streaming, citations, Gemini error mapping and timeouts.

The engine is built without __init__ (no ChromaDB, no API key): the retriever and the
Gemini client are replaced by fakes, so each test decides which call fails and how.
"""

import socket
import threading
import time
from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors as genai_errors

import app.engine as engine_module
from app.config import settings
from app.engine import HybridRAGEngine, LLMBusyError, LLMRateLimitError
from app.models import Exchange


def gemini_error(code: int, status: str, message: str = "provider detail"):
    """Build the error the google-genai SDK raises for an HTTP error from Gemini."""
    error_class = genai_errors.ServerError if code >= 500 else genai_errors.ClientError
    return error_class(code, {"error": {"code": code, "message": message, "status": status}})


def chunk(file_name: str, text: str, score: float = 0.5):
    """A retrieved chunk, as the LlamaIndex retriever returns it."""
    return SimpleNamespace(text=text, metadata={"file_name": file_name}, score=score)


def piece(text: str | None, web: list[tuple[str, str]] | None = None):
    """A piece of Gemini's streamed answer, optionally with Google Search results."""
    candidates = []
    if web:
        grounding_chunks = [SimpleNamespace(web=SimpleNamespace(title=t, uri=u)) for t, u in web]
        metadata = SimpleNamespace(grounding_chunks=grounding_chunks)
        candidates = [SimpleNamespace(grounding_metadata=metadata)]
    return SimpleNamespace(text=text, candidates=candidates)


class FakeRetriever:
    """Stands in for the LlamaIndex retriever, which embeds the question with Gemini."""

    def __init__(self, error=None, nodes=None):
        self.error = error
        self.nodes = nodes or []
        self.questions = []

    def retrieve(self, question):
        self.questions.append(question)
        if self.error:
            raise self.error
        return self.nodes


class FakeModels:
    """Stands in for client.models: streams an answer, or fails before or during it."""

    def __init__(self, error=None, pieces=None, error_after_pieces=None):
        self.error = error
        self.pieces = pieces if pieces is not None else [piece("An "), piece("answer.")]
        self.error_after_pieces = error_after_pieces
        self.requests = []
        self.closed = False

    def generate_content_stream(self, **kwargs):
        self.requests.append(kwargs)
        # Like the SDK: a generator, so nothing is sent until the first piece is read.
        try:
            if self.error:
                raise self.error
            yield from self.pieces
            if self.error_after_pieces:
                raise self.error_after_pieces
        finally:
            self.closed = True


def make_engine(
    retrieval_error=None, generation_error=None, nodes=None, **model_options
) -> HybridRAGEngine:
    engine = HybridRAGEngine.__new__(HybridRAGEngine)
    engine.retriever = FakeRetriever(retrieval_error, nodes)
    engine.ai_client = SimpleNamespace(models=FakeModels(generation_error, **model_options))
    return engine


def fail_at(step: str, error) -> HybridRAGEngine:
    """An engine whose embedding ("retrieval") or answer ("generation") call fails."""
    if step == "retrieval":
        return make_engine(retrieval_error=error)
    return make_engine(generation_error=error)


def sent_turns(engine) -> list[tuple[str, str]]:
    """The turns sent to Gemini, as (role, text)."""
    contents = engine.ai_client.models.requests[0]["contents"]
    return [(turn.role, turn.parts[0].text) for turn in contents]


BOTH_STEPS = pytest.mark.parametrize("step", ["retrieval", "generation"])


def test_query_returns_the_answer_when_gemini_works():
    answer, internal, web = make_engine().query("What is the ban phase?")
    assert answer == "An answer."
    assert internal == []
    assert web == []


# ---- Streaming ----


def test_stream_gives_the_answer_piece_by_piece():
    answer = make_engine().stream("What is the ban phase?")
    assert list(answer) == ["An ", "answer."]
    assert answer.text == "An answer."


def test_stream_skips_pieces_without_text():
    """Some pieces carry only metadata (Google Search results): no empty text events."""
    engine = make_engine(pieces=[piece("Hi"), piece(None), piece(""), piece(" there")])
    assert list(engine.stream("Hello?")) == ["Hi", " there"]


def test_stream_has_the_sources_before_any_text():
    engine = make_engine(nodes=[chunk("rules.md", "Bans first.")])
    answer = engine.stream("What comes first?")
    assert [s["file_name"] for s in answer.sources] == ["rules.md"]
    assert answer.text == ""


def test_stream_reads_the_first_piece_before_returning():
    """So a busy Gemini fails in stream() itself, while the endpoint can still send a 503."""
    engine = make_engine(generation_error=gemini_error(503, "UNAVAILABLE"))
    with pytest.raises(LLMBusyError):
        engine.stream("What is the ban phase?")


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        pytest.param(gemini_error(503, "UNAVAILABLE"), LLMBusyError, id="busy"),
        pytest.param(gemini_error(429, "RESOURCE_EXHAUSTED"), LLMRateLimitError, id="rate-limit"),
        pytest.param(httpx.RemoteProtocolError("dropped"), LLMBusyError, id="connection-dropped"),
    ],
)
def test_stream_failure_halfway_is_mapped_like_at_the_start(error, expected):
    engine = make_engine(pieces=[piece("Bans ")], error_after_pieces=error)
    pieces = iter(engine.stream("What comes first?"))
    assert next(pieces) == "Bans "
    with pytest.raises(expected):
        next(pieces)


def test_closing_the_stream_early_stops_reading_from_gemini():
    """When the user leaves, the rest of the answer must not be read for nothing."""
    engine = make_engine()
    answer = engine.stream("What is the ban phase?")  # kept alive, like the endpoint does
    pieces = iter(answer)
    assert next(pieces) == "An "
    pieces.close()
    assert engine.ai_client.models.closed


def test_stream_collects_web_sources_once_each():
    engine = make_engine(
        pieces=[
            piece("Patch 14 [1].", web=[("Patch notes", "https://example.com/patch")]),
            piece(
                None, web=[("Patch notes", "https://example.com/patch"), ("Wiki", "https://w.io")]
            ),
        ]
    )
    answer = engine.stream("What changed?")
    list(answer)
    assert answer.web_sources == [
        {"title": "Patch notes", "url": "https://example.com/patch"},
        {"title": "Wiki", "url": "https://w.io"},
    ]


# ---- Citations ----


def test_chunks_of_the_same_file_share_one_number():
    """One number per file: [1] always means the same file, which is listed once."""
    engine = make_engine(
        nodes=[
            chunk("rules.md", "Bans first.", 0.9),
            chunk("patch.md", "Timers changed.", 0.8),
            chunk("rules.md", "Picks second.", 0.7),
        ]
    )
    answer = engine.stream("What comes first?")

    assert [(s["number"], s["file_name"]) for s in answer.sources] == [
        (1, "rules.md"),
        (2, "patch.md"),
    ]
    # The best chunk is what the user sees; the prompt gets all of them.
    assert answer.sources[0]["text"] == "Bans first."
    assert answer.sources[0]["score"] == 0.9
    [(_, prompt)] = sent_turns(engine)
    assert prompt.count("[1] (File: rules.md)") == 1
    assert "[2] (File: patch.md)" in prompt
    assert prompt.index("Bans first.") < prompt.index("Picks second.") < prompt.index("[2]")


def test_prompt_says_when_no_documents_were_found():
    engine = make_engine()
    engine.stream("What comes first?")
    [(_, prompt)] = sent_turns(engine)
    assert "(None available)" in prompt
    assert "cite" not in prompt


def test_prompt_ends_by_asking_for_citations():
    """Past answers show no citations, and Gemini sometimes copies them: ask again, last."""
    engine = make_engine(nodes=[chunk("rules.md", "Bans first.")])
    engine.stream("What comes first?", history=exchanges(("Q1", "A1")))
    *_, (_, prompt) = sent_turns(engine)
    assert prompt.splitlines()[-1].startswith("Remember to cite")


def test_query_returns_only_the_cited_documents():
    engine = make_engine(
        nodes=[chunk("rules.md", "Bans first."), chunk("patch.md", "Timers changed.")],
        pieces=[piece("Timers changed "), piece("[2].")],
    )
    answer, documents, _ = engine.query("What changed?")
    assert answer == "Timers changed [2]."
    assert [(d["number"], d["file_name"]) for d in documents] == [(2, "patch.md")]


# ---- Conversation history ----


def exchanges(*pairs: tuple[str, str]) -> list[Exchange]:
    return [Exchange(question=question, answer=answer) for question, answer in pairs]


def past_turns(*pairs: tuple[str, str]) -> list[tuple[str, str]]:
    """Ask "Now?" after these exchanges: the turns Gemini gets before the question."""
    engine = make_engine()
    engine.stream("Now?", history=exchanges(*pairs))
    *past, (role, prompt) = sent_turns(engine)
    assert role == "user"
    assert prompt.startswith("User Question: Now?")
    return past


def test_without_history_only_the_question_is_sent():
    assert past_turns() == []


def test_past_exchanges_come_before_the_question_oldest_first():
    assert past_turns(("Q1", "A1"), ("Q2", "A2")) == [
        ("user", "Q1"),
        ("model", "A1"),
        ("user", "Q2"),
        ("model", "A2"),
    ]


def test_documents_are_sent_only_with_the_current_question():
    engine = make_engine(nodes=[chunk("rules.md", "Bans first.")])
    engine.stream("Now?", history=exchanges(("Q1", "A1")))
    assert ["Bans first." in text for _, text in sent_turns(engine)] == [False, False, True]


def test_past_answers_lose_their_citations_but_not_their_code():
    """Numbers restart at each question: an old [1] could now point at another file."""
    past = past_turns(("Q1", "Bans first [1]. Use `players[1]`."))
    assert past[1] == ("model", "Bans first. Use `players[1]`.")


def test_only_the_last_exchanges_are_sent():
    past = past_turns(*[(f"Q{i}", f"A{i}") for i in range(1, 8)])
    assert [text for role, text in past if role == "user"] == ["Q3", "Q4", "Q5", "Q6", "Q7"]


def test_long_past_texts_are_cut():
    past = past_turns(("q" * 9000, "a" * 9000))
    assert [len(text) for _, text in past] == [8000, 8000]


@pytest.mark.parametrize(
    "unusable",
    [
        pytest.param(("", "A"), id="no-question"),
        pytest.param(("Q", ""), id="no-answer"),
        pytest.param(("Q", "  \n"), id="blank-answer"),
        pytest.param(("Q", "[1]"), id="only-a-citation"),
    ],
)
def test_empty_exchanges_are_skipped_and_do_not_use_up_the_limit(unusable):
    """Gemini rejects empty turns."""
    past = past_turns(*[(f"Q{i}", f"A{i}") for i in range(1, 6)], unusable)
    assert [text for role, text in past if role == "user"] == ["Q1", "Q2", "Q3", "Q4", "Q5"]


def test_query_sends_the_history_too():
    engine = make_engine()
    engine.query("Now?", history=exchanges(("Q1", "A1")))
    assert sent_turns(engine)[:2] == [("user", "Q1"), ("model", "A1")]


def test_the_document_search_uses_only_the_current_question():
    engine = make_engine()
    engine.stream("Now?", history=exchanges(("Q1", "A1")))
    assert engine.retriever.questions == ["Now?"]


def test_the_log_counts_past_exchanges_without_their_text(caplog):
    with caplog.at_level("INFO", logger="app.engine"):
        past_turns(("private question", "private answer"))
    assert "past exchanges: 1" in caplog.text
    assert "private" not in caplog.text


@BOTH_STEPS
@pytest.mark.parametrize(
    ("code", "status", "expected"),
    [
        # Gemini overloaded ("The model is overloaded"): the most common one.
        pytest.param(503, "UNAVAILABLE", LLMBusyError, id="overloaded-503"),
        pytest.param(500, "INTERNAL", LLMBusyError, id="internal-500"),
        pytest.param(502, "BAD_GATEWAY", LLMBusyError, id="bad-gateway-502"),
        pytest.param(504, "DEADLINE_EXCEEDED", LLMBusyError, id="timeout-504"),
        # Too many requests per minute, or the daily quota is used up.
        pytest.param(429, "RESOURCE_EXHAUSTED", LLMRateLimitError, id="rate-limit-429"),
    ],
)
def test_gemini_failures_are_mapped_to_llm_errors(step, code, status, expected):
    engine = fail_at(step, gemini_error(code, status))
    with pytest.raises(Exception) as excinfo:
        engine.query("What is the ban phase?")
    # Exact type: pytest.raises also accepts subclasses.
    assert type(excinfo.value) is expected
    # The original error stays attached, for debugging.
    assert isinstance(excinfo.value.__cause__, genai_errors.APIError)


@BOTH_STEPS
@pytest.mark.parametrize(
    "error",
    [
        # What the google-genai SDK raises when Gemini does not answer in time,
        # or cannot be reached at all.
        pytest.param(httpx.ReadTimeout("timed out"), id="read-timeout"),
        pytest.param(httpx.ConnectTimeout("timed out"), id="connect-timeout"),
        pytest.param(httpx.ConnectError("connection refused"), id="connection-refused"),
        pytest.param(httpx.RemoteProtocolError("connection closed"), id="connection-dropped"),
    ],
)
def test_network_failures_are_reported_as_busy(step, error):
    engine = fail_at(step, error)
    with pytest.raises(LLMBusyError) as excinfo:
        engine.query("What is the ban phase?")
    assert excinfo.value.__cause__ is error


@BOTH_STEPS
@pytest.mark.parametrize(
    ("code", "status"),
    [
        # Our mistakes, not Gemini being busy: retrying will not help, so they must
        # not be disguised as "try again in a moment".
        pytest.param(400, "INVALID_ARGUMENT", id="bad-request-400"),
        pytest.param(403, "PERMISSION_DENIED", id="invalid-key-403"),
        pytest.param(404, "NOT_FOUND", id="unknown-model-404"),
    ],
)
def test_other_gemini_errors_are_not_reported_as_busy(step, code, status):
    error = gemini_error(code, status)
    engine = fail_at(step, error)
    with pytest.raises(genai_errors.APIError) as excinfo:
        engine.query("What is the ban phase?")
    assert excinfo.value is error


@BOTH_STEPS
def test_unexpected_errors_pass_through_unchanged(step):
    error = RuntimeError("bug")
    engine = fail_at(step, error)
    with pytest.raises(RuntimeError) as excinfo:
        engine.query("What is the ban phase?")
    assert excinfo.value is error


@pytest.mark.parametrize(
    ("code", "status"),
    [
        pytest.param(503, "UNAVAILABLE", id="busy"),
        pytest.param(429, "RESOURCE_EXHAUSTED", id="rate-limit"),
    ],
)
def test_gemini_failure_is_logged_in_one_short_line(caplog, code, status):
    """Status and code are enough to tell what happened; no traceback, no response body."""
    engine = make_engine(generation_error=gemini_error(code, status, message="secret body"))
    with caplog.at_level("WARNING"), pytest.raises((LLMBusyError, LLMRateLimitError)):
        engine.query("What is the ban phase?")

    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1
    assert str(code) in warnings[0].getMessage()
    assert status in warnings[0].getMessage()
    assert warnings[0].exc_info is None
    assert "secret body" not in caplog.text


def test_network_failure_is_logged_in_one_short_line(caplog):
    engine = make_engine(generation_error=httpx.ReadTimeout("secret detail"))
    with caplog.at_level("WARNING"), pytest.raises(LLMBusyError):
        engine.query("What is the ban phase?")

    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert len(warnings) == 1
    assert "ReadTimeout" in warnings[0].getMessage()
    assert warnings[0].exc_info is None


# ---- Timeout ----

# The timeout under test, and how long the fake Gemini server keeps a connection open
# before dropping it: much longer, so a client without a timeout waits the whole time
# and fails the test instead of hanging it.
TIMEOUT_SECONDS = 1
SERVER_HOLD_SECONDS = 10


@pytest.fixture
def silent_gemini(monkeypatch):
    """Point the Gemini client at a local server that accepts requests and never answers."""
    server = socket.create_server(("127.0.0.1", 0))
    server.settimeout(0.1)  # so the loop below can notice when to stop
    stop = threading.Event()
    deadline = time.monotonic() + SERVER_HOLD_SECONDS

    def accept_and_hold():
        connections = []
        while not stop.is_set() and time.monotonic() < deadline:
            try:
                connections.append(server.accept()[0])
            except TimeoutError:
                continue
        for connection in connections:
            connection.close()
        server.close()

    thread = threading.Thread(target=accept_and_hold)
    thread.start()
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.getsockname()[1]}")
    monkeypatch.setattr(settings, "google_api_key", "fake-key")
    yield
    stop.set()
    thread.join()


def test_answer_call_gives_up_after_the_timeout(silent_gemini, monkeypatch):
    """A Gemini that never answers must not hold the request (and its thread) forever."""
    monkeypatch.setattr(settings, "llm_timeout_seconds", TIMEOUT_SECONDS)
    engine = make_engine()
    engine.ai_client = engine_module.make_gemini_client()

    start = time.monotonic()
    with pytest.raises(LLMBusyError):
        engine.query("What is the ban phase?")
    elapsed = time.monotonic() - start

    assert TIMEOUT_SECONDS <= elapsed < TIMEOUT_SECONDS + 3


def test_question_embedding_gives_up_after_its_own_timeout(silent_gemini, monkeypatch):
    """The embedding call, made before every answer, needs a timeout too: a short one,
    independent of the (longer) timeout for the answer."""
    monkeypatch.setattr(engine_module, "EMBEDDING_TIMEOUT_SECONDS", TIMEOUT_SECONDS)
    monkeypatch.setattr(settings, "llm_timeout_seconds", 60)
    embed_model = engine_module.make_embed_model()

    start = time.monotonic()
    with pytest.raises(httpx.TimeoutException):
        embed_model.get_query_embedding("What is the ban phase?")
    elapsed = time.monotonic() - start

    assert TIMEOUT_SECONDS <= elapsed < TIMEOUT_SECONDS + 3
