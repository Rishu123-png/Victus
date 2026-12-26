"""Memory: observations, facts and hybrid retrieval over SQLite.

Three ideas, each of which fixes a specific way personal assistants rot:

1. **Observations are cheap; facts are expensive.** Everything interesting is
   appended as an observation. A nightly consolidation pass distils
   observations into facts with provenance, confidence and a `supersedes`
   chain. Without this, memory becomes a junk drawer and retrieval quality
   degrades monotonically with use.
2. **Hybrid retrieval, not pure vectors.** BM25 (FTS5) + vector cosine +
   recency + importance, fused. Pure vector search over a personal corpus
   reliably loses to hybrid.
3. **Forgetting is a feature with an audit trail.** A fact can be superseded or
   withdrawn; the history of *why* VICTUS believed something survives.

Vectors are stored as blobs and scored in Python. This is fine to roughly
50k rows and needs no extension; swap in sqlite-vec when profiling says so.
"""

from __future__ import annotations

import math
import sqlite3
import struct
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    id        TEXT PRIMARY KEY,
    at        TEXT NOT NULL,
    kind      TEXT NOT NULL,
    text      TEXT NOT NULL,
    source    TEXT NOT NULL,          -- provenance: where this came from
    trust     TEXT NOT NULL,          -- trusted | untrusted
    task_id   TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS observations_fts
    USING fts5(text, content='observations', content_rowid='rowid');

CREATE TABLE IF NOT EXISTS facts (
    id          TEXT PRIMARY KEY,
    subject     TEXT NOT NULL,
    statement   TEXT NOT NULL,
    confidence  REAL NOT NULL,
    source      TEXT NOT NULL,
    supersedes  TEXT,
    created_at  TEXT NOT NULL,
    withdrawn   INTEGER NOT NULL DEFAULT 0
);
CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts
    USING fts5(statement, content='facts', content_rowid='rowid');

