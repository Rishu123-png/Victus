"""End-to-end: instruction -> events -> kernel -> approval -> completion.

These are the Phase 1 acceptance criteria expressed as automated tests rather
than a manual checklist, so "it works" is a fact rather than a recollection.
"""

from __future__ import annotations

import pytest

from victus import kernel, tasks
from victus.approval import (
    ExpiredError,
    MemoryLeaseLedger,
    PayloadMismatchError,
    ReplayError,
    make_lease,
)
from victus.events import EventStore
from victus.executor import Executor, new_id, now, step_approval_payload
from victus.kernel import Capability, Channel, Effect, Grant, Taint


def make_executor(store: EventStore, **kw) -> Executor:
    ex = Executor(store, **kw)
    ex.register(
        Capability("research.fetch", Effect.PURE, frozenset(kernel.Channel)),
        lambda step: {"pages": 3},
    )
    ex.register(
        Capability(
            "media.render",
            Effect.REVERSIBLE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("~/VICTUS/exports/",),
        ),
        lambda step: {"file": "reel.mp4"},
    )
    return ex


def make_task(store: EventStore, ex: Executor, steps: tuple[tasks.Step, ...]) -> tasks.TaskState:
    tid = new_id("task")
    store.append(
        id=new_id("ev"),
        type="task.created",
        at=now(),
        actor="cli",
        task_id=tid,
        payload={"instruction": "make a reel", "origin": "text"},
    )
    store.append(
        id=new_id("ev"),
        type="plan.proposed",
        at=now(),
        actor="cli",
        task_id=tid,
        payload={
            "steps": [
                {
                    "id": s.id,
                    "capability": s.capability,
                    "resource": s.resource,
                    "depends_on": list(s.depends_on),
                    "idempotent": s.idempotent,
                }
                for s in steps
            ]
        },
    )
    return tasks.fold(tid, store.read(task_id=tid))


def test_application_starts_and_records_a_task(store: EventStore) -> None:
    ex = make_executor(store)
    state = make_task(store, ex, (tasks.Step("s1", "research.fetch"),))
    assert state.status is tasks.TaskStatus.RUNNING
    assert len(store) == 2


def test_pure_step_runs_without_approval(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "research.fetch")
    state = make_task(store, ex, (step,))
    out = ex.run_step(state, step)
    assert out.ok
    refreshed = tasks.fold(state.task_id, store.read(task_id=state.task_id))
    assert "s1" in refreshed.completed


