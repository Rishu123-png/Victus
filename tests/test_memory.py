"""Memory: hybrid retrieval, provenance, supersession, forgetting."""

from __future__ import annotations

import sqlite3

import pytest

from victus.memory import Memory, cosine


@pytest.fixture()
def mem(conn: sqlite3.Connection) -> Memory:
    return Memory(conn)


def test_lexical_search_finds_an_observation(mem: Memory) -> None:
    mem.observe(
        id="o1",
        at="2026-11-01T00:00:00Z",
        kind="note",
        text="Axonix reel about local AI models",
        source="chat",
    )
    hits = mem.search("axonix")
    assert [h.id for h in hits] == ["o1"]
    assert hits[0].source == "chat"


def test_search_does_not_crash_on_punctuation(mem: Memory) -> None:
    mem.observe(
        id="o1",
        at="2026-11-01T00:00:00Z",
        kind="note",
        text="state-of-the-art, isn't it?",
        source="chat",
    )
    assert mem.search("state-of-the-art isn't") is not None


def test_vector_search_finds_a_semantic_match_without_keywords(mem: Memory) -> None:
    mem.observe(
        id="o1",
        at="2026-11-01T00:00:00Z",
        kind="note",
        text="the committee decided to postpone",
        source="chat",
        vec=[1.0, 0.0, 0.0],
    )
    mem.observe(
        id="o2",
        at="2026-11-01T00:00:00Z",
        kind="note",
        text="we celebrated a birthday",
        source="chat",
        vec=[0.0, 1.0, 0.0],
    )
    hits = mem.search("deferred", query_vec=[0.95, 0.05, 0.0])
    assert hits[0].id == "o1"


def test_hybrid_beats_either_alone(mem: Memory) -> None:
    mem.observe(
        id="lexical",
        at="2026-11-01T00:00:00Z",
        kind="note",
        text="gpu price watch",
        source="chat",
        vec=[0.0, 1.0, 0.0],
    )
    mem.observe(
        id="semantic",
        at="2026-11-01T00:00:00Z",
        kind="note",
        text="silicon cost observation",
        source="chat",
        vec=[1.0, 0.0, 0.0],
    )
    hits = mem.search("gpu", query_vec=[0.9, 0.1, 0.0])
    ids = [h.id for h in hits]
    assert set(ids[:2]) == {"lexical", "semantic"}


def test_supersession_withdraws_the_old_fact_but_keeps_history(mem: Memory) -> None:
    mem.assert_fact(
        id="f1",
        subject="axonix.posting_days",
        statement="3 per week",
        confidence=0.6,
        source="chat",
        created_at="2026-10-01T00:00:00Z",
    )
    mem.assert_fact(
        id="f2",
        subject="axonix.posting_days",
        statement="5 per week",
        confidence=0.9,
        source="user",
        created_at="2026-11-01T00:00:00Z",
        supersedes="f1",
    )
    active = {s: (t, c) for s, t, c in mem.active_facts()}
    assert active["axonix.posting_days"] == ("5 per week", 0.9)
    # the old belief is still readable for audit
    assert mem._c.execute("SELECT withdrawn FROM facts WHERE id='f1'").fetchone()[0] == 1


def test_user_can_withdraw_a_fact(mem: Memory) -> None:
    mem.assert_fact(
        id="f1",
        subject="s",
        statement="stale belief",
        confidence=0.5,
        source="chat",
        created_at="2026-10-01T00:00:00Z",
    )
    mem.withdraw("f1")
    assert list(mem.active_facts()) == []


def test_cosine_edge_cases() -> None:
    assert cosine([0, 0], [1, 1]) == 0.0
    assert cosine([1, 0], [1, 0]) == pytest.approx(1.0)


def test_observation_keeps_provenance_and_trust(mem: Memory) -> None:
    mem.observe(
        id="o1",
        at="2026-11-01T00:00:00Z",
        kind="web",
        text="a claim from a blog",
        source="https://blog.example",
        trust="untrusted",
    )
    row = mem._c.execute("SELECT trust, source FROM observations WHERE id='o1'").fetchone()
    assert tuple(row) == ("untrusted", "https://blog.example")
