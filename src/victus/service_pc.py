"""PC-care section: reminders, morning brief, MCP listing, security scan."""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

from . import (
    mcp,
    reminders,
    system_info,
    webtools,
)
from .service_base import ServiceBase


def _load_mcp_configs(db_path: str) -> list[dict[str, Any]]:
    path = os.path.join(os.path.dirname(db_path) or ".", "mcp_servers.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        items = data.get("servers") if isinstance(data, dict) else data
        return [s for s in (items or []) if isinstance(s, dict) and s.get("command")]
    except Exception:
        return []


class PcMixin(ServiceBase):
    def _reminder_store(self) -> reminders.ReminderStore:
        base = os.path.dirname(self.db_path) or "."
        return reminders.ReminderStore(os.path.join(base, "reminders.json"))

    def set_reminder(self, text: str, delay_seconds: Any = None) -> dict[str, Any]:
        raw = str(text or "").strip()
        if not raw:
            return {"ok": False, "error": "reminder text khali hai"}
        delay: int | None
        if delay_seconds is None:
            delay = reminders.parse_delay_seconds(raw)
            clean = reminders.extract_reminder_text(raw)
        else:
            try:
                delay = int(delay_seconds)
            except Exception:
                delay = None
            clean = raw
        r = self._reminder_store().add(clean, delay_seconds=delay)
        return {"ok": True, "reminder": r}

    def list_reminders(self) -> dict[str, Any]:
        return {"ok": True, "reminders": self._reminder_store().list_pending()}

    def cancel_reminder(self, rid: str) -> dict[str, Any]:
        ok = self._reminder_store().cancel(str(rid or ""))
        return {"ok": True, "cancelled": ok}

    def morning_brief(self) -> dict[str, Any]:
        """OpenUltron 'Your day' jaisa brief: date/time + reminders + PC + headlines."""
        from datetime import datetime

        now_dt = datetime.now()
        brief: dict[str, Any] = {
            "date": now_dt.strftime("%A, %d %B %Y"),
            "time": now_dt.strftime("%I:%M %p"),
            "reminders": [],
            "news": [],
        }
        lines = [f"Good morning boss! Aaj {brief['date']} hai, time {brief['time']}."]
        try:
            pending = self._reminder_store().list_pending()
        except Exception:
            pending = []
        brief["reminders"] = pending
        if pending:
            lines.append(f"Tumhare {len(pending)} pending reminders hain:")
            for r in pending[:5]:
                lines.append(f"- {r.get('due_at')} — {r.get('text')}")
        else:
            lines.append("Koi pending reminder nahi hai.")
        try:
            info = system_info.gather_system_info(self.workspace_root)
            brief["system_summary"] = info.get("summary")
            if info.get("summary"):
                lines.append("")
                lines.append(info["summary"])
        except Exception:
            pass
        try:
            res = webtools.search_web("today top news headlines", max_results=3, timeout=8)
            items = res.get("results") or []
            brief["news"] = [
                {"title": r.get("title"), "url": r.get("url")}
                for r in items[:3]
                if isinstance(r, dict) and len(str(r.get("title") or "").strip()) >= 8
            ]
            if brief["news"]:
                lines.append("")
                lines.append("Aaj ki headlines:")
                for r in brief["news"]:
                    lines.append(f"- {r.get('title')}")
        except Exception:
            brief["news"] = []
        return {"reply": "\n".join(lines), "mode": "morning_brief", "brief": brief}

    def _recent_workspace_files(self, *, limit: int = 5) -> list[dict[str, Any]]:
        root = self.workspace_root or os.getcwd()
        skip = {"data", ".git", "__pycache__", ".venv", "venv", "node_modules"}
        found: list[tuple[float, str]] = []
        try:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in skip and not d.startswith(".")]
                for fn in filenames:
                    if fn.startswith("."):
                        continue
                    full = os.path.join(dirpath, fn)
                    try:
                        rel = os.path.relpath(full, root).replace(os.sep, "/")
                        found.append((os.path.getmtime(full), rel))
                    except OSError:
                        pass
        except Exception:
            return []
        found.sort(reverse=True)
        return [{"name": name, "mtime": int(ts)} for ts, name in found[:limit]]

    def proactive_brief(self) -> dict[str, Any]:
        """Supervised proactive brief (Phase 9): sirf padhta hai, kuch execute
        nahi karta. Signals — due reminders, approval-pending/failed tasks,
        resource notes (battery/RAM/disk), recent project files. Suggestions
        advisory hain; har action user ke control me rehta hai."""
        from datetime import datetime

        now_ts = time.time()
        signals: dict[str, Any] = {}
        suggestions: list[dict[str, str]] = []

        # 1) Due reminders (peek — fired mark karna alag explicit endpoint hai)
        try:
            pending = self._reminder_store().list_pending()
        except Exception:
            pending = []
        due = [r for r in pending if int(r.get("due_ts") or 0) <= now_ts]
        upcoming = [r for r in pending if int(r.get("due_ts") or 0) > now_ts]
        signals["due_reminders"] = [
            {"id": r.get("id"), "text": r.get("text"), "due_at": r.get("due_at")} for r in due
        ]
        signals["upcoming_reminders"] = len(upcoming)
        for r in due[:5]:
            suggestions.append(
                {
                    "kind": "reminder_due",
                    "text": f"Reminder due hai: {r.get('text')}",
                    "hint": "POST /reminders/fire se fired mark karke announce karo.",
                }
            )

        # 2) Tasks awaiting approval / failed (user control yahi hai)
        try:
            all_tasks = self.list_tasks()
        except Exception:
            all_tasks = []
        awaiting = [t for t in all_tasks if t.get("status") == "awaiting_approval"]
        failed = [t for t in all_tasks if t.get("status") == "failed"]
        signals["awaiting_approval"] = [
            {"task_id": t.get("task_id"), "instruction": t.get("instruction")} for t in awaiting[:5]
        ]
        signals["failed_tasks"] = len(failed)
        for t in awaiting[:3]:
            suggestions.append(
                {
                    "kind": "approval_pending",
                    "text": (
                        f"Task approval ka wait kar raha hai: "
                        f"{str(t.get('instruction') or '')[:80]}"
                    ),
                    "hint": f"Task {t.get('task_id')} dashboard/chat se approve ya reject karo.",
                }
            )
        if failed:
            suggestions.append(
                {
                    "kind": "failed_tasks",
                    "text": f"{len(failed)} failed task(s) pade hain.",
                    "hint": "Dashboard me failed task kholo — repair proposal wahan se milega.",
                }
            )

        # 3) Resource-aware notes (read-only, kabhi auto-action nahi)
        try:
            info = system_info.gather_system_info(self.workspace_root)
        except Exception:
            info = {}
        battery = info.get("battery") or {}
        if (
            battery.get("percent") is not None
            and int(battery["percent"]) < 20
            and not battery.get("plugged_in")
        ):
            suggestions.append(
                {
                    "kind": "battery_low",
                    "text": f"Battery {battery['percent']}% hai — heavy kaam se pehle plug in karo.",
                    "hint": "Settings/power me charging lagao.",
                }
            )
        mem = info.get("memory_mb") or {}
        total_mb = float(mem.get("total_mb") or 0)
        used_mb = float(mem.get("used_mb") or 0)
        if total_mb > 0 and used_mb / total_mb > 0.9:
            suggestions.append(
                {
                    "kind": "ram_high",
                    "text": "RAM 90%+ used hai — heavy app/process band karne par socho.",
                    "hint": "PC status me top processes dekho.",
                }
            )
        disk = info.get("disk") or {}
        d_total = float(disk.get("total_mb") or 0)
        d_free = float(disk.get("free_mb") or 0)
        if d_total > 0 and d_free / d_total < 0.1:
            suggestions.append(
                {
                    "kind": "disk_low",
                    "text": "Disk space 10% se kam bacha hai — Victus auto-delete nahi karta, khud cleanup plan karo.",
                    "hint": "Temp/junk report PC status me milta hai.",
                }
            )

        # 4) Project monitoring (lite): workspace me haal me badli files
        recent_files = self._recent_workspace_files(limit=5)
        signals["recent_files"] = recent_files
        if recent_files:
            names = ", ".join(f["name"] for f in recent_files[:3])
            suggestions.append(
                {
                    "kind": "project_activity",
                    "text": f"Workspace me haal me badle: {names}",
                    "hint": "Pending kaam hai to bolo — plan banega, approval tumhara.",
                }
            )

        return {
            "ok": True,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "signals": signals,
            "suggestions": suggestions,
        }

    def fire_due_reminders(self) -> dict[str, Any]:
        """Due reminders ko fired mark karke announce-list return karo.
        Ye explicit user-triggered endpoint hai — proactive_brief sirf peek karta hai."""
        try:
            fired = self._reminder_store().pop_due()
        except Exception as e:
            return {"ok": False, "error": str(e), "fired": []}
        return {
            "ok": True,
            "fired": [
                {"id": r.get("id"), "text": r.get("text"), "due_at": r.get("due_at")} for r in fired
            ],
        }

    def mcp_server_configs(self) -> list[dict[str, Any]]:
        return _load_mcp_configs(self.db_path)

    def mcp_list_tools(self) -> dict[str, Any]:
        """Configured MCP servers ke tools list karo (read-only, spawn karke)."""
        out: list[dict[str, Any]] = []
        for cfg in self.mcp_server_configs():
            name = str(cfg.get("name") or "server")
            try:
                with mcp.McpStdioClient(
                    list(cfg.get("command") or []),
                    cwd=str(cfg.get("cwd") or self.workspace_root or "."),
                ) as client:
                    tools = client.list_tools()
                out.append({"name": name, "ok": True, "tools": tools})
            except Exception as e:
                out.append({"name": name, "ok": False, "error": str(e)[:300], "tools": []})
        return {"ok": True, "servers": out}

    def security_scan(self, *, limit: int = 50) -> dict[str, Any]:
        # Defensive local scan for obvious secret-like patterns in workspace text files.

        root = self.workspace_root or os.getcwd()
        patterns = [
            ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
            ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
            ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b")),
            (
                "generic_secret",
                re.compile(r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][^'\"]{6,}"),
            ),
        ]
        findings = []
        scanned = 0
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [
                d
                for d in dirnames
                if d
                not in {
                    ".git",
                    "node_modules",
                    "__pycache__",
                    ".venv",
                    "venv",
                    "dist",
                    "build",
                    ".next",
                    ".cache",
                }
            ]
            for fn in filenames:
                p = os.path.join(dirpath, fn)
                rel = os.path.relpath(p, root).replace("\\", "/")
                try:
                    if os.path.getsize(p) > 300_000:
                        continue
                    with open(p, "r", encoding="utf-8", errors="ignore") as f:
                        data = f.read()
                except Exception:
                    continue
                scanned += 1
                for name, rx in patterns:
                    m = rx.search(data)
                    if m:
                        line = data[: m.start()].count("\n") + 1
                        findings.append({"type": name, "file": rel, "line": line})
                        if len(findings) >= limit:
                            return {
                                "ok": True,
                                "scanned_files": scanned,
                                "findings": findings,
                                "truncated": True,
                            }
        return {"ok": True, "scanned_files": scanned, "findings": findings, "truncated": False}
