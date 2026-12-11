"""All SQL queries."""

import sqlite3


def begin_immediate(connection: sqlite3.Connection) -> None:
    """Start a transaction that takes the write lock now, before any read."""
    connection.execute("BEGIN IMMEDIATE")


def get_user(connection: sqlite3.Connection, user_id: str) -> sqlite3.Row | None:
    """Return the user's row, or None if the user does not exist."""
    cursor = connection.cursor()
    cursor.row_factory = sqlite3.Row
    cursor.execute(
        "SELECT user_id, algorithm, max_limit, quota, last_used FROM users WHERE user_id = ?",
        (user_id,),
    )
    return cursor.fetchone()


def save_bucket(
    connection: sqlite3.Connection, user_id: str, quota: float, last_used: float
) -> None:
    """Save a token bucket user's tokens and the time they were calculated."""
    connection.execute(
        "UPDATE users SET quota = ?, last_used = ? WHERE user_id = ?",
        (quota, last_used, user_id),
    )


def count_recent_requests(connection: sqlite3.Connection, user_id: str, since: float) -> int:
    """Count the user's logged requests made after `since`."""
    cursor = connection.execute(
        "SELECT COUNT(*) FROM request_logs WHERE user_id = ? AND time > ?",
        (user_id, since),
    )
    return cursor.fetchone()[0]


def add_request_log(connection: sqlite3.Connection, user_id: str, time: float) -> None:
    """Record one allowed request."""
    connection.execute("INSERT INTO request_logs (user_id, time) VALUES (?, ?)", (user_id, time))


def delete_logs_before(connection: sqlite3.Connection, time: float) -> None:
    """Delete log rows older than `time`, for all users."""
    connection.execute("DELETE FROM request_logs WHERE time < ?", (time,))


def seed_users(connection: sqlite3.Connection, now: float) -> None:
    """Insert the two demo users, leaving any existing row unchanged."""
    connection.execute(
        """
        INSERT OR IGNORE INTO users (user_id, algorithm, max_limit, quota, last_used)
        VALUES
            ('demo-token-bucket', 'token_bucket', 10, 10, ?),
            ('demo-sliding-log', 'sliding_window_log', 10, NULL, NULL)
        """,
        (now,),
    )
