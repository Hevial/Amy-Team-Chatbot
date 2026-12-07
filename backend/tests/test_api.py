import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.main import FRONTEND_DIST_DIR, app
from app.tts import TTSProviderError, TTSQuotaError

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
    ("error", "expected_status"),
    [
        pytest.param(TTSQuotaError("internal detail"), 429, id="quota"),
        pytest.param(TTSProviderError("internal detail"), 502, id="provider"),
    ],
)
def test_tts_errors_hide_internal_details(fake_tts, error, expected_status):
    """Provider details go to the logs, not to the user."""
    fake_tts.error = error
    response = client.post("/tts", json={"text": "Hello"})
    assert response.status_code == expected_status
    assert response.headers["content-type"].startswith("application/json")
    detail = response.json()["detail"]
    assert detail
    assert "internal detail" not in detail


def test_tts_unexpected_error_returns_500_without_details(fake_tts):
    fake_tts.error = RuntimeError("internal detail")
    response = TestClient(app, raise_server_exceptions=False).post("/tts", json={"text": "Hello"})
    assert response.status_code == 500
    assert "internal detail" not in response.text


def test_tts_only_accepts_post():
    assert client.get("/tts").status_code == 405
