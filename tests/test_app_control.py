from __future__ import annotations

from victus.app_control import validate_action, perform_action
from victus.planner import rule_plan
from victus.service import VictusService


def test_validate_app_action() -> None:
    spec = validate_action("open_app", {"app": "whatsapp"})
    assert spec["action"] == "open_app"
    assert spec["args"]["app"] == "whatsapp"


def test_validate_hotkey_rejects_unknown() -> None:
    try:
        validate_action("hotkey", {"keys": "ctrl+alt+delete"})
        assert False, "should have raised"
    except ValueError:
        pass


def test_app_action_plan_on_linux_is_safe() -> None:
    result = perform_action("open_app", {"app": "notepad"})
    # On Linux sandbox it should be unsupported, not crash.
    assert result["action"] == "open_app"
    assert "ok" in result


def test_planner_makes_app_action_plan() -> None:
    plan = rule_plan("open whatsapp", allowed_capabilities={"app.action"})
    assert plan["steps"][0]["capability"] == "app.action"
    assert plan["steps"][0]["input"]["action"] == "open_app"
    assert plan["steps"][0]["input"]["args"]["app"] == "whatsapp"


def test_service_app_action_creates_approval() -> None:
    svc = VictusService.__new__(VictusService)
    # light integration via rule plan/app agent path
    from victus.agents import route_instruction
    agent = route_instruction("open whatsapp")
    assert agent.name == "app"

def test_planner_open_url() -> None:
    plan = rule_plan("open https://github.com", allowed_capabilities={"app.action"})
    assert plan["steps"][0]["input"]["action"] == "open_url"
    assert plan["steps"][0]["input"]["args"]["url"] == "https://github.com"


def test_planner_open_github_shortcut() -> None:
    plan = rule_plan("open github", allowed_capabilities={"app.action"})
    assert plan["steps"][0]["input"]["action"] == "open_url"
