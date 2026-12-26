from __future__ import annotations

import pytest

from victus.planner import rule_plan, validate_plan


def test_rule_plan_read() -> None:
    plan = rule_plan("read README.md")
    assert plan["steps"][0]["capability"] == "workspace.read"
    assert plan["steps"][0]["input"]["path"] == "README.md"


def test_rule_plan_command() -> None:
    plan = rule_plan("run git status")
    assert plan["steps"][0]["capability"] == "command.run"
    assert plan["steps"][0]["input"]["command"] == "git status"


def test_validate_plan_rejects_unknown_capability() -> None:
    with pytest.raises(ValueError, match="unknown capability"):
        validate_plan({"steps": [{"id": "s1", "capability": "system.shell"}]})


def test_validate_plan_rejects_bad_dag() -> None:
    with pytest.raises(ValueError, match="unknown"):
        validate_plan(
            {"steps": [{"id": "s1", "capability": "workspace.read", "depends_on": ["nope"]}]}
        )


def test_validate_plan_rejects_too_many_steps() -> None:
    steps = [{"id": f"s{i}", "capability": "workspace.read"} for i in range(6)]
    with pytest.raises(ValueError, match="max 5"):
        validate_plan({"steps": steps})


from victus.gateway import FakeProvider, Gateway
from victus.planner import make_plan


def test_gateway_plan_used_when_available() -> None:
    scripted = {
        "Victus planner": '{"steps":[{"id":"s1","capability":"workspace.read","resource":"workspace:README.md","depends_on":[],"idempotent":true,"input":{"path":"README.md"}}]}'
    }
    gw = Gateway(provider=FakeProvider(scripted=scripted))
    plan = make_plan("please read the readme", gateway=gw, model="openai/gpt-oss-120b")
    assert plan["source"] == "gateway"
    assert plan["steps"][0]["capability"] == "workspace.read"


def test_gateway_plan_falls_back_on_bad_output() -> None:
    gw = Gateway(provider=FakeProvider(scripted={"Victus planner": "not json"}))
    plan = make_plan("read README.md", gateway=gw, model="openai/gpt-oss-120b")
    assert plan["source"] == "rule_fallback"
    assert plan["steps"][0]["capability"] == "workspace.read"
