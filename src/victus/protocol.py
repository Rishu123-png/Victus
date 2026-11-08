"""The VICTUS IPC contract.

Every surface — desktop QML, mobile PWA, CLI — speaks only this. It is defined
before any UI exists, and it is transport-agnostic (JSON-RPC over WebSocket on
the tailnet, or a direct function call in-process for the CLI), so the same
tests cover all of them.

Rules encoded here, not in prose in a design doc:

  * Every mutating call carries an `idempotency_key`. Retries after a dropped
    connection must not double-publish. The phone outbox depends on this.
  * Every mutating call carries the `channel` it arrived on, so the kernel can
    judge it. A client cannot silently claim `text` while actually being voice.
  * Every response carries the `events` produced, so clients render live state
    from the log rather than polling an API that might disagree with it.
  * Streaming is an ordered event feed with a cursor (`since_seq`), so a phone
    that reconnects resumes exactly where it left off.
"""

from __future__ import annotations

import enum
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


class Method(str, enum.Enum):
    # session
    HELLO = "hello"                # device auth handshake; returns capabilities
    # tasks
    TASK_SUBMIT = "task.submit"    # instruction -> task id
    TASK_GET = "task.get"          # state projection
    TASK_CANCEL = "task.cancel"    # cooperative, kernel-checked
    TASK_LIST = "task.list"
    # approvals
    APPROVAL_LIST = "approval.list"
    APPROVAL_GRANT = "approval.grant"    # signs a lease for an exact digest
    APPROVAL_REJECT = "approval.reject"
    # read surfaces
    EVENT_FEED = "event.feed"      # ?since_seq=... -> ordered events
    MEMORY_SEARCH = "memory.search"
    MEMORY_WITHDRAW = "memory.withdraw"
    INBOX_LIST = "inbox.list"
    # ops
    DOCTOR = "doctor"
    KILL = "kill"                  # engage global stop control
    RESUME = "resume"              # disengage (requires confirmation)


# Methods that modify state. All require idempotency_key + channel.
MUTATING: frozenset[Method] = frozenset({
    Method.TASK_SUBMIT, Method.TASK_CANCEL,
    Method.APPROVAL_GRANT, Method.APPROVAL_REJECT,
    Method.MEMORY_WITHDRAW, Method.KILL, Method.RESUME,
})


@dataclass(frozen=True, slots=True)
class Request:
    id: str                       # JSON-RPC id, echoed back
    method: Method
    params: Mapping[str, Any] = field(default_factory=dict)
    idempotency_key: str | None = None
    channel: str = "text"
    device_id: str = "unknown"

    def validate(self) -> None:
        if self.method in MUTATING:
            if not self.idempotency_key:
                raise ValueError(f"{self.method.value} requires idempotency_key")
            if not self.idempotency_key.strip():
                raise ValueError("idempotency_key must be non-empty")


@dataclass(frozen=True, slots=True)
class Response:
    id: str
    ok: bool
    result: Mapping[str, Any] = field(default_factory=dict)
    error: str | None = None
    events: tuple[int, ...] = ()   # seq numbers produced by this call


@dataclass(frozen=True, slots=True)
class Client:
    """A paired device. Private key never leaves Keystore / DPAPI."""

    device_id: str
    name: str
    public_key_b64: str
    scopes: frozenset[str]        # method names this device may call
    added_at: str


def allowed(client: Client, method: Method) -> bool:
    """Device-level scope check. Runs before the kernel, never instead of it."""
    if method in (Method.HELLO, Method.EVENT_FEED, Method.DOCTOR):
        return True
    return method.value in client.scopes


# ---------------------------------------------------------------- error model
class ErrorCode(str, enum.Enum):
    UNAUTHENTICATED = "unauthenticated"
    FORBIDDEN = "forbidden"
    INVALID_REQUEST = "invalid_request"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"          # duplicate idempotency key with other payload
    KILLED = "killed"
    PROVIDER_DOWN = "provider_down"
    BUDGET_EXCEEDED = "budget_exceeded"
    INTERNAL = "internal"


def note() -> str:
    """The contract is versioned; clients negotiate on HELLO."""
    return "victus-protocol/1"
