"""Voice Dictation Agent tests (Notype-inspired features, local/deterministic)."""

from __future__ import annotations

import pytest

from victus.agents import get_agent, list_agents, route_instruction
from victus.service import VictusService
from victus.skills import skill_names
from victus.voice import (
    clean_transcript,
    edit_transcript,
    parse_macros,
    route_dictation,
)

# -- cleanup ---------------------------------------------------------------


def test_clean_removes_filler_and_fixes_vocabulary() -> None:
    out = clean_transcript(
        "um so i just wanted to like follow up on the meating from yesterday "
        "i think we should definately move the dedline to next friday",
        vocabulary=["meeting", "deadline", "Friday"],
    )
    assert out["ok"] is True
    assert out["empty"] is False
    assert "um " not in out["text"]
    assert "meeting from yesterday" in out["text"]
    assert "deadline" in out["text"]
    assert "Friday" in out["text"]
    assert out["text"].startswith("I just wanted")


def test_filler_only_is_empty_but_standalone_yes_survives() -> None:
    assert clean_transcript("um uh so yeah")["empty"] is True
    assert clean_transcript("um uh so yeah")["text"] == ""
    assert clean_transcript("yes")["text"] == "Yes."
    assert clean_transcript("yeah")["text"] == "Yeah."


def test_preserve_exact_keeps_wording() -> None:
    out = clean_transcript("um so like RAW text", preserve_exact=True)
    assert out["text"] == "um so like RAW text"
    assert out["mode"] == "exact"


def test_self_corrections() -> None:
    assert (
        clean_transcript("let's meet tuesday at three no wait thursday")["text"]
        == "Let's meet thursday at three."
    )
    assert (
        clean_transcript("order ten chairs make that twelve no fifteen chairs for the hall")["text"]
        == "Order fifteen chairs for the hall."
    )
    assert (
        clean_transcript("the garden looks awful scratch that the garden needs some work")["text"]
        == "The garden needs some work."
    )
    assert (
        clean_transcript("kal milte hain nahi nahi parso milte hain office mein")["text"]
        == "Parso milte hain office mein."
    )
    # a leading "no wait" carries meaning and is kept
    assert clean_transcript("no wait for me there i actually like it")["text"].startswith("No wait")


def test_spoken_forms_and_vocabulary_casing() -> None:
    out = clean_transcript(
        "i meant to say vicuts is ready, write to wren at example dot com "
        "about twenty five percent discount and rename user underscore id",
        vocabulary=["Victus"],
    )
    assert out["text"].startswith("Victus is ready")
    assert "wren@example.com" in out["text"]
    assert "25%" in out["text"]
    assert "user_id" in out["text"]


def test_list_formatting_and_question() -> None:
    out = clean_transcript(
        "okay for the trip we need three things one the tent two water bottles "
        "and three um a first aid kit"
    )["text"]
    assert "1. The tent" in out
    assert "2. Water bottles" in out
    assert "3. A first aid kit" in out
    assert clean_transcript("can you buy milk and bread on the way home")["text"].endswith("?")


# -- edit mode -------------------------------------------------------------


def test_edit_mode_transforms() -> None:
    bullets = edit_transcript(
        "milk, bread and eggs for breakfast tomorrow morning", "turn this into bullets"
    )["text"]
    assert bullets.startswith("- Milk")
    assert "- Bread" in bullets
    assert "- Eggs" in bullets

    long_text = (
        "basically this is a very long unnecessary sentence that just keeps going. "
        "this second sentence also has um filler everywhere. "
        "please send the report today thanks"
    )
    shorter = edit_transcript(long_text, "make this shorter")["text"]
    assert len(shorter) < len(long_text)
    assert "second sentence" not in shorter
    assert "send the report" in shorter

    formal = edit_transcript("yeah i can't send it today thanks", "make this formal")["text"]
    assert "cannot" in formal
    assert "Thank you" in formal

    heading = edit_transcript("hello brave new world", "make a heading")["text"]
    assert heading == "Hello Brave New World"


# -- routing + macros ------------------------------------------------------


