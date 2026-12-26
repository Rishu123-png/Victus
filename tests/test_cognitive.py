"""Phase 5 cognitive planning: intent understanding, clause splitting,
hierarchical plans (bounded missions + DAG), summarized context budgets,
aur pause/resume ke saath multi-mission execution.
"""

import pytest

from victus import cognitive, planner
from victus.service import VictusService


def test_split_clauses_sequence_markers() -> None:
    clauses = cognitive.split_clauses(
        "pehle calc.py python file banao, phir uska test chalao aur last me summary batao"
    )
    assert len(clauses) >= 3
    assert "calc.py" in clauses[0]
    assert "test" in clauses[1].lower()
    assert cognitive.split_clauses("screenshot lo") == ["screenshot lo"]
    assert cognitive.split_clauses("") == []


def test_understand_intent_fields() -> None:
    it = cognitive.understand("demo.py me calculate function banao aur test chalao")
    assert it.target == "demo.py"
    assert it.agent_hint == "coding"
    assert it.expected_outcome == "tests pass"

    it2 = cognitive.understand("purani file delete mat karna, sirf test chalao")
    assert "no-delete" in it2.constraints
    assert "only-scope" in it2.constraints
    assert "preserve-existing" in it2.constraints

    it3 = cognitive.understand("message bhejo whatsapp par")
    assert "recipient missing" in it3.missing_info

    it4 = cognitive.understand("pehle a.py banao, phir b.py banao, aur last me dono test karo")
    assert it4.complexity == "complex"
    assert it4.clause_count >= 3


def test_build_context_budget_and_ranking() -> None:
    memories = [
        {"text": "random purani baat weather ki"},
        {"text": "user ko calculator app pasand hai"},
        {"text": "kal ki meeting notes"},
    ]
    ctx = cognitive.build_context(
        query="calculator",
        profile_text="name=test user",
        memories=memories,
        learned="hint: code pehle",
        suggestion="self_brain_suggestion: agent=coding",
        budget_chars=2000,
    )
    assert len(ctx) <= 2000
    assert "profile=" in ctx
    assert "brain_learned=" in ctx
    # query-matching memory ranked memory-block ke andar pehle aani chahiye
    mem_block = ctx.split("memory=")[1]
    assert mem_block.index("calculator") < mem_block.index("weather")

    # chhota budget: kabhi exceed nahi, omit-note aata hai
    tight = cognitive.build_context(
        query="x",
        profile_text="p" * 500,
        memories=[{"text": "alfa " * 40}, {"text": "beta " * 40}, {"text": "gamma " * 40}],
        budget_chars=300,
    )
    assert len(tight) <= 300


def test_validate_hierarchical_caps_and_deps() -> None:
    missions = [
        {
            "title": "file banao",
            "steps": [
                {
                    "id": "s1",
                    "capability": "workspace.write",
                    "resource": "workspace:a.py",
                    "input": {"path": "a.py", "content": "x"},
                }
            ],
        },
        {
            "title": "test chalao",
            "steps": [
                {
                    "id": "s1",
                    "capability": "command.run",
                    "resource": "workspace:.",
                    "input": {"command": "python -m pytest -q"},
                }
            ],
        },
    ]
    out = planner.validate_hierarchical("goal", missions)
    ids = [s["id"] for s in out["steps"]]
    assert ids == ["m1.s1", "m2.s1"]
    assert out["steps"][1]["depends_on"] == ["m1.s1"]  # sequential missions
    assert out["budget"]["max_total_steps"] == planner.MAX_TOTAL_STEPS

    with pytest.raises(ValueError, match="too many missions"):
        planner.validate_hierarchical("g", missions * 3)
    big = [{"title": "x", "steps": missions[0]["steps"] * 6}]
    with pytest.raises(ValueError, match="steps"):
        planner.validate_hierarchical("g", big)


def test_make_plan_hierarchical_and_resume(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    plan = svc.make_plan(
        "pehle demo_h.py python file banao, phir test file banao test_demo_h.py, "
        "aur last me pytest chalao"
    )
    assert plan["hierarchical"] is True
    assert len(plan["missions"]) >= 2
    assert plan["intent"]["complexity"] == "complex"
    step_ids = [s["id"] for s in plan["steps"]]
    assert step_ids[0].startswith("m1.")
    assert any(sid.startswith("m2.") for sid in step_ids)

    # execution pause/resume: approval gates par rukta hai, approve karne par aage badhta hai
    out = svc.run_until_blocked(plan["task_id"], limit=10)
    rounds = 0
    while out["status"] == "awaiting_approval" and rounds < 6:
        st = svc.task_state(plan["task_id"])
        awaiting = [s.id for s in st.steps if s.id in st.awaiting]
        assert awaiting, "status awaiting_approval hai par koi step us state me nahi"
        out = svc.approve_and_continue(plan["task_id"], awaiting[0], limit=10)
        rounds += 1
    assert out["status"] == "completed"
    assert (tmp_path / "demo_h.py").exists()


def test_mission_progress_report(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    res = svc.mission("pehle demo_m.py python file banao, phir test file banao test_demo_m.py")
    if res.get("hierarchical"):
        assert "mission_progress" in res
        assert len(res["mission_progress"]) >= 2
        first = res["mission_progress"][0]
        assert first["id"] == "m1"
        assert first["status"] in {"active", "completed", "pending"}
