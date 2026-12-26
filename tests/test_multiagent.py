from __future__ import annotations

from victus import agents
from victus.service import VictusService


def test_decompose_dependency_chain(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    subs = svc.decompose(
        "research best python pagination libraries and build a demo script and run tests"
    )
    assert len(subs) == 3
    assert [s["depends_on"] for s in subs] == [[], [0], [1]]
    assert subs[0]["agent"] == "research"
    assert subs[1]["agent"] == "coding"
    assert subs[2]["instruction"] == "run tests"


def test_decompose_single_has_no_deps(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    subs = svc.decompose("read README.md")
    assert len(subs) == 1
    assert subs[0]["depends_on"] == []


def test_forced_agent_scope(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    # Routing alone would pick research for this; orchestrate forces coding.
    plan = svc.make_plan("search the web for latest python news", agent_name="coding")
    assert plan["agent"]["name"] == "coding"
    assert plan["forced_agent"] == "coding"
    allowed = set(agents.AGENTS["coding"].capabilities)
    assert all(s["capability"] in allowed for s in plan["steps"])


def test_forced_agent_narrows_capabilities(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    plan = svc.make_plan("run pytest", agent_name="voice")
    assert plan["agent"]["name"] == "voice"
    allowed = set(agents.AGENTS["voice"].capabilities)
    assert "command.run" not in allowed
    assert all(s["capability"] in allowed for s in plan["steps"])


def _fake_orchestration(svc, subtasks, run_statuses):
    calls: list[dict] = []

    def fake_decompose(_text):
        return subtasks

    def fake_make_plan(instruction, agent_name=None, extra_context=""):
        calls.append({"instruction": instruction, "agent": agent_name, "extra": extra_context})
        return {
            "task_id": f"task-{len(calls)}",
            "agent": {"name": agent_name or "boss"},
        }

    def fake_run(task_id, limit=5):
        st = run_statuses[task_id]
        return {
            "status": st["status"],
            "results": [{"detail": st["detail"], "needs_approval": False}],
        }

    svc.decompose = fake_decompose  # type: ignore[method-assign]
    svc.make_plan = fake_make_plan  # type: ignore[method-assign]
    svc.run_until_blocked = fake_run  # type: ignore[method-assign]
    return calls


def test_orchestrate_failure_isolation(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    calls = _fake_orchestration(
        svc,
        [
            {"agent": "research", "instruction": "research x", "reason": "r", "depends_on": []},
            {"agent": "coding", "instruction": "build x", "reason": "b", "depends_on": [0]},
            {"agent": "media", "instruction": "render poster", "reason": "m", "depends_on": []},
        ],
        {
            "task-1": {"status": "failed", "detail": "network boom"},
            "task-2": {"status": "completed", "detail": "asset ready"},
        },
    )
    out = svc.orchestrate("goal")
    assert out["ok"] is False
    assert [r["status"] for r in out["results"]] == ["failed", "skipped", "completed"]
    assert out["results"][1]["task_id"] is None
    # dependent coding subtask never planned; independent media subtask ran
    assert [c["agent"] for c in calls] == ["research", "media"]
    assert out["graph"]["edges"] == [{"from": "n1", "to": "n2"}]
    assert out["results"][2]["depends_on"] == []


def test_orchestrate_handoff_context(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    calls = _fake_orchestration(
        svc,
        [
            {"agent": "research", "instruction": "research x", "reason": "r", "depends_on": []},
            {"agent": "coding", "instruction": "build x", "reason": "b", "depends_on": [0]},
        ],
        {
            "task-1": {"status": "completed", "detail": "found lib-pagination at vendor/pag"},
            "task-2": {"status": "completed", "detail": "built demo"},
        },
    )
    out = svc.orchestrate("goal")
    assert out["ok"] is True
    assert calls[1]["agent"] == "coding"
    assert "found lib-pagination at vendor/pag" in calls[1]["extra"]
    assert "n1" in calls[1]["extra"]
    assert out["results"][1]["handoff_from"] == ["n1"]
    assert out["subtasks"][1]["depends_on"] == [1]
