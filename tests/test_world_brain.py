"""World Brain: Victus ke paas duniya ki jaankari (beginner→advanced) +
internet se khud seekhna (graceful offline, source ke saath)."""

import pytest

from victus import knowledge
from victus.service import VictusService


def test_builtin_coverage_levels_domains() -> None:
    rep = knowledge.knowledge_report(knowledge.all_builtin())
    assert rep["total"] >= 66
    assert rep["by_level"]["beginner"] >= 20
    assert rep["by_level"]["intermediate"] >= 18
    assert rep["by_level"]["advanced"] >= 16
    assert len(rep["by_domain"]) >= 8


def test_search_and_levels() -> None:
    entries = knowledge.all_builtin()
    e, s = knowledge.best_match(entries, "black hole kya hai")
    assert e is not None and s >= 2 and "black" in e["topic"]

    ea, _ = knowledge.best_match(entries, "black hole deep me samjhao", "advanced")
    assert ea["level"] == "advanced" and "Hawking" in ea["answer"]

    eb, _ = knowledge.best_match(entries, "aasan me photosynthesis samjhao", "beginner")
    assert eb["level"] == "beginner"

    assert knowledge.level_from_text("black hole deep me samjhao") == "advanced"
    assert knowledge.level_from_text("aasan me batao") == "beginner"
    assert knowledge.level_from_text("black hole kya hai") is None


def test_learn_from_web_fake_fetcher_and_dedup(tmp_path) -> None:
    def fake(topic):
        return {
            "title": "Quantum socks",
            "extract": "Quantum socks are experimental socks. They use quantum fibres. Tests are ongoing.",
            "url": "https://example.org/qs",
        }

    entry = knowledge.learn_from_web("quantum socks", fetcher=fake)
    assert entry["domain"] == "internet" and entry["source"] == "internet"
    assert entry["facts"] and "Quantum socks" in entry["facts"][0]

    path = tmp_path / "learned.json"
    knowledge.save_learned(str(path), [entry])
    loaded = knowledge.load_learned(str(path))
    _lst, added = knowledge.add_learned(loaded, entry)
    assert added is False  # dedup: dobara nahi judna chahiye
    assert knowledge.find_learned(loaded, "quantum socks") is not None

    with pytest.raises(knowledge.KnowledgeError):
        knowledge.learn_from_web(
            "x", fetcher=lambda t: (_ for _ in ()).throw(knowledge.KnowledgeError("down"))
        )


def test_chat_knowledge_answers(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))

    r = svc.chat("black hole kya hai")
    assert r["mode"] == "knowledge" and "gravity" in r["reply"].lower()

    r2 = svc.chat("black hole deep me samjhao")
    assert r2["mode"] == "knowledge" and "Hawking" in r2["reply"]

    r3 = svc.chat("photosynthesis aasan me samjhao")
    assert r3["mode"] == "knowledge"

    r4 = svc.chat("tumhe kya pata hai")
    assert r4["mode"] == "knowledge_report" and "World" in r4["reply"] or "topics" in r4["reply"]

    # normal commands hijack nahi hue
    assert svc.chat("joke sunao")["mode"] == "joke"
    assert svc.chat("system status batao")["mode"] != "knowledge"


def test_chat_learn_from_internet(tmp_path, monkeypatch) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))

    def fake_learn(topic, fetcher=None):
        return knowledge.entry_from_web(
            topic,
            {
                "title": "Quantum socks",
                "extract": "Quantum socks are experimental socks. They use quantum fibres. Tests are ongoing.",
                "url": "https://example.org/qs",
            },
        )

    monkeypatch.setattr(knowledge, "learn_from_web", fake_learn)
    r = svc.chat("internet se seekho quantum socks")
    assert r["mode"] == "brain_web_learn" and "Seekh liya" in r["reply"]

    # ab brain ko pata hai — bina internet ke jawab dega
    r2 = svc.chat("quantum socks kya hai")
    assert r2["mode"] == "knowledge" and "Quantum socks" in r2["reply"]

    # dedup: dobara seekhne par "pehle se pata hai"
    r3 = svc.chat("internet se seekho quantum socks")
    assert r3["mode"] == "brain_web_learn" and "pehle se pata hai" in r3["reply"]


def test_learn_offline_graceful(tmp_path, monkeypatch) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))

    def boom(topic, fetcher=None):
        raise knowledge.KnowledgeError("network down hai")

    monkeypatch.setattr(knowledge, "learn_from_web", boom)
    out = svc.brain_learn_web("quantum socks")
    assert out["ok"] is False and "network down" in out["error"]

    r = svc.chat("internet se seekho quantum socks")
    assert r["mode"] == "brain_web_learn_error"