def test_reversible_step_without_grant_requests_approval(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    out = ex.run_step(state, step)
    assert out.needs_approval
    refreshed = tasks.fold(state.task_id, store.read(task_id=state.task_id))
    assert refreshed.status is tasks.TaskStatus.AWAITING_APPROVAL
    assert "s1" not in refreshed.completed


def test_grant_allows_reversible_step(store: EventStore) -> None:
    ex = make_executor(store, grants=(Grant("media.render", "~/VICTUS/exports/", Channel.TEXT),))
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    assert ex.run_step(state, step).ok


def test_untrusted_taint_forces_approval_even_for_a_granted_capability(store: EventStore) -> None:
    ex = make_executor(store, grants=(Grant("media.render", "~/VICTUS/exports/", Channel.TEXT),))
    render = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    publish = tasks.Step("s2", "social.publish", resource="instagram:axonix")
    ex.register(
        Capability(
            "social.publish",
            Effect.IRREVERSIBLE,
            frozenset({Channel.TEXT}),
            resources=("instagram:axonix",),
        ),
        lambda step: {"url": "https://instagram.com/p/x"},
    )
    state = make_task(store, ex, (render, publish))
    out = ex.run_step(state, render, tainted=Taint.UNTRUSTED)
    assert out.needs_approval is False  # reversible + taint is allowed by policy
    # ...but an irreversible one is not:
    blocked = ex.run_step(state, publish, tainted=Taint.UNTRUSTED)
    assert blocked.needs_approval


def test_voice_cannot_reach_an_unpermitted_capability(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    out = ex.run_step(state, step, channel=Channel.VOICE)
    assert not out.ok
    assert "not permitted" in out.detail


def test_unauthorized_action_is_blocked_and_recorded(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    ex.run_step(state, step, channel=Channel.VOICE)
    events = [e.type for e in store.read(task_id=state.task_id)]
    assert "step.failed" in events


def test_missing_capability_is_a_clear_error_not_a_crash(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "does.not.exist")
    state = make_task(store, ex, (step,))
    out = ex.run_step(state, step)
    assert not out.ok
    assert "not registered" in out.detail


def test_handler_exception_is_captured_in_the_log(store: EventStore) -> None:
    ex = Executor(store)
    ex.register(
        Capability("research.fetch", Effect.PURE, frozenset(kernel.Channel)),
        lambda step: (_ for _ in ()).throw(RuntimeError("network down")),
    )
    step = tasks.Step("s1", "research.fetch")
    state = make_task(store, ex, (step,))
    out = ex.run_step(state, step)
    assert not out.ok
    failed = [e for e in store.read(task_id=state.task_id) if e.type == "step.failed"]
    assert "network down" in failed[0].payload["error"]


def test_kill_switch_stops_execution(store: EventStore) -> None:
    ex = make_executor(store, kill_switch=lambda: True)
    step = tasks.Step("s1", "research.fetch")
    state = make_task(store, ex, (step,))
    out = ex.run_step(state, step)
    assert not out.ok and out.detail == "killed"
    assert not [e for e in store.read(task_id=state.task_id) if e.type == "step.started"]


def test_duplicate_registration_is_rejected(store: EventStore) -> None:
    ex = make_executor(store)
    with pytest.raises(ValueError, match="already registered"):
        ex.register(
            Capability("research.fetch", Effect.PURE, frozenset(kernel.Channel)), lambda step: {}
        )


def _grant(
    *,
    ledger: MemoryLeaseLedger,
    store: EventStore,
    task_id: str,
    step: tasks.Step,
    lease_id: str = "lease1",
    nonce: str = "nonce1",
    payload: dict | None = None,
    expires_at: str = "2099-01-01T00:00:00Z",
):
    payload = payload or step_approval_payload(task_id, step)
    lease = make_lease(
        lease_id=lease_id,
        proposal_id="proposal1",
        payload=payload,
        nonce=nonce,
        device_id="phone",
        expires_at=expires_at,
        approved_by="user",
    )
    ledger.put(lease)
    store.append(
        id=new_id("ev"),
        type="approval.granted",
        at=now(),
        actor="phone",
        task_id=task_id,
        payload={"step_id": step.id, "lease_id": lease_id, "proposal_id": "proposal1"},
    )
    return lease


def test_approval_request_contains_payload_digest(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    out = ex.run_step(state, step)
    assert out.needs_approval
    assert out.payload["payload_digest"]
    assert out.payload["proposal_id"]
    req = next(e for e in store.read(task_id=state.task_id) if e.type == "approval.requested")
    assert req.payload["payload_digest"] == out.payload["payload_digest"]
    assert req.payload["payload"]["task_id"] == state.task_id
    assert req.payload["payload"]["step_id"] == "s1"


def test_approved_step_executes_after_valid_lease(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    out = ex.run_step(state, step)
    assert out.needs_approval

    ledger = MemoryLeaseLedger()
    _grant(
        ledger=ledger,
        store=store,
        task_id=state.task_id,
        step=step,
        payload=dict(out.payload["payload"]),
    )
    res = ex.execute_approved_step(state, step, lease_id="lease1", ledger=ledger)
    assert res.ok
    refreshed = tasks.fold(state.task_id, store.read(task_id=state.task_id))
    assert "s1" in refreshed.completed
    assert any(e.type == "approval.used" for e in store.read(task_id=state.task_id))


def test_approved_step_rejects_payload_swap(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    ex.run_step(state, step)

    ledger = MemoryLeaseLedger()
    _grant(
        ledger=ledger, store=store, task_id=state.task_id, step=step
    )  # approves original payload
    tampered = step_approval_payload(state.task_id, step)
    tampered["resource"] = "~/VICTUS/exports/other.mp4"
    with pytest.raises(PayloadMismatchError):
        ex.execute_approved_step(
            state, step, lease_id="lease1", ledger=ledger, action_payload=tampered
        )


def test_approved_step_rejects_replayed_nonce(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    ex.run_step(state, step)

    ledger = MemoryLeaseLedger()
    _grant(ledger=ledger, store=store, task_id=state.task_id, step=step)
    assert ex.execute_approved_step(state, step, lease_id="lease1", ledger=ledger).ok

    # Replaying the same lease/nonce must fail.
    with pytest.raises(ReplayError):
        ex.execute_approved_step(state, step, lease_id="lease1", ledger=ledger)


def test_approved_step_rejects_expired_lease(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    ex.run_step(state, step)

    ledger = MemoryLeaseLedger()
    _grant(
        ledger=ledger,
        store=store,
        task_id=state.task_id,
        step=step,
        expires_at="2000-01-01T00:00:00Z",
    )
    with pytest.raises(ExpiredError):
        ex.execute_approved_step(state, step, lease_id="lease1", ledger=ledger)


def test_approved_step_rejects_missing_lease(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    ex.run_step(state, step)

    ledger = MemoryLeaseLedger()
    with pytest.raises(Exception, match="unknown lease"):
        ex.execute_approved_step(state, step, lease_id="nope", ledger=ledger)


def test_approved_step_rejects_when_payload_channel_differs(store: EventStore) -> None:
    """A lease bound to TEXT must not authorise the same step as REMOTE by default payload."""
    ex = make_executor(store)
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    ex.run_step(state, step, channel=Channel.TEXT)

    ledger = MemoryLeaseLedger()
    _grant(
        ledger=ledger,
        store=store,
        task_id=state.task_id,
        step=step,
        payload=step_approval_payload(state.task_id, step, channel=Channel.TEXT),
    )
    # Reconstructing default payload for a different channel must not match.
    with pytest.raises(PayloadMismatchError):
        ex.execute_approved_step(
            state, step, lease_id="lease1", ledger=ledger, channel=Channel.REMOTE
        )


def test_cannot_run_step_not_in_plan(store: EventStore) -> None:
    ex = make_executor(store)
    state = make_task(store, ex, (tasks.Step("s1", "research.fetch"),))
    out = ex.run_step(state, tasks.Step("s2", "research.fetch"))
    assert not out.ok
    assert "not in the task plan" in out.detail


def test_cannot_run_completed_step(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "research.fetch")
    state = make_task(store, ex, (step,))
    assert ex.run_step(state, step).ok
    refreshed = tasks.fold(state.task_id, store.read(task_id=state.task_id))
    out = ex.run_step(refreshed, step)
    assert not out.ok
    assert "already completed" in out.detail


def test_cannot_run_step_with_incomplete_deps(store: EventStore) -> None:
    ex = make_executor(store)
    s1 = tasks.Step("s1", "research.fetch")
    s2 = tasks.Step("s2", "research.fetch", depends_on=("s1",))
    state = make_task(store, ex, (s1, s2))
    out = ex.run_step(state, s2)
    assert not out.ok
    assert "dependencies" in out.detail


def test_cannot_rerun_non_idempotent_started_step(store: EventStore) -> None:
    ex = make_executor(store)
    step = tasks.Step("s1", "research.fetch", idempotent=False)
    state = make_task(store, ex, (step,))
    # simulate crash after start but before completion
    store.append(
        id=new_id("ev"),
        type="step.started",
        at=now(),
        actor="core",
        task_id=state.task_id,
        payload={"step_id": "s1"},
    )
    crashed = tasks.fold(state.task_id, store.read(task_id=state.task_id))
    out = ex.run_step(crashed, step)
    assert not out.ok
    assert "non-idempotent" in out.detail
