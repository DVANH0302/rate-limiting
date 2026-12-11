"""Tests for a database that stays locked."""

import sqlite3

import pytest
from conftest import run_sql

from app.main import app, get_lock_timeout

HEADERS = {"X-API-Key": "demo-token-bucket"}


@pytest.fixture
def lock_holder(client, database_path):
    """Hold the write lock from a second connection and shorten the app's wait."""
    # The clock fixture clears this override after the test.
    app.dependency_overrides[get_lock_timeout] = lambda: 0.1
    connection = sqlite3.connect(database_path, isolation_level=None)
    connection.execute("BEGIN IMMEDIATE")
    yield connection
    connection.close()


def test_locked_database_returns_503(client, lock_holder):
    """Prove that a lock timeout is reported as unavailable, not allowed or a crash."""
    # 1. Call /ping while another connection holds the lock.
    response = client.get("/ping", headers=HEADERS)

    # 2. The request is refused with 503.
    assert response.status_code == 503
    assert response.json() == {"detail": "service unavailable"}


def test_request_after_lock_release_succeeds(client, database_path, lock_holder):
    """Prove that a 503 uses no token and the next request works."""
    # 1. Get a 503, then release the lock.
    assert client.get("/ping", headers=HEADERS).status_code == 503
    lock_holder.rollback()

    # 2. The next request is allowed.
    assert client.get("/ping", headers=HEADERS).status_code == 200

    # 3. Only that request used a token.
    assert run_sql(
        database_path, "SELECT quota FROM users WHERE user_id = 'demo-token-bucket'"
    ) == [(9.0,)]
