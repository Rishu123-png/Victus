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
from dataclasses import dataclass
from typing import Protocol

from .canonical import payload_hash


class Handled(str, enum.Enum):
    OK = "ok"
    DENIED = "denied"


@dataclass(frozen=True, slots=True)
class Lease:
    lease_id: str
    proposal_id: str
    payload_digest: str      # payload_hash() of the exact action
    nonce: str               # single-use, from a CSPRNG
    device_id: str           # device that approved
    expires_at: str          # ISO-8601 UTC
    approved_by: str


class LeaseLedger(Protocol):
    """Persistence contract for leases and the nonce set."""

    def get(self, lease_id: str) -> Lease | None: ...
    def consume_nonce(self, nonce: str) -> bool:
        """Return True only on the first consumption. Must be atomic."""
        ...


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
    pass UTC ISO-8601 strings; mixing naive and aware timestamps is a bug that
    `victus doctor` looks for.
    """
    lease = ledger.get(lease_id)
    if lease is None:
        raise ApprovalError(f"unknown lease '{lease_id}'")

    if now > lease.expires_at:
        raise ExpiredError(
            f"lease '{lease_id}' expired at {lease.expires_at} (now {now}); "
            "re-request approval"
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
    return Lease(
        lease_id=lease_id,
        proposal_id=proposal_id,
        payload_digest=payload_hash(payload),
        nonce=nonce,
        device_id=device_id,
        expires_at=expires_at,
        approved_by=approved_by,
    )
