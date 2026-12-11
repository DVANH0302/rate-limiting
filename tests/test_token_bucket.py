"""Tests for GET /ping: API key check and token bucket."""

from conftest import run_sql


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