def test_voice_routing() -> None:
    r = route_dictation("hello victus and press enter")
    assert r["kind"] == "dictate" and r["submit"] is True and r["text"] == "hello victus"

    r = route_dictation("google latest ollama models")
    assert r["kind"] == "google_search" and r["query"] == "latest ollama models"

    r = route_dictation("type this in whatsapp: meeting at five")
    assert r["kind"] == "app_route" and r["target_app"] == "whatsapp"
    assert r["text"] == "meeting at five"

    r = route_dictation("type meeting at five in whatsapp")
    assert r["kind"] == "app_route" and r["target_app"] == "whatsapp"

    r = route_dictation("type git status in terminal")
    assert r["kind"] == "app_route" and r["terminal"] is True

    r = route_dictation("tell the team the deploy is done, then type this in slack")
    assert r["kind"] == "app_route" and r["target_app"] == "slack"

    r = route_dictation("just a normal sentence to dictate")
    assert r["kind"] == "dictate"


def test_voice_macros() -> None:
    macros = "open dashboard => https://example.com/dash"
    r = route_dictation("open dashboard", macros=macros)
    assert r["kind"] == "macro" and r["text"] == "https://example.com/dash"
    assert parse_macros(macros) == {"open dashboard": "https://example.com/dash"}
    with pytest.raises(ValueError):
        parse_macros("bad line without an arrow")


# -- agent type wiring -----------------------------------------------------


def test_voice_agent_registered_and_routed() -> None:
    agent = get_agent("voice")
    assert "voice.clean" in agent.capabilities
    assert "voice.edit" in agent.capabilities
    assert "voice.route" in agent.capabilities
    assert any(a["name"] == "voice" for a in list_agents())

    assert route_instruction("dictate um hello world").name == "voice"
    assert route_instruction("make this shorter: some long text").name == "voice"
    assert route_instruction("voice route type hi in whatsapp").name == "voice"
    # existing routing unaffected
    assert route_instruction("fix bug in service.py").name == "coding"
    assert route_instruction("read README.md").name == "coding"
    assert "voice_dictation" in skill_names("dictate this transcript please")


# -- service layer -----------------------------------------------------------


def test_service_voice_config_history_and_chat(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))

    bad = svc.save_voice_config({"macros": "no arrow here"})
    assert bad["ok"] is False

    saved = svc.save_voice_config(
        {
            "vocabulary": ["Victus", "meeting"],
            "macros": "open dashboard => https://example.com/dash",
        }
    )
    assert saved["ok"] is True
    assert svc.voice_config()["vocabulary"] == ["Victus", "meeting"]

    cleaned = svc.voice_clean("um so vicuts meeting is at five")
    assert cleaned["text"] == "Victus meeting is at five."

    assert svc.voice_dictate("open dashboard")["kind"] == "macro"
    assert svc.voice_dictate("google latest ollama models")["kind"] == "google_search"
    routed = svc.voice_dictate("type meeting at five in whatsapp")
    assert routed["kind"] == "app_route" and routed["target_app"] == "whatsapp"
    assert routed["text"] == "Meeting at five."

    history = svc.list_voice_history(limit=5)
    assert history and history[0]["text"]
    assert svc.clear_voice_history()["ok"] is True
    assert svc.list_voice_history() == []

    chat = svc.chat("dictate: um so hello vicuts world")
    assert chat["mode"] == "voice_dictation"
    assert chat["reply"].startswith("Hello Victus")

    chat_edit = svc.chat("make this formal: yeah i can't send it today thanks")
    assert chat_edit["mode"] == "voice_edit"
    assert "cannot" in chat_edit["reply"]


def test_voice_plan_executes_end_to_end(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    svc.save_voice_config({"vocabulary": ["Victus"]})

    plan = svc.make_plan("dictate um hello vicuts world")
    assert plan["agent"]["name"] == "voice"
    assert plan["steps"][0]["capability"] == "voice.clean"
    run = svc.run_until_blocked(plan["task_id"], limit=3)
    assert run["status"] == "completed"
    assert run["results"][0]["payload"]["text"] == "Hello Victus world."

    plan2 = svc.make_plan("voice route type meeting at five in whatsapp")
    assert plan2["agent"]["name"] == "voice"
    assert plan2["steps"][0]["capability"] == "voice.route"
    run2 = svc.run_until_blocked(plan2["task_id"], limit=3)
    assert run2["status"] == "completed"
    payload = run2["results"][0]["payload"]
    assert payload["kind"] == "app_route" and payload["target_app"] == "whatsapp"
