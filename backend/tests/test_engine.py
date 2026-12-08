"""
Tests for the Gemini error mapping in HybridRAGEngine.

The engine is built without __init__ (no ChromaDB, no API key): the retriever and the
Gemini client are replaced by fakes, so each test decides which call fails and how.
"""

from types import SimpleNamespace

import pytest
from google.genai import errors as genai_errors

from app.engine import HybridRAGEngine, LLMBusyError, LLMRateLimitError


def gemini_error(code: int, status: str, message: str = "provider detail"):
    """Build the error the google-genai SDK raises for an HTTP error from Gemini."""
    error_class = genai_errors.ServerError if code >= 500 else genai_errors.ClientError
    return error_class(code, {"error": {"code": code, "message": message, "status": status}})


class FakeRetriever:
    """Stands in for the LlamaIndex retriever, which embeds the question with Gemini."""

    def __init__(self, error=None):
        self.error = error

    def retrieve(self, question):
        if self.error:
            raise self.error
        return []


class FakeModels:
    """Stands in for client.models: returns an answer or fails."""

    def __init__(self, error=None):
        self.error = error

    def generate_content(self, **kwargs):
        if self.error:
            raise self.error
        return SimpleNamespace(text="An answer.", candidates=[])


def make_engine(retrieval_error=None, generation_error=None) -> HybridRAGEngine:
    engine = HybridRAGEngine.__new__(HybridRAGEngine)
    engine.retriever = FakeRetriever(retrieval_error)
    engine.ai_client = SimpleNamespace(models=FakeModels(generation_error))
    return engine


def fail_at(step: str, error) -> HybridRAGEngine:
    """An engine whose embedding ("retrieval") or answer ("generation") call fails."""
    if step == "retrieval":
        return make_engine(retrieval_error=error)
    return make_engine(generation_error=error)


BOTH_STEPS = pytest.mark.parametrize("step", ["retrieval", "generation"])


def test_query_returns_the_answer_when_gemini_works():
    answer, internal, web = make_engine().query("What is the ban phase?")
    assert answer == "An answer."
    assert internal == []
    assert web == []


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
