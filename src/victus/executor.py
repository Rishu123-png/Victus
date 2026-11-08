"""Executor: runs one step at a time, with the kernel in the path.

The executor is deliberately dull. It has no opinions, no personality and no
ability to decide that a rule can be skipped "this once". Every invocation:

  1. checks the global kill switch,
  2. asks the kernel for a verdict,
  3. on `require_approval`, emits `approval.requested` and stops (the step is
     resumable once the lease verifies),
  4. otherwise calls the handler and emits `step.completed`.

Handlers are registered per capability. They never check permissions
themselves — a handler that re-implements authorisation is how bypasses appear.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from . import approval, kernel, tasks
from .canonical import payload_hash
from .events import EventStore


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


@dataclass
class Outcome:
    ok: bool
    detail: str = ""
    needs_approval: bool = False
    payload: Mapping[str, Any] = field(default_factory=dict)


Handler = Callable[[tasks.Step], Mapping[str, Any]]


class Executor:
    def __init__(
        self,
        store: EventStore,
        *,
        actor: str = "core",
        grants: tuple[kernel.Grant, ...] = (),
        kill_switch: Callable[[], bool] = lambda: False,
    ) -> None:
        self.store = store
        self.actor = actor
        self.grants = grants
        self.kill_switch = kill_switch
        self._handlers: dict[str, Handler] = {}
        self._caps: dict[str, kernel.Capability] = {}

    def register(self, cap: kernel.Capability, handler: Handler) -> None:
        if cap.name in self._handlers:
            raise ValueError(f"capability '{cap.name}' already registered")
        self._caps[cap.name] = cap
        self._handlers[cap.name] = handler

    # ------------------------------------------------------------------ run
    def run_step(
        self,
        state: tasks.TaskState,
        step: tasks.Step,
        *,
        channel: kernel.Channel = kernel.Channel.TEXT,
        tainted: kernel.Taint = kernel.Taint.TRUSTED,
    ) -> Outcome:
        if self.kill_switch():
            return Outcome(False, "killed")

        cap = self._caps.get(step.capability)
        if cap is None:
            self._emit(
                state.task_id,
                "step.failed",
                {"step_id": step.id, "error": "unregistered capability"},
            )
            return Outcome(False, f"capability '{step.capability}' is not registered")

        verdict = kernel.check(
            kernel.CheckRequest(
                capability=cap,
                channel=channel,
                resource=step.resource,
                tainted=tainted,
                grants=self.grants,
            )
        )

        if verdict.decision is kernel.Decision.DENY:
            self._emit(
                state.task_id,
                "step.failed",
                {"step_id": step.id, "error": "denied", "reasons": list(verdict.reasons)},
            )
            return Outcome(False, "; ".join(verdict.reasons))

        if verdict.decision is kernel.Decision.REQUIRE_APPROVAL:
            self._emit(
                state.task_id,
                "approval.requested",
                {
                    "step_id": step.id,
                    "capability": step.capability,
                    "resource": step.resource,
                    "reasons": list(verdict.reasons),
                },
            )
            return Outcome(
                False,
                "awaiting approval",
                needs_approval=True,
                payload={"reasons": verdict.reasons},
            )

        self._emit(
            state.task_id, "step.started", {"step_id": step.id, "capability": step.capability}
        )
        try:
            result = self._handlers[cap.name](step)
        except Exception as exc:  # noqa: BLE001 — a handler crash must not lose the task record
            self._emit(
                state.task_id,
                "step.failed",
                {"step_id": step.id, "error": f"{type(exc).__name__}: {exc}"},
            )
            return Outcome(False, str(exc))

        self._emit(
            state.task_id,
            "step.completed",
            {
                "step_id": step.id,
                "result_digest": payload_hash(dict(result)),  # provenance, not content
                "result_keys": sorted(result.keys()),
            },
        )
        return Outcome(True, "ok", payload=dict(result))

    def _emit(self, task_id: str, type: str, payload: Mapping[str, Any]) -> None:
        self.store.append(
            id=new_id("ev"), type=type, at=now(), actor=self.actor, task_id=task_id, payload=payload
        )


def verify_lease_for_step(
    *, step: tasks.Step, result_payload: Any, lease_id: str, ledger: approval.LeaseLedger
) -> approval.Lease:
    """Convenience wrapper: bind an approval lease to a step's exact payload."""
    return approval.verify(
        lease_id=lease_id,
        payload=result_payload,
        now=now(),
        ledger=ledger,
        capability=step.capability,
    )
