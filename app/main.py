"""FastAPI app and routes."""

import sqlite3
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException

from app import db, repository, service


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Prepare the database before the app serves requests."""
    # 1. Open the database.
    connection = db.connect(db.get_database_path())

    # 2. Create the schema and the demo users, then close the connection.
    try:
        db.create_schema(connection)
        repository.seed_users(connection, time.time())
    finally:
        connection.close()

    # 3. Serve requests.
    yield


app = FastAPI(lifespan=lifespan)


def get_lock_timeout() -> float:
    """Return the seconds to wait for the database lock; tests shorten it."""
    return db.LOCK_TIMEOUT_SECONDS


def get_connection(
    lock_timeout: float = Depends(get_lock_timeout),
) -> Iterator[sqlite3.Connection]:
    """Give each request its own database connection and close it afterwards."""
    connection = db.connect(db.get_database_path(), lock_timeout)
    try:
        yield connection
    finally:
        connection.close()


def get_clock() -> Callable[[], float]:
    """Return the clock; tests replace it with a fake one."""
    return time.time


@app.get("/health")
def health() -> dict[str, str]:
    """Report that the service is up."""
    return {"status": "ok"}


@app.get("/ping")
def ping(
    x_api_key: str | None = Header(default=None),
    connection: sqlite3.Connection = Depends(get_connection),
    clock: Callable[[], float] = Depends(get_clock),
) -> dict[str, str]:
    """Answer "pong" within the limit; 401 bad API key, 429 over the limit, 503 database busy."""
    # A missing header and an unknown key give the same response.
    if x_api_key is None:
        raise HTTPException(status_code=401, detail="invalid api key")
    try:
        result = service.allow(connection, x_api_key, clock)
    except service.UnknownApiKey:
        raise HTTPException(status_code=401, detail="invalid api key")
    except service.DatabaseBusy:
        raise HTTPException(status_code=503, detail="service unavailable")
    if not result.allowed:
        raise HTTPException(
            status_code=429,
            detail="rate limit exceeded",
            headers={"Retry-After": str(result.retry_after)},
        )
    return {"message": "pong"}
