"""Shared fixtures and helpers for the /ping tests."""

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
