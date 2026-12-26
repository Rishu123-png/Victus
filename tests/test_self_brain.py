"""Self-Brain: Victus apna brain khud banata hai — train, eval, suggest, auto-retrain."""

from victus import self_brain
from victus.service import VictusService


def test_nb_predicts_agent() -> None:
    samples = self_brain.seed_samples()
    art = self_brain.make_artifact(samples, source="test", trained_on_experiences=0, prev=None)
    s = self_brain.suggest(art, "Delhi ka mausam kaisa hai")
    assert s["agent"] == "research"
    s2 = self_brain.suggest(art, "mic wala text saaf karo")
    assert s2["agent"] == "voice"
    assert art["samples"] == len(samples) == 45
    assert art["agent_accuracy_pct"] >= 50  # holdout par aadhe se zyada sahi
    assert len(s["top_agents"]) == 3 and s["top_agents"][0][0] == "research"


def test_build_and_status(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    assert svc.self_brain_status()["built"] is False
    st = svc.build_self_brain(source="test")
    assert st["ok"] is True and st["built"] is True and st["version"] == 1
    assert st["samples"] >= 90 and st["seed_samples"] == 45 and st["knowledge_samples"] >= 40

    # persistence: naya service instance (wahi workspace) brain dekhe
    svc2 = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    st2 = svc2.self_brain_status()
    assert st2["built"] is True and st2["version"] == 1

    # dobara build -> version badhega, history me dono entries
    st3 = svc2.build_self_brain(source="test")
    assert st3["version"] == 2 and len(st3["history"]) == 2


def test_self_brain_routing_override(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    svc.build_self_brain(source="test")
    # "garmi" wala phrasing rule-routing me boss-fallback hai (koi keyword nahi),
    # lekin self-brain ne seekha hai ki ye research (weather) hai.
    plan = svc.make_plan("bahar kitni garmi hai aajakal")
    assert plan["agent"]["name"] == "research"


def test_auto_retrain_after_10_experiences(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    for i in range(10):
        svc.brain_record_experience(
            instruction=f"system status batao {i}",
            agent="app",
            capabilities=["system.info"],
            status="completed",
        )
    st = svc.self_brain_status()
    assert st["built"] is True and st["source"] == "auto"


def test_chat_brain_banao_and_evolve(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    r = svc.chat("apna brain banao")
    assert r["mode"] == "brain_build" and "Self-Brain version" in r["reply"]

    r2 = svc.chat("tumhara brain kitna smart hai")
    assert r2["mode"] == "self_brain_status" and "accuracy" in r2["reply"].lower()

    r3 = svc.chat("brain evolve karo")
    assert r3["mode"] == "brain_evolve"
    assert r3["evolve"]["after"]["version"] >= 2

    # normal commands abhi bhi chalte hain
    assert svc.chat("joke sunao")["mode"] == "joke"
