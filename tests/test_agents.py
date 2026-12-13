from __future__ import annotations

from victus.agents import route_instruction
from victus.service import VictusService


def test_route_coding() -> None:
    assert route_instruction("read README.md").name == "coding"
    assert route_instruction("run git status").name == "coding"
    assert route_instruction("fix bug in service.py").name == "coding"


def test_route_research() -> None:
    assert route_instruction("research latest AI agent frameworks").name == "research"
    assert route_instruction("what is retrieval augmented generation?").name == "research"


def test_route_media() -> None:
    assert route_instruction("render a reel about AI tools").name == "media"


def test_make_plan_includes_agent(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    plan = svc.make_plan("read README.md")
    assert plan["agent"]["name"] == "coding"
    assert plan["steps"][0]["capability"] == "workspace.read"
