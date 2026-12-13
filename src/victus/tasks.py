"""Task lifecycle derived by folding the event log.

A task is not an object that lives in memory and dies with the process. A task
is a *projection*: fold its events in order and you get its current state. This
is what makes crash recovery, cancellation, resumption and the debug inspector
the same feature.

`resume_point()` answers the only question that matters after an unclean
shutdown: which step may safely run next? The answer is derived from facts
(which steps emitted a completion marker) rather than from an in-memory plan
that no longer exists.
"""

from __future__ import annotations

import enum
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .events import Event


class TaskStatus(str, enum.Enum):
    CREATED = "created"
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


_TERMINAL = {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}


@dataclass(frozen=True, slots=True)
class Step:
    """One node of the plan DAG. Declares its own safety properties."""

    id: str
    capability: str
    resource: str = "*"
    depends_on: tuple[str, ...] = ()
    idempotent: bool = True
    timeout_s: int = 120
    max_retries: int = 1
    input: Mapping[str, Any] = field(default_factory=dict)


@dataclass
class TaskState:
    task_id: str
    instruction: str = ""
    origin: str = "text"
    status: TaskStatus = TaskStatus.CREATED
    steps: tuple[Step, ...] = ()
    completed: set[str] = field(default_factory=set)
    failed: set[str] = field(default_factory=set)
    started: set[str] = field(default_factory=set)
    awaiting: set[str] = field(default_factory=set)
    error: str | None = None
    events: int = 0

    @property
    def terminal(self) -> bool:
        return self.status in _TERMINAL

    def resume_point(self) -> Step | None:
        """First step whose dependencies are all complete and which is unfinished.

        A completed step is never re-run, even if its prior attempt crashed mid
        way — completion markers are appended only after the side effect is
        confirmed. Non-idempotent steps that lack a completion marker are
        reported as *uncertain* rather than blindly retried by the executor.
        """
        if self.terminal:
            return None
        for step in self.steps:
            if step.id in self.completed or step.id in self.failed:
                continue
            if step.id in self.awaiting:
                return None  # blocked on a human; do not skip past it
            if all(dep in self.completed for dep in step.depends_on):
                return step
        return None

    def uncertain_steps(self) -> list[Step]:
        """Non-idempotent steps that started but never confirmed completion.

        These must never be retried automatically. After a crash the executor
        reports them to the user ("the upload may or may not have happened")
        instead of risking a double publish.
        """
        ambiguous = self.started - self.completed - self.failed
        return [s for s in self.steps if s.id in ambiguous and not s.idempotent]


def fold(task_id: str, events: Iterable[Event]) -> TaskState:
    """Build a TaskState from its events. Deterministic; no clock, no I/O."""
    state = TaskState(task_id=task_id)
    for e in events:
        state.events += 1
        p: Mapping[str, Any] = e.payload
        t = e.type
        if t == "task.created":
            state.instruction = str(p.get("instruction", ""))
            state.origin = str(p.get("origin", "text"))
            state.status = TaskStatus.PLANNING
        elif t == "plan.proposed":
            state.steps = tuple(
                Step(
                    id=str(s["id"]),
                    capability=str(s["capability"]),
                    resource=str(s.get("resource", "*")),
                    depends_on=tuple(s.get("depends_on", [])),
                    idempotent=bool(s.get("idempotent", True)),
                    timeout_s=int(s.get("timeout_s", 120)),
                    max_retries=int(s.get("max_retries", 1)),
                    input=dict(s.get("input", {})),
                )
                for s in p.get("steps", [])
            )
            state.status = TaskStatus.RUNNING
        elif t == "step.started":
            state.started.add(str(p["step_id"]))
            state.status = TaskStatus.RUNNING
        elif t == "step.completed":
            state.completed.add(str(p["step_id"]))
            state.awaiting.discard(str(p["step_id"]))
        elif t == "step.failed":
            state.failed.add(str(p["step_id"]))
            state.error = str(p.get("error", "unknown"))
            state.awaiting.discard(str(p["step_id"]))
            state.status = TaskStatus.FAILED
        elif t == "approval.requested":
            state.awaiting.add(str(p["step_id"]))
            state.status = TaskStatus.AWAITING_APPROVAL
        elif t == "approval.granted":
            state.awaiting.discard(str(p["step_id"]))
            state.status = TaskStatus.RUNNING
        elif t == "approval.rejected":
            state.awaiting.discard(str(p["step_id"]))
            state.error = f"rejected: {p.get('reason', '')}"
            state.status = TaskStatus.CANCELLED
        elif t == "task.completed":
            state.status = TaskStatus.COMPLETED
        elif t == "task.failed":
            state.status = TaskStatus.FAILED
            state.error = str(p.get("error", "unknown"))
        elif t == "task.cancelled":
            state.status = TaskStatus.CANCELLED
    return state


def validate_dag(steps: Sequence[Step], *, max_steps: int | None = None) -> None:
    """Reject plans that cannot terminate. Called on every proposed plan."""
    if max_steps is not None and len(steps) > max_steps:
        raise ValueError(f"plan has {len(steps)} steps (max {max_steps})")
    ids = [s.id for s in steps]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate step id in plan")
    known = set(ids)
    for s in steps:
        for dep in s.depends_on:
            if dep not in known:
                raise ValueError(f"step '{s.id}' depends on unknown '{dep}'")

    # Kahn's algorithm: if we cannot drain the graph, there is a cycle.
    remaining = {s.id: set(s.depends_on) for s in steps}
    while remaining:
        ready = [k for k, v in remaining.items() if not v]
        if not ready:
            raise ValueError(f"plan contains a cycle involving {sorted(remaining)}")
        for k in ready:
            del remaining[k]
        for v in remaining.values():
            v.difference_update(ready)
