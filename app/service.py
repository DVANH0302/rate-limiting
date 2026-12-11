"""Business rules."""

import math
import sqlite3
from collections.abc import Callable

from app import repository
from app.schemas import RateLimitResponse

WINDOW_SIZE_SECONDS = 1


class UnknownApiKey(Exception):
    """The API key does not belong to any user."""


class DatabaseBusy(Exception):
    """The database stayed locked longer than the timeout."""


def allow(
    connection: sqlite3.Connection, api_key: str, clock: Callable[[], float]
) -> RateLimitResponse:
    """Decide whether this key's request may continue; raise DatabaseBusy on a lock timeout."""
    try:
        return allow_in_transaction(connection, api_key, clock)
    except sqlite3.OperationalError as error:
        # Only "busy" is expected; other database errors are real bugs and stay 500.
        if is_busy(error):
            raise DatabaseBusy from error
        raise


def allow_in_transaction(
    connection: sqlite3.Connection, api_key: str, clock: Callable[[], float]
) -> RateLimitResponse:
    """Check the user and apply the limit inside one locked transaction."""
    # 1. Take the write lock, so no other request can read the same tokens.
    repository.begin_immediate(connection)

    try:
        # 2. Find the user.
        user = repository.get_user(connection, api_key)
        if user is None:
            raise UnknownApiKey
        # 3. Apply the limit; the clock is read after the lock, so times stay in order.
        if user["algorithm"] == "token_bucket":
            result = allow_token_bucket(connection, user, clock())
        else:
            result = allow_sliding_log(connection, user, clock())

        # 4. Save the changes and release the lock.
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return result


def allow_token_bucket(
    connection: sqlite3.Connection, user: sqlite3.Row, now: float
) -> RateLimitResponse:
    """Refill the user's bucket, take one token if there is one, and save the bucket."""
    # 1. Add the tokens earned since last time, up to the capacity.
    max_limit = user["max_limit"]
    earned = (now - user["last_used"]) * max_limit
    quota = min(max_limit, user["quota"] + earned)

    # 2. Reject if there is not a whole token, and say how long until there is one.
    if quota < 1:
        repository.save_bucket(connection, user["user_id"], quota, now)
        retry_after = max(1, math.ceil((1 - quota) / max_limit))
        return RateLimitResponse(allowed=False, retry_after=retry_after)

    # 3. Take one token.
    repository.save_bucket(connection, user["user_id"], quota - 1, now)
    return RateLimitResponse(allowed=True)


def allow_sliding_log(
    connection: sqlite3.Connection, user: sqlite3.Row, now: float
) -> RateLimitResponse:
    """Allow the request if the last window holds fewer than max_limit requests."""
    # 1. Count the allowed requests newer than one window ago.
    count = repository.count_recent_requests(
        connection, user["user_id"], now - WINDOW_SIZE_SECONDS
    )

    # 2. Reject without logging; with a 1s window the wait always rounds up to 1s.
    if count >= user["max_limit"]:
        return RateLimitResponse(allowed=False, retry_after=1)

    # 3. Log this request.
    repository.add_request_log(connection, user["user_id"], now)
    return RateLimitResponse(allowed=True)


def cleanup_old_logs(connection: sqlite3.Connection, now: float) -> None:
    """Delete log rows older than one window; skip this run if the database is locked."""
    try:
        repository.delete_logs_before(connection, now - WINDOW_SIZE_SECONDS)
    except sqlite3.OperationalError as error:
        if not is_busy(error):
            raise


def is_busy(error: sqlite3.OperationalError) -> bool:
    """Tell whether SQLite gave up waiting for a lock."""
    return error.sqlite_errorname.startswith("SQLITE_BUSY")
