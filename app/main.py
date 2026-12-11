"""FastAPI app and routes."""

import sqlite3
import time
from collections.abc import AsyncIterator, Iterator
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


def get_connection() -> Iterator[sqlite3.Connection]:
    """Give each request its own database connection and close it afterwards."""
    connection = db.connect(db.get_database_path())
    try:
        yield connection
    finally:
        connection.close()


@app.get("/health")
def health() -> dict[str, str]:
    """Report that the service is up."""
    return {"status": "ok"}


@app.get("/ping")
def ping(
    x_api_key: str | None = Header(default=None),
    connection: sqlite3.Connection = Depends(get_connection),
) -> dict[str, str]:
    """Answer "pong" to a known API key; 401 for a missing or unknown one."""
    # A missing header and an unknown key give the same response.
    if x_api_key is None:
        raise HTTPException(status_code=401, detail="invalid api key")
    try:
        service.check_api_key(connection, x_api_key)
    except service.UnknownApiKey:
        raise HTTPException(status_code=401, detail="invalid api key")
    return {"message": "pong"}
