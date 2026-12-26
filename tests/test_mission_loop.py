from __future__ import annotations

from victus.service import VictusService


def test_brain_config_save_and_status(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    cfg = svc.save_brain_config(
        {
            "enabled": True,
            "provider": "openai_compatible",
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "qwen3:8b",
            "timeout_s": 45,
        }
    )
    assert cfg["enabled"] is True
    assert cfg["model"] == "qwen3:8b"
    st = svc.brain_status()
    assert st["enabled"] is True
    assert st["provider"] == "openai_compatible"
    assert st["base_url"] == "http://127.0.0.1:11434/v1"
    assert st["model"] == "qwen3:8b"
    assert st["gateway_ready"] in (False, True)  # depends on local endpoint availability


def test_self_heal_creates_patch_proposal_for_failed_task(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    plan = svc.make_plan("run git show --name-only DEADBEAF")
    r1 = svc.run_next(plan["task_id"])
    assert r1["needs_approval"] is True
    r2 = svc.approve(plan["task_id"], r1["step_id"])
    assert r2["status"] == "failed"

    healed = svc.self_heal(task_id=plan["task_id"])
    assert healed["mode"] == "patch_proposal"
    assert healed["source_task_id"] == plan["task_id"]
    assert healed["proposal"]["parent_task_id"] == plan["task_id"]
    assert healed["proposal"]["steps"]


def test_orchestrate_single_safe_task(tmp_path) -> None:
    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    result = svc.orchestrate("read README.md")
    assert result["ok"] is True
    assert result["subtasks"]
    assert result["results"][0]["status"] == "completed"
    assert result["results"][0]["task_id"]


def test_approve_and_continue_runs_to_completion(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    # command.run requires approval, then should complete
    plan = svc.make_plan("run echo hello")
    r1 = svc.run_next(plan["task_id"])
    assert r1["needs_approval"] is True
    out = svc.approve_and_continue(plan["task_id"], r1["step_id"], limit=5)
    assert out["approved"]["ok"] is True
    assert out["status"] == "completed"
