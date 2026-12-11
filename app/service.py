"""Business rules."""

import math
import sqlite3
from collections.abc import Callable

from app import repository
from app.schemas import RateLimitResponse


class UnknownApiKey(Exception):
    """The API key does not belong to any user."""


def allow(
    connection: sqlite3.Connection, api_key: str, clock: Callable[[], float]
) -> RateLimitResponse:
    """Decide whether this key's request may continue, inside one locked transaction."""
    # 1. Take the write lock, so no other request can read the same tokens.
    repository.begin_immediate(connection)

    try:
        # 2. Find the user.
        user = repository.get_user(connection, api_key)
        if user is None:
            raise UnknownApiKey
        if user["algorithm"] != "token_bucket":
            raise NotImplementedError("sliding window log is task 5")

        # 3. Apply the limit; the clock is read after the lock, so times stay in order.
        result = allow_token_bucket(connection, user, clock())
    except Exception:
        connection.rollback()
        raise

    # 4. Save the changes and release the lock.
    connection.commit()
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
