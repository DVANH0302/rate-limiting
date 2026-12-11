"""All SQL queries."""

import sqlite3


def get_user(connection: sqlite3.Connection, user_id: str) -> tuple | None:
    """Return the user's row, or None if the user does not exist."""
    cursor = connection.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    return cursor.fetchone()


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
