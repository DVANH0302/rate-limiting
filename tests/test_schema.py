"""Tests for the database schema and seed data."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def database_path(tmp_path, monkeypatch):
    """Point the app at a new, empty database for one test."""
    path = tmp_path / "test.db"
    monkeypatch.setenv("RATE_LIMIT_DB", str(path))
    return path


def start_app():
    """Run the app startup and shutdown once."""
    # TestClient only runs the lifespan when used as a context manager.
    with TestClient(app):
        pass


def run_sql(database_path, sql):
    """Run one statement on the test database, commit it and return the rows."""
    connection = sqlite3.connect(database_path)
    with connection:
        rows = connection.execute(sql).fetchall()
    connection.close()
    return rows


def test_startup_creates_schema_and_seed_users(database_path):
    """Prove that startup creates the tables, the index and the two seed users."""
    # 1. Start the app on an empty database.
    start_app()

    # 2. Both tables and the index exist.
    names = run_sql(
        database_path,
        "SELECT name FROM sqlite_master"
        " WHERE name IN ('users', 'request_logs', 'idx_request_logs_user_time') ORDER BY name",
    )
    assert names == [("idx_request_logs_user_time",), ("request_logs",), ("users",)]

    # 3. Exactly the two seed users exist, with the spec values.
    users = run_sql(
        database_path,
        "SELECT user_id, algorithm, max_limit, quota FROM users ORDER BY user_id",
    )
    assert users == [
        ("demo-sliding-log", "sliding_window_log", 10, None),
        ("demo-token-bucket", "token_bucket", 10, 10.0),
    ]


def test_second_startup_keeps_existing_users(database_path):
    """Prove that a restart neither duplicates nor resets the seed users."""
    # 1. Start once, then change the token bucket user's quota.
    start_app()
    run_sql(database_path, "UPDATE users SET quota = 3 WHERE user_id = 'demo-token-bucket'")

    # 2. Start again on the same database.
    start_app()

    # 3. There are still two users and the changed quota is kept.
    assert run_sql(database_path, "SELECT COUNT(*) FROM users") == [(2,)]
    assert run_sql(
        database_path, "SELECT quota FROM users WHERE user_id = 'demo-token-bucket'"
    ) == [(3.0,)]
