"""Database path, connection and schema."""

import os
import sqlite3

LOCK_TIMEOUT_SECONDS = 5.0

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id    TEXT PRIMARY KEY,
    algorithm  TEXT NOT NULL CHECK (algorithm IN ('token_bucket', 'sliding_window_log')),
    max_limit  INTEGER NOT NULL CHECK (max_limit >= 1),
    quota      REAL,
    last_used  REAL
);

CREATE TABLE IF NOT EXISTS request_logs (
    log_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id  TEXT NOT NULL REFERENCES users (user_id),
    time     REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_request_logs_user_time ON request_logs (user_id, time);
"""


def get_database_path() -> str:
    """Return the database file path; tests point RATE_LIMIT_DB at a temporary file."""
    return os.environ.get("RATE_LIMIT_DB", "rate_limiter.db")


def connect(database_path: str, timeout: float = LOCK_TIMEOUT_SECONDS) -> sqlite3.Connection:
    """Open a connection in autocommit mode, so transactions are only started explicitly."""
    # FastAPI may open and use one request's connection on different threads.
    connection = sqlite3.connect(
        database_path, timeout=timeout, isolation_level=None, check_same_thread=False
    )
    # SQLite ignores REFERENCES unless this is turned on for each connection.
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def create_schema(connection: sqlite3.Connection) -> None:
    """Create the tables and index if they do not exist yet."""
    connection.executescript(SCHEMA)
