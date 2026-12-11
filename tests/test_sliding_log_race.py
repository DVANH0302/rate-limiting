"""Race test for the sliding window log."""

import threading

from conftest import run_sql

from app import repository

THREAD_COUNT = 20


def test_concurrent_requests_log_exactly_max_limit(client, database_path, monkeypatch):
    """Prove the write lock stops requests acting on the same log count (count-then-insert race)."""
    # 1. Hold each request after it counts the log, until all 20 have counted or 0.5s passes.
    # With the lock only one can count at a time, so the barrier times out once and stays broken.
    # Without the lock all 20 count an empty log before anyone adds a row.
    after_count = threading.Barrier(THREAD_COUNT, timeout=0.5)
    real_count = repository.count_recent_requests

    def slow_count(connection, user_id, since):
        count = real_count(connection, user_id, since)
        try:
            after_count.wait()
        except threading.BrokenBarrierError:
            pass
        return count

    monkeypatch.setattr(repository, "count_recent_requests", slow_count)

    # 2. Start 20 requests at the same moment, with the clock frozen so the window never moves.
    start_together = threading.Barrier(THREAD_COUNT)
    statuses = []

    def send_ping():
        start_together.wait()
        response = client.get("/ping", headers={"X-API-Key": "demo-sliding-log"})
        statuses.append(response.status_code)

    threads = [threading.Thread(target=send_ping) for _ in range(THREAD_COUNT)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # 3. Exactly max_limit requests pass and the rest are rejected.
    assert sorted(statuses) == [200] * 10 + [429] * 10

    # 4. Only the allowed requests were logged.
    assert run_sql(
        database_path, "SELECT COUNT(*) FROM request_logs WHERE user_id = 'demo-sliding-log'"
    ) == [(10,)]