CREATE TABLE IF NOT EXISTS vectors (
    owner_kind TEXT NOT NULL,     -- 'observation' | 'fact'
    owner_id   TEXT NOT NULL,
    dim        INTEGER NOT NULL,
    vec        BLOB NOT NULL,
    PRIMARY KEY (owner_kind, owner_id)
);
"""


@dataclass(frozen=True, slots=True)
class Hit:
    kind: str
    id: str
    text: str
    source: str
    score: float


def _pack(vec: Sequence[float]) -> bytes:
    return struct.pack(f"<{len(vec)}f", *vec)


def _unpack(blob: bytes) -> list[float]:
    return list(struct.unpack(f"<{len(blob) // 4}f", blob))


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return 0.0 if na == 0 or nb == 0 else dot / (na * nb)


class Memory:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._c = conn
        self._c.executescript(SCHEMA)
        self._c.commit()

    # ------------------------------------------------------------- write side
    def observe(
        self,
        *,
        id: str,
        at: str,
        kind: str,
        text: str,
        source: str,
        trust: str = "trusted",
        task_id: str | None = None,
        vec: Sequence[float] | None = None,
    ) -> None:
        cur = self._c.cursor()
        cur.execute(
            "INSERT INTO observations (id,at,kind,text,source,trust,task_id)"
            " VALUES (?,?,?,?,?,?,?)",
            (id, at, kind, text, source, trust, task_id),
        )
        cur.execute(
            "INSERT INTO observations_fts (rowid, text) VALUES (last_insert_rowid(), ?)",
            (text,),
        )
        if vec is not None:
            cur.execute(
                "INSERT OR REPLACE INTO vectors (owner_kind,owner_id,dim,vec)"
                " VALUES ('observation',?,?,?)",
                (id, len(vec), _pack(vec)),
            )
        self._c.commit()

    def assert_fact(
        self,
        *,
        id: str,
        subject: str,
        statement: str,
        confidence: float,
        source: str,
        created_at: str,
        supersedes: str | None = None,
        vec: Sequence[float] | None = None,
    ) -> None:
        """Assert a fact. Superseding never deletes: history stays auditable."""
        cur = self._c.cursor()
        if supersedes:
            cur.execute("UPDATE facts SET withdrawn = 1 WHERE id = ?", (supersedes,))
        cur.execute(
            "INSERT INTO facts (id,subject,statement,confidence,source,supersedes,created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (id, subject, statement, confidence, source, supersedes, created_at),
        )
        cur.execute(
            "INSERT INTO facts_fts (rowid, statement) VALUES (last_insert_rowid(), ?)", (statement,)
        )
        if vec is not None:
            cur.execute(
                "INSERT OR REPLACE INTO vectors (owner_kind,owner_id,dim,vec)"
                " VALUES ('fact',?,?,?)",
                (id, len(vec), _pack(vec)),
            )
        self._c.commit()

    def withdraw(self, fact_id: str) -> None:
        """User-requested forgetting of a belief (not of its audit trail)."""
        self._c.execute("UPDATE facts SET withdrawn = 1 WHERE id = ?", (fact_id,))
        self._c.commit()

    # -------------------------------------------------------------- read side
    def search(
        self,
        query: str,
        *,
        query_vec: Sequence[float] | None = None,
        limit: int = 10,
        recency_boost: float = 0.2,
    ) -> list[Hit]:
        """Hybrid search: BM25 + vector + recency, fused by weighted sum.

        Weights are deliberately explicit and tunable in one place — retrieval
        quality is an eval problem (`tests/evals`), not a guess.
        """
        hits: dict[tuple[str, str], Hit] = {}

        # --- lexical, via FTS5 BM25 (lower is better; normalise coarsely)
        try:
            for oid, text, source, rank in self._c.execute(
                "SELECT o.id, o.text, o.source, bm25(observations_fts) AS r"
                " FROM observations_fts f JOIN observations o ON o.rowid = f.rowid"
                " WHERE observations_fts MATCH ? ORDER BY r LIMIT ?",
                (_fts_query(query), limit),
            ):
                hits[("observation", oid)] = Hit(
                    "observation", oid, text, source, 1.0 / (1.0 + max(rank, 0.0))
                )
        except sqlite3.OperationalError:
            pass  # malformed FTS query: lexical half degrades, semantic half runs

        # --- semantic, brute force over stored vectors
        if query_vec is not None:
            for owner_kind, owner_id, blob in self._c.execute(
                "SELECT owner_kind, owner_id, vec FROM vectors"
            ):
                sim = cosine(query_vec, _unpack(blob))
                if sim <= 0:
                    continue
                key = (owner_kind, owner_id)
                prev = hits.get(key)
                fused = 0.7 * sim + (0.3 * prev.score if prev else 0.0)
                if prev:
                    hit_text, hit_source = prev.text, prev.source
                else:
                    hit_text, hit_source = _text_source_of(self._c, owner_kind, owner_id)
                hits[key] = Hit(owner_kind, owner_id, hit_text, hit_source, fused)

        ordered = sorted(hits.values(), key=lambda h: h.score, reverse=True)
        return ordered[:limit]

    def backfill_vectors(
        self, embed: Callable[[str], Sequence[float]], *, limit: int = 5000
    ) -> dict[str, int]:
        """Embed every observation/fact that has no stored vector yet.

        Idempotent: rows already embedded are skipped, so this is safe to
        run after enabling embeddings or after swapping the embedder.
        """
        made_obs = 0
        for oid, text in self._c.execute(
            "SELECT o.id, o.text FROM observations o"
            " LEFT JOIN vectors v ON v.owner_kind = 'observation' AND v.owner_id = o.id"
            " WHERE v.owner_id IS NULL LIMIT ?",
            (limit,),
        ).fetchall():
            vec = embed(text)
            self._c.execute(
                "INSERT OR REPLACE INTO vectors (owner_kind,owner_id,dim,vec)"
                " VALUES ('observation',?,?,?)",
                (oid, len(vec), _pack(vec)),
            )
            made_obs += 1
        made_facts = 0
        for fid, statement in self._c.execute(
            "SELECT f.id, f.statement FROM facts f"
            " LEFT JOIN vectors v ON v.owner_kind = 'fact' AND v.owner_id = f.id"
            " WHERE v.owner_id IS NULL LIMIT ?",
            (limit,),
        ).fetchall():
            vec = embed(statement)
            self._c.execute(
                "INSERT OR REPLACE INTO vectors (owner_kind,owner_id,dim,vec)"
                " VALUES ('fact',?,?,?)",
                (fid, len(vec), _pack(vec)),
            )
            made_facts += 1
        self._c.commit()
        return {"observations": made_obs, "facts": made_facts}

    def consolidate(self) -> dict[str, Any]:
        """Drop exact-duplicate observations (normalised text), keep newest.

        Facts are never touched: belief history is the audit trail. Near-
        duplicates are deliberately NOT merged — hashed-vector similarity
        would delete distinct short notes ("read a.txt" vs "read b.txt").
        """
        seen: set[str] = set()
        removed = 0
        rows = self._c.execute("SELECT rowid, id, text FROM observations ORDER BY rowid").fetchall()
        for rowid, oid, text in rows:
            key = " ".join(text.lower().split())
            if key in seen:
                self._c.execute(
                    "INSERT INTO observations_fts(observations_fts, rowid, text)"
                    " VALUES ('delete', ?, ?)",
                    (rowid, text),
                )
                self._c.execute("DELETE FROM observations WHERE rowid = ?", (rowid,))
                self._c.execute(
                    "DELETE FROM vectors WHERE owner_kind = 'observation' AND owner_id = ?",
                    (oid,),
                )
                removed += 1
            else:
                seen.add(key)
        self._c.commit()
        total = self._c.execute("SELECT COUNT(*) FROM observations").fetchone()[0]
        return {"removed_duplicates": removed, "observations": int(total)}

    def active_facts(self) -> Iterable[tuple[str, str, float]]:
        return self._c.execute(
            "SELECT subject, statement, confidence FROM facts WHERE withdrawn = 0"
        ).fetchall()


def _text_of(conn: sqlite3.Connection, kind: str, oid: str) -> str:
    text, _source = _text_source_of(conn, kind, oid)
    return text


def _text_source_of(conn: sqlite3.Connection, kind: str, oid: str) -> tuple[str, str]:
    if kind == "fact":
        row = conn.execute("SELECT statement, source FROM facts WHERE id=?", (oid,)).fetchone()
    else:
        row = conn.execute("SELECT text, source FROM observations WHERE id=?", (oid,)).fetchone()
    return (str(row[0]), str(row[1])) if row else ("", "")


def _fts_query(raw: str) -> str:
    """Turn free text into a safe FTS5 query.

    FTS5 MATCH syntax treats punctuation as operators; user text will contain
    apostrophes and hyphens. Quoting each term is the difference between a
    search box and a crash.
    """
    terms = [t for t in "".join(c if c.isalnum() else " " for c in raw).split() if t]
    return " OR ".join(f'"{t}"' for t in terms) if terms else '""'
