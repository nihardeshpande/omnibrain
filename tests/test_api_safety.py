import pytest

pytest.importorskip("httpx")
from fastapi.testclient import TestClient

import main


@pytest.fixture()
def client():
    main.limiter._hits.clear()
    return TestClient(main.api)


def test_health_ok(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_empty_question_returns_typed_validation_error(client):
    resp = client.post("/ask", json={"question": "   "})
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert "request_id" in body
    assert "traceback" not in resp.text.lower()


def test_oversized_question_rejected(client):
    resp = client.post("/ask", json={"question": "x" * (main.settings.question_max_length + 1)})
    assert resp.status_code == 422
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_missing_field_returns_typed_validation_error(client):
    resp = client.post("/ask", json={})
    assert resp.status_code == 422
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_rate_limit_returns_429_with_retry_after(client):
    original = main.limiter.limit
    main.limiter.limit = 2
    try:
        # Invalid (but well-typed) questions consume the limit without running the graph.
        first = client.post("/ask", json={"question": ""})
        second = client.post("/ask", json={"question": ""})
        third = client.post("/ask", json={"question": ""})
    finally:
        main.limiter.limit = original

    assert first.status_code == 422
    assert second.status_code == 422
    assert third.status_code == 429
    assert third.json()["code"] == "RATE_LIMITED"
    assert "Retry-After" in third.headers


def test_disallowed_origin_has_no_cors_header(client):
    resp = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in resp.headers


def test_allowed_origin_has_cors_header(client):
    resp = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"
