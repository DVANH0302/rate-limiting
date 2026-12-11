"""Tests for GET /ping: API key check and token bucket."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_clock

# A small start time keeps "+0.1s" precise; real timestamps round it to just under one token.
START_TIME = 1000.0


class FakeClock:
    """A clock that only moves when a test changes `now`."""

    def __init__(self):
        """Start at START_TIME."""
        self.now = START_TIME

    def __call__(self):
        """Return the current fake time."""
        return self.now


@pytest.fixture
def clock():
    """Replace the app clock with a fake one for one test."""
    fake_clock = FakeClock()
    app.dependency_overrides[get_clock] = lambda: fake_clock
    yield fake_clock
    app.dependency_overrides.clear()


@pytest.fixture
def database_path(tmp_path, monkeypatch):
    """Point the app at a new, empty database for one test."""
    path = tmp_path / "test.db"
    monkeypatch.setenv("RATE_LIMIT_DB", str(path))
    return path


@pytest.fixture
def client(database_path, clock):
    """Start the app with the temporary database and the fake clock."""
    # TestClient only runs the startup (schema and seed) when used as a context manager.
    with TestClient(app) as test_client:
        # Startup seeds last_used with the real time, so move it to the fake start time.
        run_sql(database_path, f"UPDATE users SET last_used = {START_TIME} WHERE quota IS NOT NULL")
        yield test_client


def run_sql(database_path, sql):
    """Run one statement on the test database, commit it and return the rows."""
    connection = sqlite3.connect(database_path)
    with connection:
        rows = connection.execute(sql).fetchall()
    connection.close()
    return rows


def send_pings(client, count):
    """Send `count` requests with the token bucket key and return the status codes."""
    headers = {"X-API-Key": "demo-token-bucket"}
    return [client.get("/ping", headers=headers).status_code for _ in range(count)]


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


def test_requests_within_limit_return_200(client, database_path):
    """Prove that a full bucket allows exactly max_limit requests."""
    # 1. Send 10 requests while the clock is frozen.
    statuses = send_pings(client, 10)

    # 2. All are allowed and the bucket is now empty.
    assert statuses == [200] * 10
    assert run_sql(
        database_path, "SELECT quota FROM users WHERE user_id = 'demo-token-bucket'"
    ) == [(0.0,)]


def test_request_over_limit_returns_429(client):
    """Prove that the 11th request is rejected with Retry-After."""
    # 1. Empty the bucket.
    send_pings(client, 10)

    # 2. Send one more request.
    response = client.get("/ping", headers={"X-API-Key": "demo-token-bucket"})

    # 3. It is rejected and told to wait one second.
    assert response.status_code == 429
    assert response.json() == {"detail": "rate limit exceeded"}
    assert response.headers["Retry-After"] == "1"


def test_refill_after_wait_allows_one_request(client, clock):
    """Prove that 0.1s refills exactly one token."""
    # 1. Empty the bucket.
    send_pings(client, 10)

    # 2. Move the clock forward by 0.1s.
    clock.now += 0.1

    # 3. One request is allowed and the next is not.
    assert send_pings(client, 2) == [200, 429]


def test_long_wait_refills_only_to_capacity(client, clock):
    """Prove that idle time never fills the bucket above max_limit."""
    # 1. Empty the bucket.
    send_pings(client, 10)

    # 2. Wait 60s, enough for 600 tokens without a cap.
    clock.now += 60

    # 3. Only 10 requests are allowed.
    assert send_pings(client, 11) == [200] * 10 + [429]
