from __future__ import annotations

import sqlite3
from collections.abc import Iterator

import pytest

from victus.events import EventStore


@pytest.fixture()
def conn() -> Iterator[sqlite3.Connection]:
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    try:
        yield c
    finally:
        c.close()


@pytest.fixture()
def store(conn: sqlite3.Connection) -> EventStore:
    return EventStore(conn)
