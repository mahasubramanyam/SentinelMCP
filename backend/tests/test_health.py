from fastapi.testclient import TestClient

from app.main import app


def test_health_ok():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "presidio" in body["guardrails"]


def test_root():
    client = TestClient(app)
    assert client.get("/").status_code == 200
