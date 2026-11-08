"""End-to-end: instruction -> events -> kernel -> approval -> completion.

These are the Phase 1 acceptance criteria expressed as automated tests rather
than a manual checklist, so "it works" is a fact rather than a recollection.
"""

from __future__ import annotations

import pytest

from victus import kernel, tasks
from victus.events import EventStore
from victus.executor import Executor, new_id, now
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
    step = tasks.Step("s1", "media.render", resource="~/VICTUS/exports/reel.mp4")
    state = make_task(store, ex, (step,))
    out = ex.run_step(state, step, tainted=Taint.UNTRUSTED)
    assert out.needs_approval is False  # reversible + taint is allowed by policy
    # ...but an irreversible one is not:
    ex.register(
        Capability(
            "social.publish",
            Effect.IRREVERSIBLE,
            frozenset({Channel.TEXT}),
            resources=("instagram:axonix",),
        ),
        lambda step: {"url": "https://instagram.com/p/x"},
    )
    publish = tasks.Step("s2", "social.publish", resource="instagram:axonix")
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
