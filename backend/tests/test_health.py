from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.main import app, _request_timestamps


def test_health_endpoint():
    _request_timestamps.clear()
    client = TestClient(app)
    res = client.get(f"{settings.API_PREFIX}/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert "env" in body
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"


def test_rate_limit_returns_429(monkeypatch):
    _request_timestamps.clear()
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 3)
    client = TestClient(app)

    for _ in range(3):
        assert client.get(f"{settings.API_PREFIX}/health").status_code == 200

    limited = client.get(f"{settings.API_PREFIX}/health")
    assert limited.status_code == 429
    _request_timestamps.clear()
