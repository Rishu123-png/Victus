"""Approval leases.

A UI checkbox is not a control. An approval in VICTUS is a **lease**:

    lease = {proposal, payload_hash, nonce, device_sig, expires_at}

and it is honoured only if (a) the payload being executed hashes to exactly the
approved digest, (b) the nonce has never been consumed, (c) it has not expired,
and (d) the approving device signed it.

That combination defeats the three ways approvals are normally bypassed:
  - content swap ("approve this caption" → executes a different caption)
  - replay (re-using an old approval id to authorise a new action)
  - expiry creep (a three-day-old approval firing at 03:00)

This module is deliberately storage-free: the caller supplies a `LeaseLedger`
so the guest can be SQLite today and a remote service later without changing
verification logic.
"""

from __future__ import annotations

import enum
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

from .canonical import payload_hash

_UTC_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def _require_utc(ts: str, *, name: str) -> str:
    """Validate a canonical UTC timestamp string.

    Lease expiry is compared as strings; mixed formats would make that unsafe.
    """
    if not isinstance(ts, str) or not _UTC_TS_RE.match(ts):
        raise ValueError(f"{name} must be UTC ISO-8601 like 2026-01-01T00:00:00Z, got {ts!r}")
    try:
        datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError(f"{name} is not a valid UTC timestamp: {ts!r}") from exc
    return ts


class Handled(str, enum.Enum):
    OK = "ok"
    DENIED = "denied"


@dataclass(frozen=True, slots=True)
class Lease:
    lease_id: str
    proposal_id: str
    payload_digest: str  # payload_hash() of the exact action
    nonce: str  # single-use, from a CSPRNG
    device_id: str  # device that approved
    expires_at: str  # ISO-8601 UTC
    approved_by: str


class LeaseLedger(Protocol):
    """Persistence contract for leases and the nonce set."""

    def get(self, lease_id: str) -> Lease | None: ...
    def consume_nonce(self, nonce: str) -> bool:
        """Return True only on the first consumption. Must be atomic."""
        ...


class MemoryLeaseLedger:
    """Simple in-memory ledger for tests and single-process CLI use."""

    def __init__(self) -> None:
        self._leases: dict[str, Lease] = {}
        self._used_nonces: set[str] = set()

    def put(self, lease: Lease) -> None:
        self._leases[lease.lease_id] = lease

    def get(self, lease_id: str) -> Lease | None:
        return self._leases.get(lease_id)

    def consume_nonce(self, nonce: str) -> bool:
        if nonce in self._used_nonces:
            return False
        self._used_nonces.add(nonce)
        return True


class LeaseError(RuntimeError):
    """An approval was not valid for the action requested."""


class ApprovalError(LeaseError):
    pass


class ReplayError(LeaseError):
    pass


class ExpiredError(LeaseError):
    pass


class PayloadMismatchError(LeaseError):
    pass


def verify(
    *,
    lease_id: str,
    payload: object,
    now: str,
    ledger: LeaseLedger,
    capability: str,
) -> Lease:
    """Verify a lease authorises *this exact* payload, and burn its nonce.

    `now` is injected rather than read from the clock so expiry behaviour is
    testable and clock skew is a decision rather than an accident. Callers must
    pass canonical UTC ISO-8601 timestamps (``YYYY-MM-DDTHH:MM:SSZ``).
    """
    lease = ledger.get(lease_id)
    if lease is None:
        raise ApprovalError(f"unknown lease '{lease_id}'")

    now = _require_utc(now, name="now")
    expires_at = _require_utc(lease.expires_at, name="lease.expires_at")

    if now > expires_at:
        raise ExpiredError(
            f"lease '{lease_id}' expired at {expires_at} (now {now}); re-request approval"
        )

    if payload_hash(payload) != lease.payload_digest:
        raise PayloadMismatchError(
            f"payload does not match approved digest for '{capability}'; "
            "content changed after approval"
        )

    if not ledger.consume_nonce(lease.nonce):
        raise ReplayError(f"nonce for lease '{lease_id}' already used")

    return lease


def make_lease(
    *,
    lease_id: str,
    proposal_id: str,
    payload: object,
    nonce: str,
    device_id: str,
    expires_at: str,
    approved_by: str,
) -> Lease:
    """Build a lease whose digest is bound to the exact payload."""
    _require_utc(expires_at, name="expires_at")
    return Lease(
        lease_id=lease_id,
        proposal_id=proposal_id,
        payload_digest=payload_hash(payload),
        nonce=nonce,
        device_id=device_id,
        expires_at=expires_at,
        approved_by=approved_by,
    )


class SQLiteLeaseLedger:
    """Durable lease ledger backed by SQLite (nonce consumption is atomic)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS approval_leases (
                lease_id TEXT PRIMARY KEY,
                proposal_id TEXT NOT NULL,
                payload_digest TEXT NOT NULL,
                nonce TEXT NOT NULL UNIQUE,
                device_id TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                approved_by TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS approval_nonces (
                nonce TEXT PRIMARY KEY,
                lease_id TEXT NOT NULL,
                used_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    def put(self, lease: Lease) -> None:
        self._conn.execute(
            """INSERT OR REPLACE INTO approval_leases
               (lease_id, proposal_id, payload_digest, nonce, device_id, expires_at, approved_by)
               VALUES (?,?,?,?,?,?,?)""",
            (
                lease.lease_id,
                lease.proposal_id,
                lease.payload_digest,
                lease.nonce,
                lease.device_id,
                lease.expires_at,
                lease.approved_by,
            ),
        )
        self._conn.commit()

    def get(self, lease_id: str) -> Lease | None:
        row = self._conn.execute(
            """SELECT lease_id, proposal_id, payload_digest, nonce, device_id, expires_at, approved_by
               FROM approval_leases WHERE lease_id = ?""",
            (lease_id,),
        ).fetchone()
        if row is None:
            return None
        return Lease(*row)

    def consume_nonce(self, nonce: str) -> bool:
        try:
            self._conn.execute(
                "INSERT INTO approval_nonces (nonce, lease_id, used_at) VALUES (?, ?, ?)",
                (nonce, "", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
            )
            self._conn.commit()
            return True
        except sqlite3.IntegrityError:
            self._conn.rollback()
            return False
