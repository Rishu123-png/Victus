from __future__ import annotations

from victus.service import VictusService


def test_make_rerun_plan_uses_failed_command(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    plan = svc.make_plan("run git show --name-only DEADBEAF")
    r1 = svc.run_next(plan["task_id"])
    assert r1["needs_approval"] is True
    r2 = svc.approve(plan["task_id"], r1["step_id"])
    assert r2["status"] == "failed"
    rerun = svc.make_rerun_plan(plan["task_id"])
    assert rerun["source"] == "rerun"
    assert rerun["steps"][0]["capability"] == "command.run"
    assert rerun["steps"][0]["input"]["command"] == "git show --name-only DEADBEAF"
