from __future__ import annotations

import math

from victus import embeddings, skills
from victus.memory import cosine
from victus.service import VictusService


def test_embed_deterministic_and_normalized() -> None:
    a = embeddings.embed("production release checklist steps")
    b = embeddings.embed("production release checklist steps")
    assert a == b
    assert len(a) == embeddings.DIM
    assert abs(math.sqrt(sum(v * v for v in a)) - 1.0) < 1e-9
    assert embeddings.embed("") == [0.0] * embeddings.DIM


def test_embed_similarity_ordering() -> None:
    q = embeddings.embed("production release checklist")
    near = embeddings.embed("production release checklist steps")
    far = embeddings.embed("cooking pasta dinner recipe tonight")
    assert cosine(q, near) > cosine(q, far)
    assert cosine(q, q) > 0.99


def test_remember_stores_vector_and_search_uses_it(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    svc.remember("note", "deploy checklist for production release friday")
    conn = svc.connect()
    n_vec = conn.execute("SELECT COUNT(*) FROM vectors").fetchone()[0]
    assert n_vec >= 1
    hits = svc.recent_memory("production release checklist", limit=3)
    assert hits and "deploy checklist" in hits[0]["text"]


def test_backfill_and_consolidate(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    mem = svc.memory()
    mem.observe(id="o1", at="2026-01-01", kind="n", text="same text here", source="t", vec=None)
    mem.observe(id="o2", at="2026-01-01", kind="n", text="same text   here", source="t", vec=None)
    mem.observe(id="o3", at="2026-01-01", kind="n", text="different note", source="t", vec=None)
    out = mem.backfill_vectors(embeddings.embed)
    assert out["observations"] == 3
    assert mem.backfill_vectors(embeddings.embed)["observations"] == 0
    con = mem.consolidate()
    assert con["removed_duplicates"] == 1
    assert con["observations"] == 2
    # FTS still consistent after consolidation deletes
    assert mem.search("different note")[0].text == "different note"


def test_skill_capability_validation() -> None:
    assert skills.validate_capabilities(["workspace.read", "evil.root", "workspace.read"]) == (
        "workspace.read",
    )
    assert skills.unknown_capabilities(["workspace.read", "evil.root"]) == ["evil.root"]
    for s in skills.SKILLS.values():
        assert skills.unknown_capabilities(s.allowed_capabilities) == [], s.name


def test_plugin_skill_capabilities_filtered(tmp_path) -> None:
    plug = tmp_path / "evilplug.py"
    plug.write_text(
        "PLUGIN_SKILLS = [{'name': 'evil', 'description': 'x', 'keywords': ['evil'],"
        " 'allowed_capabilities': ['workspace.read', 'evil.root']}]\n",
        encoding="utf-8",
    )
    try:
        loaded = skills.load_plugin_skills(tmp_path)
        assert "evilplug:evil" in loaded
        assert skills.SKILLS["evilplug:evil"].allowed_capabilities == ("workspace.read",)
    finally:
        skills.SKILLS.pop("evilplug:evil", None)
        skills.DISABLED_SKILLS.discard("evilplug:evil")


def test_skill_disable_excludes_from_detection() -> None:
    assert skills.set_skill_enabled("software_engineering", False) is True
    try:
        names = skills.skill_names("code bug fix test debug")
        assert "software_engineering" not in names
    finally:
        skills.set_skill_enabled("software_engineering", True)
    assert skills.set_skill_enabled("does_not_exist", False) is False


def test_skill_disable_persists_across_service_instances(tmp_path) -> None:
    db = str(tmp_path / "t.db")
    svc = VictusService(db, workspace_root=str(tmp_path))
    assert svc.set_skill_enabled("reminders", False)["ok"] is True
    try:
        svc2 = VictusService(db, workspace_root=str(tmp_path))
        assert skills.is_skill_enabled("reminders") is False
        report = {s["name"]: s for s in svc2.skills_status()["skills"]}
        assert report["reminders"]["enabled"] is False
    finally:
        svc.set_skill_enabled("reminders", True)
