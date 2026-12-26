"""Reminders/timers (OpenUltron-style instant commands): local JSON store.

Koi network nahi, koi account nahi. User "remind me in 10 minutes to ..."
bole to yahan save hota hai; service chat/planner/API isko use karte hain.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from typing import Any


def _iso(ts: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


_UNIT_SECONDS = {
    "second": 1,
    "seconds": 1,
    "sec": 1,
    "secs": 1,
    "minute": 60,
    "minutes": 60,
    "min": 60,
    "mins": 60,
    "hour": 3600,
    "hours": 3600,
    "hr": 3600,
    "hrs": 3600,
}
_DELAY_RE = re.compile(r"(\d+)\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b", re.IGNORECASE)
_DELAY_TAIL_RE = re.compile(
    r"^\s*in\s+\d+\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b", re.IGNORECASE
)


def parse_delay_seconds(text: str) -> int | None:
    """'in 10 minutes' / 'in 2 hours' / '30 seconds' -> seconds, else None."""
    t = text or ""
    m = _DELAY_RE.search(t)
    if m:
        unit = (
            m.group(2).lower().rstrip("s")
            if not m.group(2).lower().endswith("ss")
            else m.group(2).lower()
        )
        key = m.group(2).lower()
        if key not in _UNIT_SECONDS and unit in _UNIT_SECONDS:
            key = unit
        return int(m.group(1)) * _UNIT_SECONDS.get(key, 60)
    low = t.lower()
    if "half an hour" in low or "aadha ghanta" in low:
        return 1800
    if "ek ghanta" in low or "an hour" in low:
        return 3600
    return None


def extract_reminder_text(text: str) -> str:
    """'remind me in 10 minutes to call mom' -> 'call mom'."""
    t = (text or "").strip()
    t = re.sub(r"^\s*(victus\s*,?\s*)?remind\s+me\b", "", t, flags=re.IGNORECASE)
    t = _DELAY_TAIL_RE.sub("", t)
    t = re.sub(r"^\s*to\b", "", t, flags=re.IGNORECASE)
    t = re.sub(r"^\s*(mujhe\s+)?yaad\s+(dila|dilana|karna)\b", "", t, flags=re.IGNORECASE)
    t = _DELAY_TAIL_RE.sub("", t)
    t = re.sub(r"^\s*to\b", "", t, flags=re.IGNORECASE)
    t = re.sub(r"^[,:\-\s]+", "", t)
    return t.strip() or (text or "").strip()


def is_reminder_intent(text: str) -> bool:
    low = (text or "").lower()
    return ("remind" in low) or ("yaad dila" in low) or ("yaad karna" in low)


class ReminderStore:
    """JSON-backed pending reminders (local runtime state, like voice store)."""

    def __init__(self, path: str) -> None:
        self.path = path

    def _load(self) -> list[dict[str, Any]]:
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self, items: list[dict[str, Any]]) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(items, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def add(
        self,
        text: str,
        *,
        delay_seconds: int | None = None,
        due_at_ts: float | None = None,
        now_ts: float | None = None,
    ) -> dict[str, Any]:
        now = time.time() if now_ts is None else now_ts
        due = due_at_ts if due_at_ts is not None else now + (delay_seconds or 0)
        item = {
            "id": uuid.uuid4().hex[:12],
            "text": str(text or "").strip(),
            "created_at": _iso(now),
            "due_at": _iso(due),
            "due_ts": int(due),
            "fired": False,
            "cancelled": False,
        }
        items = self._load()
        items.append(item)
        self._save(items)
        return item

    def list_pending(self, now_ts: float | None = None) -> list[dict[str, Any]]:
        items = [i for i in self._load() if not i.get("fired") and not i.get("cancelled")]
        return sorted(items, key=lambda i: i.get("due_ts", 0))

    def cancel(self, rid: str) -> bool:
        items = self._load()
        changed = False
        for i in items:
            if i.get("id") == rid and not i.get("cancelled"):
                i["cancelled"] = True
                changed = True
        if changed:
            self._save(items)
        return changed

    def pop_due(self, now_ts: float | None = None) -> list[dict[str, Any]]:
        now = time.time() if now_ts is None else now_ts
        items = self._load()
        due: list[dict[str, Any]] = []
        changed = False
        for i in items:
            if not i.get("fired") and not i.get("cancelled") and i.get("due_ts", 0) <= now:
                i["fired"] = True
                due.append(i)
                changed = True
        if changed:
            self._save(items)
        return due
