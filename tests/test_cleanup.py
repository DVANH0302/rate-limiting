"""Tests for the background cleanup of old request logs."""

import sqlite3
import threading

import pytest
from conftest import run_sql
from fastapi.testclient import TestClient

from app import db, repository, service
from app.main import app

NOW = 1000.0


@pytest.fixture
def connection(database_path):
    """Open a database with the schema and seed users, without starting the app."""
    # Starting the app would also start the background job, which could delete rows early.
    test_connection = db.connect(str(database_path), timeout=0.1)
    db.create_schema(test_connection)
    repository.seed_users(test_connection, NOW)
    yield test_connection
    test_connection.close()


def test_cleanup_deletes_only_old_rows(connection, database_path):
    """Prove that only rows older than one window are deleted."""
    # 1. Log requests that are 2s old, exactly 1s old and new.
    for request_time in (NOW - 2, NOW - 1, NOW):
        repository.add_request_log(connection, "demo-sliding-log", request_time)

    # 2. Run the cleanup once.
    service.cleanup_old_logs(connection, NOW)

    # 3. Only the 2s old row is gone.
    assert run_sql(database_path, "SELECT time FROM request_logs ORDER BY time") == [
        (NOW - 1,),
        (NOW,),
    ]


def test_cleanup_while_locked_keeps_rows(connection, database_path):
    """Prove that a locked database makes the run skip without an error."""
    # 1. Log an old request, then lock the database from a second connection.
    repository.add_request_log(connection, "demo-sliding-log", NOW - 2)
    lock_holder = sqlite3.connect(database_path, isolation_level=None)
    lock_holder.execute("BEGIN IMMEDIATE")

    # 2. Run the cleanup; it must not raise.
    service.cleanup_old_logs(connection, NOW)
    lock_holder.close()

    # 3. The row is still there for the next run.
    assert run_sql(database_path, "SELECT time FROM request_logs") == [(NOW - 2,)]


def test_startup_runs_cleanup_job(database_path, monkeypatch):
    """Prove that starting the app also starts the cleanup job."""
    # The replacement only records that the background thread called it.
    job_ran = threading.Event()
    monkeypatch.setattr(service, "cleanup_old_logs", lambda connection, now: job_ran.set())

    with TestClient(app):
        assert job_ran.wait(timeout=5) is True
