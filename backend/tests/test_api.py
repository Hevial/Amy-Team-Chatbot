from fastapi.testclient import TestClient

from app.main import FRONTEND_DIST_DIR, app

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
