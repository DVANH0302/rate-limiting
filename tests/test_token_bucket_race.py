"""Race test for the token bucket."""

import threading

from conftest import run_sql

from app import repository

THREAD_COUNT = 20


def test_concurrent_requests_allow_exactly_max_limit(client, database_path, monkeypatch):
    """Prove the write lock stops two requests from spending the same token (read-then-write race)."""
    # 1. Hold each request after it reads the user, until all 20 have read or 0.5s passes.
    # With the lock only one can read at a time, so the barrier times out once and stays broken.
    # Without the lock all 20 read the full bucket before anyone saves.
    after_read = threading.Barrier(THREAD_COUNT, timeout=0.5)
    real_get_user = repository.get_user

    def slow_get_user(connection, user_id):
        user = real_get_user(connection, user_id)
        try:
            after_read.wait()
        except threading.BrokenBarrierError:
            pass
        return user

    monkeypatch.setattr(repository, "get_user", slow_get_user)

    # 2. Start 20 requests at the same moment, with the clock frozen so nothing refills.
    start_together = threading.Barrier(THREAD_COUNT)
    statuses = []

    def send_ping():
        start_together.wait()
        response = client.get("/ping", headers={"X-API-Key": "demo-token-bucket"})
        statuses.append(response.status_code)

    threads = [threading.Thread(target=send_ping) for _ in range(THREAD_COUNT)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # 3. Exactly max_limit requests pass and the rest are rejected.
    assert sorted(statuses) == [200] * 10 + [429] * 10

    # 4. The saved bucket is empty.
    assert run_sql(
        database_path, "SELECT quota FROM users WHERE user_id = 'demo-token-bucket'"
    ) == [(0.0,)]
