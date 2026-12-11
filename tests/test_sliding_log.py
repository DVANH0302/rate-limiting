"""Tests for GET /ping with a sliding window log user."""

from conftest import run_sql

LOG_COUNT_SQL = "SELECT COUNT(*) FROM request_logs WHERE user_id = 'demo-sliding-log'"


def send_pings(client, count, api_key="demo-sliding-log"):
    """Send `count` requests with one key and return the status codes."""
    headers = {"X-API-Key": api_key}
    return [client.get("/ping", headers=headers).status_code for _ in range(count)]


def test_requests_within_limit_return_200(client, database_path):
    """Prove that max_limit requests are allowed and each one is logged."""
    # 1. Send 10 requests while the clock is frozen.
    statuses = send_pings(client, 10)

    # 2. All are allowed and there is one log row for each.
    assert statuses == [200] * 10
    assert run_sql(database_path, LOG_COUNT_SQL) == [(10,)]


def test_request_over_limit_returns_429(client, database_path):
    """Prove that the 11th request is rejected and not logged."""
    # 1. Fill the window.
    send_pings(client, 10)

    # 2. Send one more request.
    response = client.get("/ping", headers={"X-API-Key": "demo-sliding-log"})

    # 3. It is rejected, told to wait one second, and adds no log row.
    assert response.status_code == 429
    assert response.json() == {"detail": "rate limit exceeded"}
    assert response.headers["Retry-After"] == "1"
    assert run_sql(database_path, LOG_COUNT_SQL) == [(10,)]


def test_window_passes_allows_again(client, clock):
    """Prove that requests exactly one window old no longer count."""
    # 1. Fill the window.
    send_pings(client, 10)

    # 2. Move the clock forward by one window.
    clock.now += 1.0

    # 3. The next request is allowed.
    assert send_pings(client, 1) == [200]


def test_other_keys_are_not_affected(client, database_path):
    """Prove that one key reaching its limit does not block other keys."""
    # 1. Add a second sliding log user, so a count that ignores user_id would be caught.
    run_sql(
        database_path,
        "INSERT INTO users (user_id, algorithm, max_limit)"
        " VALUES ('other-sliding-log', 'sliding_window_log', 10)",
    )

    # 2. Use up the first key.
    assert send_pings(client, 11) == [200] * 10 + [429]

    # 3. The other sliding log user and the token bucket user are still allowed.
    assert send_pings(client, 1, "other-sliding-log") == [200]
    assert send_pings(client, 1, "demo-token-bucket") == [200]
