"""Task lifecycle, crash recovery and plan validity."""

from __future__ import annotations

import pytest

from victus.events import Event
from victus.tasks import Step, TaskStatus, fold, validate_dag


def ev(seq: int, type: str, payload: dict) -> Event:
    return Event(seq, f"e{seq}", type, "2026-11-08T00:00:00Z", "core", "t1", payload)


PLAN = [
    {"id": "s1", "capability": "research.fetch"},
    {"id": "s2", "capability": "research.summarise", "depends_on": ["s1"]},
    {"id": "s3", "capability": "media.render", "depends_on": ["s2"], "idempotent": False},
]


def test_fold_reaches_completed_state() -> None:
    state = fold(
        "t1",
        [
            ev(1, "task.created", {"instruction": "make a reel"}),
            ev(2, "plan.proposed", {"steps": PLAN}),
            ev(3, "step.started", {"step_id": "s1"}),
            ev(4, "step.completed", {"step_id": "s1"}),
            ev(5, "step.started", {"step_id": "s2"}),
            ev(6, "step.completed", {"step_id": "s2"}),
            ev(7, "step.started", {"step_id": "s3"}),
            ev(8, "step.completed", {"step_id": "s3"}),
            ev(9, "task.completed", {}),
        ],
    )
    assert state.status is TaskStatus.COMPLETED
    assert state.completed == {"s1", "s2", "s3"}
    assert state.resume_point() is None


def test_crash_mid_task_resumes_at_next_unfinished_step() -> None:
    """The laptop lost power after step 2 confirmed. Step 3 must run next."""
    state = fold(
        "t1",
        [
            ev(1, "task.created", {"instruction": "x"}),
            ev(2, "plan.proposed", {"steps": PLAN}),
            ev(3, "step.started", {"step_id": "s1"}),
            ev(4, "step.completed", {"step_id": "s1"}),
            ev(5, "step.started", {"step_id": "s2"}),
            ev(6, "step.completed", {"step_id": "s2"}),
        ],
    )
    assert state.resume_point() is not None
    assert state.resume_point().id == "s3"
    assert state.uncertain_steps() == []


def test_non_idempotent_step_without_marker_is_reported_uncertain() -> None:
    """An upload that started but never confirmed must never be retried blindly."""
    state = fold(
        "t1",
        [
            ev(1, "task.created", {}),
            ev(2, "plan.proposed", {"steps": PLAN}),
            ev(3, "step.completed", {"step_id": "s1"}),
            ev(4, "step.completed", {"step_id": "s2"}),
            ev(5, "step.started", {"step_id": "s3"}),
        ],
    )
    assert [s.id for s in state.uncertain_steps()] == ["s3"]


def test_awaiting_approval_blocks_progress() -> None:
    state = fold(
        "t1",
        [
            ev(1, "task.created", {}),
            ev(2, "plan.proposed", {"steps": PLAN}),
            ev(3, "step.completed", {"step_id": "s1"}),
            ev(4, "step.completed", {"step_id": "s2"}),
            ev(5, "approval.requested", {"step_id": "s3", "capability": "media.render"}),
        ],
    )
    assert state.status is TaskStatus.AWAITING_APPROVAL
    assert state.resume_point() is None, "executor must not skip past a pending approval"

    granted = fold(
        "t1",
        [
            ev(1, "task.created", {}),
            ev(2, "plan.proposed", {"steps": PLAN}),
            ev(3, "step.completed", {"step_id": "s1"}),
            ev(4, "step.completed", {"step_id": "s2"}),
            ev(5, "approval.requested", {"step_id": "s3"}),
            ev(6, "approval.granted", {"step_id": "s3"}),
        ],
    )
    assert granted.status is TaskStatus.RUNNING
    assert granted.resume_point() is not None


def test_rejection_cancels_the_task() -> None:
    state = fold(
        "t1",
        [
            ev(1, "task.created", {}),
            ev(2, "plan.proposed", {"steps": PLAN}),
            ev(3, "approval.requested", {"step_id": "s1"}),
            ev(4, "approval.rejected", {"step_id": "s1", "reason": "not now"}),
        ],
    )
    assert state.status is TaskStatus.CANCELLED
    assert state.terminal


def test_validate_dag_accepts_a_linear_plan() -> None:
    validate_dag([Step("a", "x"), Step("b", "y", depends_on=("a",))])


def test_validate_dag_rejects_cycles() -> None:
    with pytest.raises(ValueError, match="cycle"):
        validate_dag([Step("a", "x", depends_on=("b",)), Step("b", "y", depends_on=("a",))])


def test_validate_dag_rejects_unknown_dependency() -> None:
    with pytest.raises(ValueError, match="unknown"):
        validate_dag([Step("a", "x", depends_on=("ghost",))])


def test_validate_dag_rejects_duplicate_ids() -> None:
    with pytest.raises(ValueError, match="duplicate"):
        validate_dag([Step("a", "x"), Step("a", "y")])


def test_step_failed_makes_task_terminal() -> None:
    state = fold(
        "t1",
        [
            ev(1, "task.created", {"instruction": "x"}),
            ev(2, "plan.proposed", {"steps": PLAN}),
            ev(3, "step.started", {"step_id": "s1"}),
            ev(4, "step.failed", {"step_id": "s1", "error": "boom"}),
        ],
    )
    assert state.status is TaskStatus.FAILED
    assert state.terminal
    assert state.resume_point() is None


def test_validate_dag_rejects_too_many_steps() -> None:
    steps = [Step(f"s{i}", "x") for i in range(6)]
    with pytest.raises(ValueError, match="max 5"):
        validate_dag(steps, max_steps=5)


def test_fold_preserves_step_input() -> None:
    state = fold(
        "t1",
        [
            ev(1, "task.created", {"instruction": "x"}),
            ev(
                2,
                "plan.proposed",
                {"steps": [{"id": "s1", "capability": "x", "input": {"path": "a.txt"}}]},
            ),
        ],
    )
    assert dict(state.steps[0].input) == {"path": "a.txt"}
