"""Approval is a cryptographic control here, not a UI affordance."""

from __future__ import annotations

import pytest

from victus.approval import (
    ApprovalError,
    ExpiredError,
    Lease,
    PayloadMismatchError,
    ReplayError,
    make_lease,
    verify,
)
from victus.canonical import payload_hash

PAYLOAD = {"caption": "5 AI tools that actually work #axonix", "account": "instagram:axonix"}
LATER = "2026-11-08T12:00:00Z"


class DictLedger:
    def __init__(self, leases: list[Lease] | None = None) -> None:
        self.leases = {lease.lease_id: lease for lease in (leases or [])}
        self.used: set[str] = set()

    def get(self, lease_id: str) -> Lease | None:
        return self.leases.get(lease_id)

    def consume_nonce(self, nonce: str) -> bool:
        if nonce in self.used:
            return False
        self.used.add(nonce)
        return True


def lease(**over: object) -> Lease:
    kw: dict[str, object] = {
        "lease_id": "l1",
        "proposal_id": "p1",
        "payload": PAYLOAD,
        "nonce": "n1",
        "device_id": "phone",
        "expires_at": "2026-11-08T10:00:00Z",
        "approved_by": "user",
    }
    kw.update(over)
    return make_lease(**kw)  # type: ignore[arg-type]  # dict of kwargs by design


def test_bound_payload_is_accepted_and_nonce_burns() -> None:
    ledger = DictLedger([lease()])
    ok = verify(
        lease_id="l1",
        payload=PAYLOAD,
        now="2026-11-08T09:00:00Z",
        ledger=ledger,
        capability="social.publish",
    )
    assert ok.lease_id == "l1"
    with pytest.raises(ReplayError):
        verify(
            lease_id="l1",
            payload=PAYLOAD,
            now="2026-11-08T09:00:00Z",
            ledger=ledger,
            capability="social.publish",
        )


def test_content_swap_is_rejected() -> None:
    ledger = DictLedger([lease()])
    tampered = dict(PAYLOAD, caption="something the user never saw")
    with pytest.raises(PayloadMismatchError):
        verify(
            lease_id="l1",
            payload=tampered,
            now="2026-11-08T09:00:00Z",
            ledger=ledger,
            capability="social.publish",
        )


def test_single_character_change_is_rejected() -> None:
    ledger = DictLedger([lease()])
    with pytest.raises(PayloadMismatchError):
        verify(
            lease_id="l1",
            payload=dict(PAYLOAD, caption=PAYLOAD["caption"] + "!"),
            now="2026-11-08T09:00:00Z",
            ledger=ledger,
            capability="social.publish",
        )


def test_key_order_does_not_break_the_binding() -> None:
    """Canonicalisation must not make an approval fail on dict ordering."""
    reordered = {"account": PAYLOAD["account"], "caption": PAYLOAD["caption"]}
    assert list(reordered.keys()) != list(PAYLOAD.keys())
    ledger = DictLedger([lease()])
    verify(
        lease_id="l1",
        payload=reordered,
        now="2026-11-08T09:00:00Z",
        ledger=ledger,
        capability="social.publish",
    )


def test_expired_lease_is_rejected() -> None:
    ledger = DictLedger([lease()])
    with pytest.raises(ExpiredError):
        verify(
            lease_id="l1", payload=PAYLOAD, now=LATER, ledger=ledger, capability="social.publish"
        )


def test_unknown_lease_is_rejected() -> None:
    with pytest.raises(ApprovalError):
        verify(
            lease_id="nope",
            payload=PAYLOAD,
            now="2026-11-08T09:00:00Z",
            ledger=DictLedger(),
            capability="social.publish",
        )


def test_nested_payload_changes_are_caught() -> None:
    payload = {"post": {"tags": ["ai", "tech"]}, "account": "instagram:axonix"}
    ledger = DictLedger([lease(payload=payload)])
    with pytest.raises(PayloadMismatchError):
        verify(
            lease_id="l1",
            payload={"post": {"tags": ["ai", "crypto"]}, "account": "instagram:axonix"},
            now="2026-11-08T09:00:00Z",
            ledger=ledger,
            capability="social.publish",
        )


def test_make_lease_rejects_invalid_expiry_format() -> None:
    with pytest.raises(ValueError, match="expires_at must be UTC ISO-8601"):
        make_lease(
            lease_id="l1",
            proposal_id="p1",
            payload=PAYLOAD,
            nonce="n1",
            device_id="phone",
            expires_at="2026-11-08T10:00:00+00:00",
            approved_by="user",
        )


def test_verify_rejects_invalid_now_format() -> None:
    ledger = DictLedger([lease()])
    with pytest.raises(ValueError, match="now must be UTC ISO-8601"):
        verify(
            lease_id="l1",
            payload=PAYLOAD,
            now="2026-11-08 09:00:00",
            ledger=ledger,
            capability="social.publish",
        )


def test_verify_rejects_invalid_lease_expiry_format() -> None:
    bad = Lease(
        lease_id="l1",
        proposal_id="p1",
        payload_digest=payload_hash(PAYLOAD),
        nonce="n1",
        device_id="phone",
        expires_at="2026-11-08T10:00:00",  # missing Z
        approved_by="user",
    )
    ledger = DictLedger([bad])
    with pytest.raises(ValueError, match="lease.expires_at must be UTC ISO-8601"):
        verify(
            lease_id="l1",
            payload=PAYLOAD,
            now="2026-11-08T09:00:00Z",
            ledger=ledger,
            capability="social.publish",
        )


def test_sqlite_ledger_persists_and_blocks_replay(tmp_path) -> None:
    import sqlite3

    from victus.approval import SQLiteLeaseLedger

    conn = sqlite3.connect(tmp_path / "l.db")
    ledger = SQLiteLeaseLedger(conn)
    l = lease()
    ledger.put(l)
    got = ledger.get("l1")
    assert got is not None and got.payload_digest == l.payload_digest
    assert ledger.consume_nonce("n1") is True
    assert ledger.consume_nonce("n1") is False

    # new connection sees persisted state
    conn2 = sqlite3.connect(tmp_path / "l.db")
    ledger2 = SQLiteLeaseLedger(conn2)
    assert ledger2.get("l1") is not None
    assert ledger2.consume_nonce("n1") is False
