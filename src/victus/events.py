"""Event store: the single source of truth.

Design constraints that must not be relaxed:

1. **Append-only.** There is no update and no delete of an event. Corrections
   are new events. `tests/test_event_store.py` asserts this.
2. **Total order.** One append path, one sequence number. SQLite with a single
   writer serialises this for us; when write contention appears, this module
   moves behind a process boundary without changing its API.
3. **Hash-chained.** `hash = sha256(prev_hash || canonical(event))`. Tampering
   with any historical row is detectable in O(n) from the tail.
4. **Deterministic replay.** `fold()` rebuilds state from events alone, so a
   crash mid-task resumes from what actually happened rather than from what the
   in-memory planner believed.

Every mutating operation in VICTUS becomes an event here before it has any
effect. That is what makes audit logs, crash recovery, cancellation and the
debug inspector the same mechanism instead of four.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .canonical import canonical_json, sha256_hex

GENESIS_HASH = "0" * 64

# Runtime policy for every connection VICTUS opens. These live in one place so
# a diagnostic tool cannot accidentally inspect a database with different
# settings than the application uses — which is exactly how `victus doctor`
# once reported a fresh install as broken (WAL off, because doctor itself had
# created the file in rollback-journal mode).
RUNTIME_PRAGMAS: tuple[str, ...] = (
    "PRAGMA journal_mode=WAL",
    "PRAGMA busy_timeout=5000",
    "PRAGMA synchronous=NORMAL",
    "PRAGMA foreign_keys=ON",
)


def apply_pragmas(conn: sqlite3.Connection) -> None:
    for pragma in RUNTIME_PRAGMAS:
        conn.execute(pragma)


def open_db(path: str) -> sqlite3.Connection:
    """Open the VICTUS database with production settings.

    The only supported way to open the database. `cli`, `doctor` and the future
    IPC server all go through here; anything that calls `sqlite3.connect`
    directly will report a different `journal_mode` and mislead diagnostics.
    """
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(path)
    apply_pragmas(conn)
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    seq         INTEGER PRIMARY KEY AUTOINCREMENT,
    id          TEXT NOT NULL UNIQUE,
    type        TEXT NOT NULL,
    at          TEXT NOT NULL,             -- ISO-8601 UTC
    actor       TEXT NOT NULL,             -- device/user that caused it
    task_id     TEXT,                      -- nullable: some events are global
    payload     TEXT NOT NULL,             -- canonical JSON
    prev_hash   TEXT NOT NULL,
    hash        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id, seq);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(type, seq);
"""


@dataclass(frozen=True, slots=True)
class Event:
    seq: int
    id: str
    type: str
    at: str
    actor: str
    task_id: str | None
    payload: Mapping[str, Any]

    def to_json(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "id": self.id,
            "type": self.type,
            "at": self.at,
            "actor": self.actor,
            "task_id": self.task_id,
            "payload": dict(self.payload),
        }


def _hash_of(
    *,
    seq: int,
    id: str,
    type: str,
    at: str,
    actor: str,
    task_id: str | None,
    payload: Mapping[str, Any],
    prev_hash: str,
) -> str:
    return sha256_hex(
        prev_hash
        + canonical_json(
            {
                "seq": seq,
                "id": id,
                "type": type,
                "at": at,
                "actor": actor,
                "task_id": task_id,
                "payload": payload,
            }
        )
    )


class EventStore:
    """Append-only hash-chained event log over SQLite."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        # WAL is the correct mode for one-writer/many-reader. It does not give
        # us total order by itself — the single append path below does.
        apply_pragmas(conn)
        conn.executescript(SCHEMA)
        conn.commit()

    # ---------------------------------------------------------------- append
    def append(
        self,
        *,
        id: str,
        type: str,
        at: str,
        actor: str,
        task_id: str | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> Event:
        """Append one event and return it. Raises on duplicate id (idempotency).

        The append is serialized with BEGIN IMMEDIATE so two writers cannot read
        the same tail and fork the hash chain. On any failure the transaction is
        rolled back, leaving the store usable.
        """
        conn = self._conn
        if conn.in_transaction:
            # A previous failed statement can leave pysqlite's implicit
            # transaction open. Roll it back so we can take the write lock.
            conn.rollback()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT seq, hash FROM events ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            seq = (row[0] + 1) if row else 1
            prev_hash = row[1] if row else GENESIS_HASH
            pl = dict(payload or {})
            digest = _hash_of(
                seq=seq,
                id=id,
                type=type,
                at=at,
                actor=actor,
                task_id=task_id,
                payload=pl,
                prev_hash=prev_hash,
            )
            cur = conn.execute(
                "INSERT INTO events (seq,id,type,at,actor,task_id,payload,prev_hash,hash)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (seq, id, type, at, actor, task_id, canonical_json(pl), prev_hash, digest),
            )
            if cur.rowcount != 1:
                raise RuntimeError("event append failed")
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        return Event(seq, id, type, at, actor, task_id, pl)

    # ------------------------------------------------------------------- read
    def read(self, *, task_id: str | None = None, since_seq: int = 0) -> list[Event]:
        sql = "SELECT seq,id,type,at,actor,task_id,payload FROM events WHERE seq > ?"
        args: list[Any] = [since_seq]
        if task_id is not None:
            sql += " AND task_id = ?"
            args.append(task_id)
        sql += " ORDER BY seq ASC"
        import json

        return [
            Event(r[0], r[1], r[2], r[3], r[4], r[5], json.loads(r[6]))
            for r in self._conn.execute(sql, args)
        ]

    def __len__(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])

    # ---------------------------------------------------------- integrity
    def verify_chain(self) -> None:
        """Raise if any historical event has been altered or removed.

        This is the tamper-evidence guarantee. Run it in `victus doctor` and
        nightly; a failure means the local database is not trustworthy.
        """
        prev = GENESIS_HASH
        import json

        for (
            seq,
            eid,
            etype,
            at,
            actor,
            task_id,
            payload,
            stored_prev,
            stored_hash,
        ) in self._conn.execute(
            "SELECT seq,id,type,at,actor,task_id,payload,prev_hash,hash FROM events ORDER BY seq ASC"
        ):
            if stored_prev != prev:
                raise ChainIntegrityError(f"broken link at seq {seq}")
            expect = _hash_of(
                seq=seq,
                id=eid,
                type=etype,
                at=at,
                actor=actor,
                task_id=task_id,
                payload=json.loads(payload),
                prev_hash=prev,
            )
            if stored_hash != expect:
                raise ChainIntegrityError(f"tampered event at seq {seq}")
            prev = stored_hash


class ChainIntegrityError(RuntimeError):
    """The audit chain does not verify — treat as a security event."""
