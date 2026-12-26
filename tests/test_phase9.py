from __future__ import annotations

import time

from victus.service import VictusService


def _svc(tmp_path) -> VictusService:
    return VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))


def test_proactive_brief_due_reminders_peek_only(tmp_path) -> None:
    svc = _svc(tmp_path)
    store = svc._reminder_store()
    past = store.add("purana kaam karo", due_at_ts=time.time() - 60)
    future = store.add("baad me wala", due_at_ts=time.time() + 3600)

    brief = svc.proactive_brief()
    assert brief["ok"] is True
    due_ids = [d["id"] for d in brief["signals"]["due_reminders"]]
    assert due_ids == [past["id"]]
    assert brief["signals"]["upcoming_reminders"] == 1
    assert any(s["kind"] == "reminder_due" for s in brief["suggestions"])
    # peek only: brief fired kuch mark nahi karta
    pending_ids = [r["id"] for r in store.list_pending()]
    assert past["id"] in pending_ids and future["id"] in pending_ids


def test_fire_due_reminders_marks_fired(tmp_path) -> None:
    svc = _svc(tmp_path)
    store = svc._reminder_store()
    past = store.add("fire karo", due_at_ts=time.time() - 5)
    store.add("ruko", due_at_ts=time.time() + 600)

    out = svc.fire_due_reminders()
    assert out["ok"] is True
    assert [f["id"] for f in out["fired"]] == [past["id"]]
    # dusri baar fire karne par kuch nahi bachta
    assert svc.fire_due_reminders()["fired"] == []


def test_proactive_brief_sees_awaiting_approval(tmp_path) -> None:
    svc = _svc(tmp_path)
    plan = svc.make_plan("run echo proactive-check")
    r1 = svc.run_next(plan["task_id"])
    assert r1["needs_approval"] is True

    brief = svc.proactive_brief()
    awaiting = brief["signals"]["awaiting_approval"]
    assert any(a["task_id"] == plan["task_id"] for a in awaiting)
    assert any(s["kind"] == "approval_pending" for s in brief["suggestions"])


def test_proactive_brief_recent_files_and_shape(tmp_path) -> None:
    (tmp_path / "myproject").mkdir()
    (tmp_path / "myproject" / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data" / "secret.json").write_text("{}", encoding="utf-8")

    svc = _svc(tmp_path)
    brief = svc.proactive_brief()
    assert set(brief) == {"ok", "generated_at", "signals", "suggestions"}
    names = [f["name"] for f in brief["signals"]["recent_files"]]
    assert "myproject/main.py" in names
    assert all(not n.startswith("data/") for n in names)
    assert all(set(s) == {"kind", "text", "hint"} for s in brief["suggestions"])
