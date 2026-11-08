"""Health endpoint and app bootstrap tests (no external dependencies)."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_ok():
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["app"] == "SocialPilot AI"


def test_status_exposes_version_and_env():
    res = client.get("/status")
    assert res.status_code == 200
    body = res.json()
    assert body["api_version"] == "v1"
    assert body["app_version"]
    assert "integrations" in body


def test_ready_reports_component_status():
    """Ready endpoint must always return its shape; deps may be down in CI."""
    res = client.get("/ready")
    assert res.status_code == 200
    body = res.json()
    assert set(body.keys()) >= {"status", "components", "integrations"}


def test_validation_error_shape():
    res = client.post("/health", json={"bogus": 1})  # wrong method -> 405 not validation
    assert res.status_code in (405, 422)
