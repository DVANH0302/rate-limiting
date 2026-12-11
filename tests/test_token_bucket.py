"""Tests for GET /ping: API key check and token bucket."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Start the app on a new, empty database for one test."""
    monkeypatch.setenv("RATE_LIMIT_DB", str(tmp_path / "test.db"))
    # TestClient only runs the startup (schema and seed) when used as a context manager.
    with TestClient(app) as test_client:
        yield test_client


def test_missing_api_key_returns_401(client):
    """Prove that a request without X-API-Key is rejected."""
    # 1. Call /ping with no header.
    response = client.get("/ping")

    # 2. It is rejected as unauthorised.
    assert response.status_code == 401
    assert response.json() == {"detail": "invalid api key"}


def test_unknown_api_key_returns_401(client):
    """Prove that a key with no user is rejected."""
    # 1. Call /ping with a key that was never seeded.
    response = client.get("/ping", headers={"X-API-Key": "nope"})

    # 2. It is rejected the same way as a missing key.
    assert response.status_code == 401
    assert response.json() == {"detail": "invalid api key"}


def test_known_api_key_returns_200(client):
    """Prove that a seeded key reaches the endpoint."""
    response = client.get("/ping", headers={"X-API-Key": "demo-token-bucket"})

    assert response.status_code == 200
    assert response.json() == {"message": "pong"}
