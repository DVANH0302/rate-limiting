"""Business rules."""

import sqlite3

from app import repository


class UnknownApiKey(Exception):
    """The API key does not belong to any user."""


def check_api_key(connection: sqlite3.Connection, api_key: str) -> None:
    """Raise UnknownApiKey if no user has this key."""
    if repository.get_user(connection, api_key) is None:
        raise UnknownApiKey
