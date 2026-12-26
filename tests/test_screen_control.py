"""Bina model: local coding templates + screen read/control (approval-gated)
+ chat/voice commands. Headless machine par graceful unsupported, no crash."""

import os
from pathlib import Path

import pytest

from victus import app_control, planner
from victus.service import VictusService


def test_planner_screen_control_shortcuts() -> None:
    s = planner.rule_plan("chrome kholo")["steps"][0]
    assert s["input"]["action"] == "open_app" and s["input"]["args"]["app"] == "chrome"

    s = planner.rule_plan("open chrome")["steps"][0]
    assert s["input"]["action"] == "open_app"

    s = planner.rule_plan("screen par kya hai")["steps"][0]
    assert s["input"]["action"] == "read_screen"

    s = planner.rule_plan("screenshot lo")["steps"][0]
    assert s["input"]["action"] == "screenshot"

    s = planner.rule_plan("yeh type karo: hello victus")["steps"][0]
    assert s["input"]["action"] == "type_text" and s["input"]["args"]["text"] == "hello victus"


def test_planner_coding_templates_no_model() -> None:
    s = planner.rule_plan("nayi python file banao calc.py")["steps"][0]
    assert s["capability"] == "workspace.write" and s["input"]["path"] == "calc.py"
    assert "def main" in s["input"]["content"]

    s = planner.rule_plan("test file banao test_calc.py")["steps"][0]
    assert s["input"]["path"] == "tests/test_calc.py" and "def test_" in s["input"]["content"]

    s = planner.rule_plan("calculate function banao")["steps"][0]
    assert s["input"]["path"] == "calculate.py" and "def calculate" in s["input"]["content"]

    s = planner.rule_plan("function banao greet")["steps"][0]
    assert s["input"]["path"] == "greet.py" and "def greet" in s["input"]["content"]


def test_app_control_validation_and_graceful() -> None:
    with pytest.raises(ValueError):
        app_control.perform_action("open_app", {"app": "victusnonexistentapp123"})
    with pytest.raises(ValueError):
        app_control.perform_action("type_text", {"text": ""})
    with pytest.raises(ValueError):
        app_control.perform_action("read_screen_typo", {})

    # read_screen: koi bhi platform par crash nahi — ya asal data, ya graceful error
    r = app_control.perform_action("read_screen", {})
    assert r["action"] == "read_screen"
    if not r.get("supported"):
        assert "error" in r

    r2 = app_control.perform_action("open_app", {"app": "chrome"})
    assert r2["action"] == "open_app"  # is machine par ho ya graceful fail — crash nahi


def test_chat_screen_and_coding_triggers(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))

    r = svc.chat("screen par kya hai")
    assert (
        r["mode"] == "screen_control" and "Approve" in r["reply"]
    )  # bina approval screen nahi padhta

    r2 = svc.chat("chrome kholo")
    assert r2["mode"] == "screen_control"

    r3 = svc.chat("python file banao demo.py")
    assert r3["mode"] == "coding_local"

    # approval ke baad asal execution (coding file har platform par banti hai)
    plan = svc.make_plan("nayi python file banao demo2.py")
    out = svc.run_until_blocked(plan["task_id"], limit=3)
    assert out["status"] == "awaiting_approval"
    out2 = svc.approve_and_continue(plan["task_id"], "s1", limit=3)
    assert out2["status"] == "completed"
    assert os.path.exists(str(tmp_path / "demo2.py"))

    # screen plan bhi approval ke baad execute hota hai (headless par graceful fail thik hai)
    plan2 = svc.make_plan("screen par kya hai")
    out3 = svc.run_until_blocked(plan2["task_id"], limit=3)
    if out3["status"] == "awaiting_approval":
        out4 = svc.approve_and_continue(plan2["task_id"], "s1", limit=3)
        assert out4["status"] in {"completed", "failed"}
        import json as _json

        assert "read_screen" in _json.dumps(out4, default=str)


def test_no_model_mode(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    bs = svc.brain_status()
    assert bs["offline_capable"] is True and bs["model_required"] is False

    html = (Path(__file__).parent.parent / "src" / "victus" / "dashboard.html").read_text(
        encoding="utf-8"
    )
    assert "Model install karna" in html and "Brain OFF matlab" not in html

    app_agent = next(a for a in svc.agents_status()["agents"] if a["name"] == "app")
    assert any("Screen padhna" in n for n in app_agent["notes"])
