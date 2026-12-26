"""Saare layers advanced: fuzzy routing, Hinglish voice filler, asal media
render + draft publish, layers status, learning reliability, self-brain
knowledge-training."""

import os

from victus import agents, brain_dev
from victus.service import VictusService, render_media_card, save_social_draft
from victus.voice import clean_transcript


def test_fuzzy_routing_fallback() -> None:
    # koi keyword-score nahi, lekin token overlap se sahi agent
    assert agents.route_instruction("chrome par yeh page kholo").name == "app"
    # default abhi bhi waisa hi hai jab kuch match na mile
    assert agents.route_instruction("kuch random baat karo").name == "coding"
    # existing strong signals abhi bhi kaam karte hain
    assert agents.route_instruction("render a reel about AI tools").name == "media"
    assert agents.route_instruction("read README.md").name == "coding"


def test_voice_hinglish_fillers() -> None:
    assert (
        clean_transcript("matlab yeh kaam kal ho jayega, samajh gaye")["text"]
        == "Yeh kaam kal ho jayega."
    )
    out = clean_transcript("yeh kaam, matlab, kal ho jayega")["text"]
    assert "matlab" not in out.lower()
    assert clean_transcript("arey yeh file kholo")["text"] == "Yeh file kholo."
    # asli content wala "matlab" (matlab = meaning) bacha rehta hai
    assert "matlab" in clean_transcript("iska matlab kya hai")["text"].lower()


def test_media_render_real_file_and_draft(tmp_path) -> None:
    root = str(tmp_path)
    r = render_media_card(root, {"title": "AI Tools Guide", "subtitle": "Top 5 tools"})
    assert r["ok"] is True and r["format"] == "svg" and r["path"].startswith("exports/")
    svg_path = os.path.join(root, r["path"])
    assert os.path.exists(svg_path)
    with open(svg_path, encoding="utf-8") as f:
        svg = f.read()
    assert "AI Tools Guide" in svg and "<svg" in svg

    d = save_social_draft(root, {"platform": "instagram", "text": "New video out now!"})
    assert d["posted"] is False  # Victus khud kabhi post nahi karta
    assert os.path.exists(os.path.join(root, d["draft_path"]))


def test_layers_status_and_media_note(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    st = svc.agents_status()
    layers = st["layers"]
    for key in ("core", "brain_llm", "self_brain", "world_brain", "learning", "voice", "media"):
        assert key in layers
    assert "66 topics" in layers["world_brain"]
    media = next(a for a in st["agents"] if a["name"] == "media")
    assert any("SVG" in n for n in media["notes"])


def test_brain_dev_reliability_and_stable() -> None:
    store = brain_dev.empty_store()
    for _ in range(3):
        brain_dev.record_experience(
            store,
            instruction="system status batao",
            agent="app",
            capabilities=["system.info"],
            status="completed",
        )
    for _ in range(2):
        brain_dev.record_experience(
            store,
            instruction="lock karo",
            agent="app",
            capabilities=["app.action"],
            status="failed",
            failures=["nahi chal raha"],
        )
    ctx = brain_dev.planner_context(store, "system status")
    assert "Pakka chalne" in ctx and "fail hue" in ctx
    drafts = [d for d in brain_dev.mine_patterns(store) if d["kind"] == "stable_capability"]
    assert drafts and "system.info" in drafts[0]["title"]


def test_self_brain_knowledge_training(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    st = svc.build_self_brain(source="test")
    assert st["knowledge_samples"] >= 60
    assert st["samples"] >= 100
    assert st["agent_accuracy_pct"] >= 60  # knowledge training se accuracy badhi
    s = svc._self_brain_suggest("chrome par yeh page kholo")
    assert s["top_agents"][0][0] == "app"


def test_knowledge_new_topics(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    r = svc.chat("mars grah ke baare me batao")
    assert r["mode"] == "knowledge" and "Mars" in r["reply"]
    r2 = svc.chat("tumhe kya pata hai")
    assert r2["mode"] == "knowledge_report" and "66" in r2["reply"]
