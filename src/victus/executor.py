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


def step_approval_payload(
    task_id: str,
    step: tasks.Step,
    *,
    channel: kernel.Channel = kernel.Channel.TEXT,
    tainted: kernel.Taint = kernel.Taint.TRUSTED,
) -> dict[str, Any]:
    """The exact action payload an approval lease must bind to."""
    return {
        "task_id": task_id,
        "step_id": step.id,
        "capability": step.capability,
        "resource": step.resource,
        "input": dict(step.input),
        "channel": channel.value,
        "tainted": tainted.value,
    }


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
    def _precondition_error(self, state: tasks.TaskState, step: tasks.Step) -> str | None:
        if state.terminal:
            return f"task is {state.status.value}"
        plan_ids = {s.id for s in state.steps}
        if plan_ids and step.id not in plan_ids:
            return "step is not in the task plan"
        if step.id in state.completed:
            return "step already completed"
        if step.id in state.failed:
            return "step already failed"
        if not all(dep in state.completed for dep in step.depends_on):
            return "step dependencies are not complete"
        if step.id in state.started and not step.idempotent:
            return "non-idempotent step already started without completion marker"
        return None

    def run_step(
        self,
        state: tasks.TaskState,
        step: tasks.Step,
        *,
        channel: kernel.Channel = kernel.Channel.TEXT,
        tainted: kernel.Taint = kernel.Taint.TRUSTED,
        action_payload: Mapping[str, Any] | None = None,
    ) -> Outcome:
        if self.kill_switch():
            return Outcome(False, "killed")
        if step.id in state.awaiting:
            return Outcome(False, "step is awaiting approval", needs_approval=True)
        err = self._precondition_error(state, step)
        if err:
            return Outcome(False, err)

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

        payload = (
            dict(action_payload)
            if action_payload is not None
            else step_approval_payload(state.task_id, step, channel=channel, tainted=tainted)
        )

        if verdict.decision is kernel.Decision.REQUIRE_APPROVAL:
            proposal_id = new_id("proposal")
            digest = payload_hash(payload)
            self._emit(
                state.task_id,
                "approval.requested",
                {
                    "proposal_id": proposal_id,
                    "step_id": step.id,
                    "capability": step.capability,
                    "resource": step.resource,
                    "reasons": list(verdict.reasons),
                    "payload_digest": digest,
                    "payload": payload,
                    "channel": channel.value,
                    "tainted": tainted.value,
                },
            )
            return Outcome(
                False,
                "awaiting approval",
                needs_approval=True,
                payload={
                    "proposal_id": proposal_id,
                    "payload_digest": digest,
                    "payload": payload,
                    "reasons": verdict.reasons,
                },
            )

        return self._execute(step, state.task_id, payload=payload)

    def execute_approved_step(
        self,
        state: tasks.TaskState,
        step: tasks.Step,
        *,
        lease_id: str,
        ledger: approval.LeaseLedger,
        channel: kernel.Channel = kernel.Channel.TEXT,
        tainted: kernel.Taint = kernel.Taint.TRUSTED,
        action_payload: Mapping[str, Any] | None = None,
    ) -> Outcome:
        """Execute a step only after a valid, payload-bound lease is verified."""
        if self.kill_switch():
            return Outcome(False, "killed")
        err = self._precondition_error(state, step)
        if err:
            return Outcome(False, err)

        cap = self._caps.get(step.capability)
        if cap is None:
            self._emit(
                state.task_id,
                "step.failed",
                {"step_id": step.id, "error": "unregistered capability"},
            )
            return Outcome(False, f"capability '{step.capability}' is not registered")

        payload = (
            dict(action_payload)
            if action_payload is not None
            else step_approval_payload(state.task_id, step, channel=channel, tainted=tainted)
        )
        lease = approval.verify(
            lease_id=lease_id,
            payload=payload,
            now=now(),
            ledger=ledger,
            capability=step.capability,
        )
        self._emit(
            state.task_id,
            "approval.used",
            {
                "step_id": step.id,
                "lease_id": lease.lease_id,
                "proposal_id": lease.proposal_id,
                "payload_digest": lease.payload_digest,
            },
        )
        return self._execute(step, state.task_id, payload=payload)

    def _execute(
        self, step: tasks.Step, task_id: str, *, payload: Mapping[str, Any]
    ) -> Outcome:
        self._emit(
            task_id,
            "step.started",
            {
                "step_id": step.id,
                "capability": step.capability,
                "payload_digest": payload_hash(dict(payload)),
            },
        )
        try:
            result = self._handlers[step.capability](step)
        except Exception as exc:  # noqa: BLE001 — a handler crash must not lose the task record
            self._emit(
                task_id,
                "step.failed",
                {"step_id": step.id, "error": f"{type(exc).__name__}: {exc}"},
            )
            return Outcome(False, str(exc))

        result_dict = dict(result)
        handler_ok = result_dict.get("ok")
        if handler_ok is False:
            self._emit(
                task_id,
                "step.failed",
                {
                    "step_id": step.id,
                    "error": "handler reported failure",
                    "result_digest": payload_hash(result_dict),
                    "result_keys": sorted(result_dict.keys()),
                },
            )
            return Outcome(False, "handler reported failure", payload=result_dict)

        self._emit(
            task_id,
            "step.completed",
            {
                "step_id": step.id,
                "result_digest": payload_hash(result_dict),  # provenance, not content
                "result_keys": sorted(result_dict.keys()),
            },
        )
        return Outcome(True, "ok", payload=result_dict)

    def _emit(self, task_id: str, type: str, payload: Mapping[str, Any]) -> None:
        self.store.append(
            id=new_id("ev"),
            type=type,
            at=now(),
            actor=self.actor,
            task_id=task_id,
            payload=payload,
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
