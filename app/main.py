"""FastAPI app and routes."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import db, repository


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


@app.get("/health")
def health() -> dict[str, str]:
    """Report that the service is up."""
    return {"status": "ok"}
