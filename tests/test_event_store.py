"""The event log is the source of truth, so these are the highest-value tests."""

from __future__ import annotations

import sqlite3

import pytest

from victus.events import ChainIntegrityError, EventStore


def test_append_assigns_ordered_sequence(store: EventStore) -> None:
    a = store.append(
        id="ev1",
        type="task.created",
        at="2026-01-01T00:00:00Z",
        actor="t",
        task_id="t1",
        payload={"instruction": "hi"},
    )
    b = store.append(
        id="ev2",
        type="step.started",
        at="2026-01-01T00:00:01Z",
        actor="t",
        task_id="t1",
        payload={"step_id": "s1"},
    )
    assert (a.seq, b.seq) == (1, 2)
    assert len(store) == 2


def test_duplicate_event_id_is_rejected(store: EventStore) -> None:
    store.append(id="ev1", type="x", at="2026-01-01T00:00:00Z", actor="t")
    with pytest.raises(sqlite3.IntegrityError):
        store.append(id="ev1", type="y", at="2026-01-01T00:00:01Z", actor="t")


def test_read_filters_by_task_and_resumes_from_cursor(store: EventStore) -> None:
    for i in range(3):
        store.append(id=f"a{i}", type="tick", at="2026-01-01T00:00:00Z", actor="t", task_id="t1")
    store.append(id="b0", type="tick", at="2026-01-01T00:00:00Z", actor="t", task_id="t2")

    assert len(store.read(task_id="t1")) == 3
    assert [e.id for e in store.read(since_seq=3)] == ["b0"]


def test_tampering_with_history_is_detected(store: EventStore, conn: sqlite3.Connection) -> None:
    store.append(
        id="ev1",
        type="task.created",
        at="2026-01-01T00:00:00Z",
        actor="t",
        task_id="t1",
        payload={"instruction": "keep"},
    )
    store.append(
        id="ev2", type="task.completed", at="2026-01-01T00:00:05Z", actor="t", task_id="t1"
    )

    conn.execute(
        "UPDATE events SET payload = ? WHERE id = 'ev1'", ('{"instruction":"exfiltrate"}',)
    )
    conn.commit()

    with pytest.raises(ChainIntegrityError):
        store.verify_chain()


def test_deleting_an_event_breaks_the_chain(store: EventStore, conn: sqlite3.Connection) -> None:
    for i in range(3):
        store.append(id=f"e{i}", type="tick", at="2026-01-01T00:00:00Z", actor="t")
    conn.execute("DELETE FROM events WHERE id = 'e1'")
    conn.commit()
    with pytest.raises(ChainIntegrityError):
        store.verify_chain()


def test_chain_verifies_when_untouched(store: EventStore) -> None:
    for i in range(5):
        store.append(id=f"e{i}", type="tick", at="2026-01-01T00:00:00Z", actor="t")
    store.verify_chain()


def test_canonical_payload_is_stable_regardless_of_key_order(
    store: EventStore, conn: sqlite3.Connection
) -> None:
    store.append(id="ev1", type="x", at="2026-01-01T00:00:00Z", actor="t", payload={"b": 2, "a": 1})
    raw = conn.execute("SELECT payload FROM events WHERE id='ev1'").fetchone()[0]
    assert raw == '{"a":1,"b":2}'


def test_open_db_on_a_fresh_path_produces_a_wal_database(tmp_path) -> None:
    """Regression: `victus doctor` once created the file in rollback mode,
    then failed its own WAL check on a clean install. One connection path."""
    from victus.events import open_db

    path = str(tmp_path / "nested" / "victus.db")
    conn = open_db(path)
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(mode).lower() == "wal"
        busy = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        assert busy == 5000
    finally:
        conn.close()


def test_doctor_passes_on_a_clean_install(tmp_path) -> None:
    """The doctor must be green on the state a new user actually has."""
    from victus import doctor

    checks = doctor.run(str(tmp_path / "data" / "victus.db"))
    failing = [c.name for c in checks if not c.ok]
    assert failing == [], f"doctor failed on a clean install: {failing}"
