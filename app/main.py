"""FastAPI app and routes."""

import logging
import sqlite3
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException

from app import db, repository, service

CLEANUP_INTERVAL_SECONDS = 1.0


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

    # 3. Start the cleanup job with the same clock as requests (tests override it).
    clock = app.dependency_overrides.get(get_clock, get_clock)()
    stop = threading.Event()
    cleanup = threading.Thread(
        target=run_cleanup_loop, args=(db.get_database_path(), clock, stop), daemon=True
    )
    cleanup.start()

    # 4. Serve requests, then stop the job at shutdown.
    try:
        yield
    finally:
        stop.set()
        cleanup.join()


def run_cleanup_loop(
    database_path: str, clock: Callable[[], float], stop: threading.Event
) -> None:
    """Delete old request logs every interval until `stop` is set."""
    # wait() returns True as soon as shutdown sets the event.
    while not stop.wait(CLEANUP_INTERVAL_SECONDS):
        try:
            connection = db.connect(database_path)
            try:
                service.cleanup_old_logs(connection, clock())
            finally:
                connection.close()
        except Exception:
            # One failed run must not end the job for good.
            logging.exception("request log cleanup failed")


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
