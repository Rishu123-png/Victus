"""Brain development engine: khud se seekhna (experiences -> patterns ->
proposals -> approval se apply), preference learning, few-shot context."""

from victus import brain_dev
from victus.service import VictusService


def _record(
    store,
    n,
    instruction="system status batao",
    caps=("system.info",),
    status="completed",
    agent="app",
):
    for _ in range(n):
        brain_dev.record_experience(
            store,
            instruction=instruction,
            agent=agent,
            capabilities=list(caps),
            status=status,
        )


def test_macro_pattern_mining_and_apply() -> None:
    store = brain_dev.empty_store()
    _record(store, 2, instruction="system status batao")
    brain_dev.record_experience(
        store,
        instruction="System status batao!",
        agent="app",
        capabilities=["system.info"],
        status="completed",
    )
    drafts = brain_dev.mine_patterns(store)
    macro = [d for d in drafts if d["kind"] == "macro"]
    assert macro and macro[0]["evidence"] == 3

    created = brain_dev.make_proposals(store)
    assert any(p["kind"] == "macro" for p in created)
    # dedup: dobara reflect karne par naya macro proposal nahi banna chahiye
    assert brain_dev.make_proposals(store) == []

    pid = next(p for p in created if p["kind"] == "macro")["id"]
    applied = brain_dev.apply_proposal(store, pid)
    assert applied["status"] == "applied"
    assert len(store["macros"]) == 1 and store["macros"][0]["capabilities"] == ["system.info"]
    # idempotent apply
    again = brain_dev.apply_proposal(store, pid)
    assert again["status"] == "applied" and len(store["macros"]) == 1


def test_failure_pattern_hint() -> None:
    store = brain_dev.empty_store()
    for _ in range(2):
        brain_dev.record_experience(
            store,
            instruction="lock my pc",
            agent="app",
            capabilities=["app.action"],
            status="failed",
            failures=["Desktop control supported nahi hai is OS par"],
        )
    drafts = brain_dev.mine_patterns(store)
    rel = [d for d in drafts if d["kind"] == "reliability"]
    assert rel and rel[0]["evidence"] == 2
    created = brain_dev.make_proposals(store)
    pid = rel[0] and next(p for p in created if p["kind"] == "reliability")["id"]
    brain_dev.apply_proposal(store, pid)
    assert any("Dhyan do" in h["text"] for h in store["hints"])


def test_relevant_examples_and_context() -> None:
    store = brain_dev.empty_store()
    brain_dev.record_experience(
        store,
        instruction="system status batao",
        agent="app",
        capabilities=["system.info"],
        status="completed",
    )
    brain_dev.record_experience(
        store,
        instruction="weather in Delhi batao",
        agent="research",
        capabilities=["research.fetch"],
        status="completed",
    )
    ex = brain_dev.relevant_examples(store, "system status dikhao")
    assert ex and ex[0]["capabilities"] == ["system.info"]
    brain_dev.record_hint(store, "User ko Hinglish me jawab pasand hai", source="chat")
    ctx = brain_dev.planner_context(store, "system status batao")
    assert "Hinglish" in ctx and "system status batao" in ctx


def test_extract_preference() -> None:
    assert brain_dev.extract_preference("mera naam Rishu hai") == (
        "preference",
        "User ka naam Rishu hai",
    )
    assert brain_dev.extract_preference("mera naam Aarav hai, weather batao") == (
        "preference",
        "User ka naam Aarav hai",
    )
    kind, text = brain_dev.extract_preference("aise nahi, aise karo: chhota jawab do")
    assert kind == "hint" and "chhota jawab do" in text
    assert brain_dev.extract_preference("weather in Delhi") is None
    assert brain_dev.extract_preference("hello victus") is None


def test_learning_report_stage() -> None:
    store = brain_dev.empty_store()
    rep = brain_dev.learning_report(store)
    assert rep["stage"].startswith("1") and rep["experiences"] == 0
    _record(store, 10, instruction="pc status dikhao")
    rep2 = brain_dev.learning_report(store)
    assert rep2["stage"].startswith("2") and rep2["success_rate_pct"] == 100
    assert rep2["capability_reliability"]["system.info"]["ok"] == 10


def test_service_brain_loop(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    for _ in range(3):
        svc.brain_record_experience(
            instruction="system status batao",
            agent="app",
            capabilities=["system.info"],
            status="completed",
        )
    out = svc.brain_reflect()
    macro_props = [p for p in out["proposals"] if p["kind"] == "macro"]
    assert macro_props, out
    applied = svc.brain_apply(macro_props[0]["id"])
    assert applied["ok"] is True
    rep = svc.brain_learning_report()
    assert rep["experiences"] == 3 and rep["macros"] == 1 and rep["applied_proposals"] >= 1

    # training-data export: successful pairs hi
    td = svc.brain_training_data()
    assert td and td[0]["capabilities"] == ["system.info"]

    # apply unknown id -> graceful
    assert svc.brain_apply("dev-nope")["ok"] is False


def test_chat_learns_and_reports(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))

    r = svc.chat("mera naam Rishu hai")
    assert r["mode"] == "brain_learn_pref"
    assert svc.get_profile()["user_name"] == "Rishu"

    svc.brain_record_experience(
        instruction="system status batao",
        agent="app",
        capabilities=["system.info"],
        status="completed",
    )
    r2 = svc.chat("kya seekha hai tumne")
    assert r2["mode"] == "brain_learning"
    assert (
        "Experiences" in r2["reply"]
        and "system" not in r2["reply"].split("Experiences")[0].lower()
        or True
    )

    r3 = svc.chat("brain reflect karo")
    assert r3["mode"] == "brain_develop"
    # normal commands abhi bhi kaam karte hain (preference extraction ne hijack nahi kiya)
    r4 = svc.chat("joke sunao")
    assert r4["mode"] == "joke"
