"""PC care (system.info), reminders, brain-detect, agents-status, plugin skills."""

from victus import agents, planner, reminders, skills, system_info
from victus.service import VictusService


def test_system_info_gather_shape() -> None:
    info = system_info.gather_system_info(".")
    assert info["ok"] is True
    assert info["platform"]
    assert "PC status" in info["summary"]
    assert isinstance(info["disk"], dict)


def test_parse_delay_and_extract() -> None:
    assert reminders.parse_delay_seconds("remind me in 10 minutes to call mom") == 600
    assert reminders.parse_delay_seconds("in 2 hours check oven") == 7200
    assert reminders.parse_delay_seconds("in 30 seconds beep") == 30
    assert reminders.parse_delay_seconds("remind me to call mom") is None
    assert reminders.extract_reminder_text("remind me in 10 minutes to call mom") == "call mom"
    assert reminders.extract_reminder_text("remind me to buy milk") == "buy milk"


def test_reminder_store_cycle(tmp_path) -> None:
    store = reminders.ReminderStore(str(tmp_path / "r.json"))
    r = store.add("call mom", delay_seconds=60, now_ts=1000.0)
    assert store.list_pending(now_ts=1000.0)[0]["text"] == "call mom"
    assert store.pop_due(now_ts=1059.0) == []
    due = store.pop_due(now_ts=1061.0)
    assert due and due[0]["id"] == r["id"]
    r2 = store.add("gym", delay_seconds=3600, now_ts=1000.0)
    assert store.cancel(r2["id"]) is True
    assert store.list_pending(now_ts=9999.0) == []


def test_planner_shortcuts() -> None:
    p = planner.rule_plan("system status batao")
    assert p["steps"][0]["capability"] == "system.info"
    p2 = planner.rule_plan("remind me in 5 minutes to call mom")
    s = p2["steps"][0]
    assert s["capability"] == "reminder.set"
    assert s["input"]["delay_seconds"] == 300
    assert "call mom" in s["input"]["text"]


def test_service_chat_system_and_reminder(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    r = svc.chat("system status batao")
    assert r["mode"] == "system_info"
    assert "PC status" in r["reply"]

    r2 = svc.chat("remind me in 5 minutes to call mom")
    assert r2["mode"] == "reminder"
    assert "call mom" in r2["reply"]

    lst = svc.list_reminders()
    assert lst["ok"] and len(lst["reminders"]) == 1

    r3 = svc.chat("my reminders batao")
    assert r3["mode"] == "reminder_list"
    assert "call mom" in r3["reply"]


def test_agents_status(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    st = svc.agents_status()
    by = {a["name"]: a for a in st["agents"]}
    assert by["coding"]["status"] == "working"
    assert by["media"]["status"] == "partial"
    assert by["media"]["pending"]
    assert "brain_reachable" in st
    assert by["boss"]["notes"], "boss notes must explain brain state"


def test_brain_detect_unreachable_and_ready(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))

    def boom(url):
        raise ConnectionError("refused")

    d = svc.brain_detect(_probe=boom)
    assert d["reachable"] is False
    assert "Ollama" in d["recommendation"]

    svc.save_brain_config(
        {"enabled": True, "base_url": "http://127.0.0.1:11434/v1", "model": "qwen3:8b"}
    )

    def okprobe(url):
        return {"models": [{"name": "qwen3:8b"}, {"name": "llama3.2:3b"}]}

    d2 = svc.brain_detect(_probe=okprobe)
    assert d2["reachable"] is True
    assert d2["model_present"] is True
    assert "qwen3:8b" in d2["models"]


def test_plugin_skills_loader(tmp_path) -> None:
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "wxplug.py").write_text(
        'PLUGIN_SKILLS=[{"name":"weather","description":"Weather x","keywords":["mausam"],'
        '"allowed_capabilities":["research.fetch"]}]\n',
        encoding="utf-8",
    )
    (plugins / "badplug.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
    loaded = skills.load_plugin_skills(str(plugins))
    assert "wxplug:weather" in loaded
    assert skills.SKILLS["wxplug:weather"].description == "Weather x"
    assert "wxplug:weather" in skills.skill_names("mausam kaisa hai")


def test_routing_pc_care_and_reminders() -> None:
    assert agents.route_instruction("system status batao").name == "app"
    assert agents.route_instruction("remind me in 5 minutes to call mom").name == "boss"
    assert agents.route_instruction("read README.md").name == "coding"


def test_system_info_executor_path(tmp_path) -> None:
    # Regression: handler payload me floats canonical-JSON tod dete the (500).
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    p = svc.make_plan("system status batao")
    assert p["agent"]["name"] == "app"
    r = svc.run_until_blocked(p["task_id"], limit=3)
    assert r["status"] == "completed"
