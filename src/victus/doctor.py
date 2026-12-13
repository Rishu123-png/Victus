"""`victus doctor` — one command that answers "why is it broken?"

Every entry is a cheap, deterministic check with a fix hint. Written on day one
because the alternative — debugging a multi-process AI system by guesswork at
month four — is the single biggest avoidable time sink in a project like this.
"""

from __future__ import annotations

import os
import shutil
import time
from dataclasses import dataclass

from .events import ChainIntegrityError, EventStore, open_db
from .runtime import kill_flag_path


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    ok: bool
    detail: str
    fix: str = ""


def run(db_path: str, *, models: dict[str, str] | None = None) -> list[Check]:
    out: list[Check] = []

    # 1. database present and writable
    out.append(_check_db(db_path))

    # 2. WAL enabled (single-writer/many-reader assumption)
    out.append(_check_wal(db_path))

    # 3. audit chain intact — a failure here is a security event
    out.append(_check_chain(db_path))

    # 4. disk space: WAL + media exports fill a 512GB drive faster than expected
    out.append(_check_disk(db_path))

    # 5. clock sanity: naive/aware mixing and skew break lease expiry
    out.append(_check_clock())

    # 6. model catalogue: providers retire ids without warning
    out.append(_check_models(models or {}))

    # 7. kill switch not left engaged from a previous session
    out.append(_check_kill(db_path))

    return out


def _check_db(path: str) -> Check:
    parent = os.path.dirname(os.path.abspath(path)) or "."
    try:
        os.makedirs(parent, exist_ok=True)
        with open_db(path) as c:
            c.execute("SELECT 1")
    except Exception as exc:  # noqa: BLE001 — a doctor check must never crash the doctor
        return Check(
            "database", False, f"{path}: {exc}", "check VICTUS_DB_PATH and directory permissions"
        )
    return Check("database", True, f"{path} reachable")


def _check_wal(path: str) -> Check:
    try:
        with open_db(path) as c:
            mode = c.execute("PRAGMA journal_mode").fetchone()[0]
    except Exception as exc:  # noqa: BLE001 — a doctor check must never crash the doctor
        return Check("wal", False, str(exc), "database unreachable")
    ok = str(mode).lower() == "wal"
    return Check(
        "wal",
        ok,
        f"journal_mode={mode}",
        "" if ok else "open the database via victus.events.open_db",
    )


def _check_chain(path: str) -> Check:
    try:
        with open_db(path) as c:
            EventStore(c).verify_chain()
    except ChainIntegrityError as exc:
        return Check(
            "audit-chain", False, str(exc), "STOP: do not trust local state; restore from backup"
        )
    except Exception as exc:  # noqa: BLE001 — a doctor check must never crash the doctor
        return Check("audit-chain", False, str(exc), "database unreachable")
    return Check("audit-chain", True, "hash chain verifies")


def _check_disk(path: str) -> Check:
    try:
        usage = shutil.disk_usage(os.path.dirname(os.path.abspath(path)) or ".")
    except Exception as exc:  # noqa: BLE001 — a doctor check must never crash the doctor
        return Check("disk", False, str(exc))
    free_gb = usage.free / 1e9
    ok = free_gb > 5.0
    return Check(
        "disk",
        ok,
        f"{free_gb:.1f} GB free",
        "" if ok else "Media Studio needs headroom; prune exports/cache",
    )


def _check_clock() -> Check:
    aware = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    parse_ok = True
    try:
        time.strptime(aware, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        parse_ok = False
    ts = time.time()
    sane = parse_ok and aware.endswith("Z") and ts > 1_577_836_800  # 2020-01-01
    return Check(
        "clock",
        sane,
        f"utc={aware} (format check only; skew not verified offline)",
        "" if sane else "ensure system clock is set and timestamps are UTC ISO-8601",
    )


def _check_models(models: dict[str, str]) -> Check:
    if not models:
        return Check("models", True, "no external models configured (offline core)")
    retired = {
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "qwen/qwen3.6-27b",
        "meta-llama/llama-4-maverick-17b-128e-instruct",
    }
    bad = [m for m in models.values() if m in retired]
    if bad:
        return Check(
            "models",
            False,
            f"retired ids configured: {', '.join(bad)}",
            "update config/models.toml — these return errors at the provider",
        )
    return Check("models", True, f"{len(models)} profiles configured")


def _check_kill(path: str) -> Check:
    flag = kill_flag_path(path)
    if os.path.exists(flag):
        return Check(
            "kill-switch",
            False,
            "global stop control is ENGAGED",
            "run: victus resume  (or delete the KILL file)",
        )
    return Check("kill-switch", True, "not engaged")


def format_report(checks: list[Check]) -> str:
    lines = ["VICTUS doctor", "=" * 60]
    for c in checks:
        lines.append(f"[{'ok ' if c.ok else 'FAIL'}] {c.name:<14} {c.detail}")
        if not c.ok and c.fix:
            lines.append(f"        → {c.fix}")
    failing = sum(1 for c in checks if not c.ok)
    lines.append("=" * 60)
    lines.append("all checks passed" if not failing else f"{failing} check(s) failed")
    return "\n".join(lines)
