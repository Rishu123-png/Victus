"""Minimal local HTTP server for checking Victus (stdlib only)."""

from __future__ import annotations

import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import agents as agents_mod
from . import doctor as doctor_mod
from .runtime import engage_kill, release_kill
from .service import VictusService


def _api_token() -> str:
    return os.environ.get("VICTUS_API_TOKEN", "").strip()


def _is_loopback(hostname: str) -> bool:
    h = (hostname or "").strip().lower()
    return h in {"localhost", "::1"} or h.startswith("127.")


def _allowed_cors_origin(handler: BaseHTTPRequestHandler) -> str:
    """Echo back only loopback origins or same-host origins (no more '*')."""
    origin = (handler.headers.get("Origin") or "").strip()
    if not origin:
        return ""
    try:
        parsed = urlparse(origin)
    except Exception:
        return ""
    host = (parsed.hostname or "").lower()
    req_host = (handler.headers.get("Host") or "").strip()
    if _is_loopback(host) or origin.rstrip("/") in (f"http://{req_host}", f"https://{req_host}"):
        return origin
    return ""


def _json(handler: BaseHTTPRequestHandler, status: int, payload: object) -> None:
    body = json.dumps(payload, indent=2).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    _origin = _allowed_cors_origin(handler)
    if _origin:
        handler.send_header("Access-Control-Allow-Origin", _origin)
        handler.send_header("Vary", "Origin")
    handler.send_header(
        "Access-Control-Allow-Headers", "Content-Type, X-Victus-Token, Authorization"
    )
    handler.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
    handler.end_headers()
    handler.wfile.write(body)


def _html(handler: BaseHTTPRequestHandler, status: int, body: str) -> None:
    data = body.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


class Handler(BaseHTTPRequestHandler):
    svc: VictusService
    started_at: str = ""

    def log_message(self, fmt: str, *args: object) -> None:  # quieter
        return

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b"{}"
        data: dict[str, Any] = json.loads(raw.decode("utf-8") or "{}")
        return data

    def _authorized(self, path: str) -> bool:
        token = _api_token()
        if not token:
            return True
        if path in {"/", "/health"}:
            return True
        provided = (self.headers.get("X-Victus-Token") or "").strip()
        authz = (self.headers.get("Authorization") or "").strip()
        if authz.lower().startswith("bearer "):
            provided = authz[7:].strip()
        return bool(provided) and hmac.compare_digest(provided, token)

    def do_OPTIONS(self) -> None:
        _json(self, 200, {"ok": True})

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        if not self._authorized(parsed.path):
            return _json(
                self,
                401,
                {
                    "ok": False,
                    "error": "unauthorized: VICTUS_API_TOKEN required (header X-Victus-Token)",
                },
            )
        try:
            if parsed.path == "/":
                from pathlib import Path

                dash = Path(__file__).with_name("dashboard.html")
                if dash.exists():
                    return _html(self, 200, dash.read_text(encoding="utf-8"))
                return _json(self, 200, {"service": "victus", "status": "running"})
            if parsed.path == "/health":
                return _json(self, 200, {"ok": True, "service": "victus"})
            if parsed.path == "/status":
                tasks = self.svc.list_tasks()
                active = [
                    t for t in tasks if t.get("status") not in ("completed", "failed", "cancelled")
                ]
                mem_count = 0
                try:
                    conn = self.svc.connect()
                    from .memory import Memory

                    Memory(conn)
                    row = conn.execute("SELECT COUNT(*) FROM observations").fetchone()
                    mem_count = int(row[0]) if row else 0
                except Exception:
                    mem_count = 0
                brain = {}
                try:
                    bs = self.svc.brain_status()
                    brain = {
                        "enabled": bs.get("enabled"),
                        "gateway_ready": bs.get("gateway_ready"),
                        "model": bs.get("model"),
                        "provider": bs.get("provider"),
                        "planner_mode": bs.get("planner_mode"),
                    }
                except Exception:
                    brain = {}
                return _json(
                    self,
                    200,
                    {
                        "ok": True,
                        "service": "victus",
                        "name": "Victus",
                        "mode": "local-first",
                        "started_at": Handler.started_at,
                        "workspace_root": str(self.svc.workspace_root or os.getcwd()),
                        "agents": agents_mod.list_agents(),
                        "tasks_total": len(tasks),
                        "tasks_active": len(active),
                        "memory_observations": mem_count,
                        "brain": brain,
                        "capabilities": [
                            "chat_discuss",
                            "plan_execute",
                            "workspace_read_write_patch",
                            "command_run_allowlisted",
                            "web_research_fetch",
                            "memory_profile",
                            "approval_lease",
                            "kill_switch",
                            "audit_log",
                            "repair_rerun",
                            "self_heal",
                            "orchestrate",
                            "approve_continue",
                            "app_control",
                            "screen_control",
                            "whatsapp_draft",
                            "online_search",
                            "multi_task_queue",
                            "defensive_security_scan",
                            "education_support",
                            "software_engineering",
                            "voice_dictation_agent",
                            "voice_cleanup",
                            "voice_edit_mode",
                            "custom_vocabulary",
                            "voice_routing_macros",
                        ],
                    },
                )
            if parsed.path == "/doctor":
                checks = doctor_mod.run(self.svc.db_path)
                return _json(
                    self,
                    200,
                    {
                        "ok": all(c.ok for c in checks),
                        "checks": [
                            {"name": c.name, "ok": c.ok, "detail": c.detail, "fix": c.fix}
                            for c in checks
                        ],
                    },
                )
            if parsed.path == "/tasks":
                return _json(self, 200, {"tasks": self.svc.list_tasks()})
            if parsed.path == "/agents":
                return _json(self, 200, {"agents": agents_mod.list_agents()})
            if parsed.path == "/voice":
                return _json(
                    self, 200, {"ok": True, "agent": "voice", "config": self.svc.voice_config()}
                )
            if parsed.path == "/voice/config":
                return _json(self, 200, self.svc.voice_config())
            if parsed.path == "/voice/history":
                q = parse_qs(parsed.query)
                limit = int((q.get("limit") or ["20"])[0])
                return _json(
                    self, 200, {"ok": True, "history": self.svc.list_voice_history(limit=limit)}
                )
            if parsed.path == "/proactive":
                return _json(self, 200, self.svc.proactive_brief())
            if parsed.path == "/skills":
                return _json(self, 200, self.svc.skills_status())
            if parsed.path == "/memory":
                q_text = (parse_qs(parsed.query).get("q") or [""])[0]
                return _json(self, 200, {"items": self.svc.recent_memory(q_text, limit=12)})
            if parsed.path == "/chat_history":
                conn = self.svc.connect()
                try:
                    from .memory import Memory

                    Memory(conn)  # ensure schema
                    rows = conn.execute(
                        "SELECT kind,text,source,at,task_id FROM observations WHERE kind IN ('chat_user','chat_assistant') ORDER BY rowid DESC LIMIT 30"
                    ).fetchall()
                except Exception:
                    rows = []
                items = [
                    {"kind": r[0], "text": r[1], "source": r[2], "at": r[3], "task_id": r[4]}
                    for r in reversed(rows)
                ]
                return _json(self, 200, {"items": items})
            if parsed.path == "/profile":
                return _json(self, 200, {"profile": self.svc.get_profile()})
            if parsed.path == "/manifest.webmanifest":
                from pathlib import Path

                p = Path(__file__).with_name("manifest.webmanifest")
                body = p.read_text(encoding="utf-8") if p.exists() else "{}"
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/manifest+json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if parsed.path == "/sw.js":
                from pathlib import Path

                p = Path(__file__).with_name("sw.js")
                body = p.read_text(encoding="utf-8") if p.exists() else ""
                data = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if parsed.path == "/assets/mindspace.jpg":
                from pathlib import Path

                p = Path(__file__).parent / "assets" / "mindspace.jpg"
                data = p.read_bytes() if p.exists() else b""
                self.send_response(200 if data else 404)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "public, max-age=86400")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if parsed.path == "/kill_status":
                from .runtime import is_killed

                return _json(self, 200, {"killed": is_killed(self.svc.db_path)})
            if parsed.path == "/models/status":
                return _json(self, 200, self.svc.models_status())
            if parsed.path == "/brain/detect":
                return _json(self, 200, self.svc.brain_detect())
            if parsed.path == "/brain/learning":
                return _json(self, 200, self.svc.brain_learning_report())
            if parsed.path == "/brain/self":
                return _json(self, 200, self.svc.self_brain_status())
            if parsed.path == "/knowledge":
                return _json(self, 200, self.svc.knowledge_report())
            if parsed.path == "/knowledge/search":
                _qs = parse_qs(parsed.query)
                _lv_list = _qs.get("level")
                _lv = _lv_list[0] if _lv_list else None
                return _json(
                    self,
                    200,
                    {"results": self.svc.knowledge_search((_qs.get("q") or [""])[0], level=_lv)},
                )
            if parsed.path == "/brain/training-data":
                return _json(self, 200, {"examples": self.svc.brain_training_data()})
            if parsed.path == "/agents/status":
                return _json(self, 200, self.svc.agents_status())
            if parsed.path == "/reminders":
                return _json(self, 200, self.svc.list_reminders())
            if parsed.path == "/mcp/tools":
                return _json(self, 200, self.svc.mcp_list_tools())
            if parsed.path in ("/brain", "/brain/config"):
                return _json(self, 200, self.svc.brain_status())
            if len(parts) == 2 and parts[0] == "tasks":
                st = self.svc.task_state(parts[1])
                store = self.svc.store()
                evs = store.read(task_id=parts[1])
                agent = None
                for ev in evs:
                    if ev.type == "task.created":
                        agent = ev.payload.get("agent")
                        break
                return _json(
                    self,
                    200,
                    {
                        "task": {
                            "task_id": st.task_id,
                            "status": st.status.value,
                            "instruction": st.instruction,
                            "agent": agent,
                            "steps": [
                                {
                                    "id": s.id,
                                    "capability": s.capability,
                                    "resource": s.resource,
                                    "depends_on": list(s.depends_on),
                                }
                                for s in st.steps
                            ],
                            "completed": sorted(st.completed),
                            "failed": sorted(st.failed),
                            "awaiting": sorted(st.awaiting),
                            "error": st.error,
                        }
                    },
                )
            if len(parts) == 2 and parts[0] == "events":
                store = self.svc.store()
                return _json(
                    self, 200, {"events": [e.to_json() for e in store.read(task_id=parts[1])]}
                )
            if len(parts) == 2 and parts[0] == "approvals":
                store = self.svc.store()
                evs = store.read(task_id=parts[1])
                reqs = [e.to_json() for e in evs if e.type == "approval.requested"]
                grants = {e.payload.get("step_id") for e in evs if e.type == "approval.granted"}
                pending = [r for r in reqs if r["payload"].get("step_id") not in grants]
                return _json(self, 200, {"pending": pending})
            return _json(self, 404, {"error": "not found"})
        except Exception as exc:
            return _json(self, 500, {"error": str(exc)})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if not self._authorized(parsed.path):
            return _json(
                self,
                401,
                {
                    "ok": False,
                    "error": "unauthorized: VICTUS_API_TOKEN required (header X-Victus-Token)",
                },
            )
        try:
            body = self._read_json()
        except Exception:
            return _json(self, 400, {"error": "invalid json"})
        try:
            if parsed.path == "/reminders/fire":
                return _json(self, 200, self.svc.fire_due_reminders())
            if parsed.path == "/memory/backfill":
                return _json(self, 200, self.svc.memory_backfill())
            if parsed.path == "/memory/consolidate":
                return _json(self, 200, self.svc.memory_consolidate())
            if parsed.path == "/skills/enabled":
                return _json(
                    self,
                    200,
                    self.svc.set_skill_enabled(
                        str(body.get("name", "")), bool(body.get("enabled", True))
                    ),
                )
            if parsed.path == "/plan":
                return _json(self, 200, self.svc.make_plan(str(body.get("instruction", ""))))
            if parsed.path == "/plan_many":
                instructions = body.get("instructions") or []
                if isinstance(instructions, str):
                    instructions = [x.strip() for x in instructions.splitlines() if x.strip()]
                return _json(self, 200, self.svc.make_plans(list(instructions)))
            if parsed.path == "/write_plan":
                p = str(body.get("path", "")).strip()
                content = str(body.get("content", ""))
                instruction = f"write {p} :: {content}"
                return _json(self, 200, self.svc.make_plan(instruction))
            if parsed.path == "/patch_plan":
                p = str(body.get("path", "")).strip()
                old_text = str(body.get("old", ""))
                new_text = str(body.get("new", ""))
                instruction = f"patch {p} :: {old_text}==>{new_text}"
                # Build a structured plan directly for reliability (multiline-safe)
                store = self.svc.store()
                from . import agents as _agents
                from . import planner as _planner
                from .executor import new_id, now

                task_id = new_id("task")
                agent = _agents.get_agent("coding")
                store.append(
                    id=new_id("ev"),
                    type="task.created",
                    at=now(),
                    actor="ui",
                    task_id=task_id,
                    payload={"instruction": instruction, "origin": "ui", "agent": agent.name},
                )
                steps = [
                    {
                        "id": "s1",
                        "capability": "workspace.patch",
                        "resource": f"workspace:{p}",
                        "input": {"path": p, "old": old_text, "new": new_text},
                        "depends_on": [],
                        "idempotent": False,
                    }
                ]
                _planner.validate_plan(
                    {"steps": steps}, allowed_capabilities=set(agent.capabilities)
                )
                store.append(
                    id=new_id("ev"),
                    type="plan.proposed",
                    at=now(),
                    actor="planner",
                    task_id=task_id,
                    payload={"steps": steps, "source": "ui", "model": None, "agent": agent.name},
                )
                return _json(
                    self,
                    200,
                    {
                        "task_id": task_id,
                        "instruction": instruction,
                        "steps": steps,
                        "source": "ui",
                        "model": None,
                        "agent": {"name": agent.name, "title": agent.title},
                    },
                )
            if parsed.path == "/app_action_plan":
                from . import agents as _agents
                from . import app_control as _app_control
                from . import planner as _planner
                from .executor import new_id, now

                action = str(body.get("action") or "")
                args = body.get("args") if isinstance(body.get("args"), dict) else {}
                spec = _app_control.validate_action(action, args)
                instruction = f"app {spec['action']} {json.dumps(spec['args'], ensure_ascii=False)}"
                store = self.svc.store()
                task_id = new_id("task")
                agent = _agents.get_agent("app")
                store.append(
                    id=new_id("ev"),
                    type="task.created",
                    at=now(),
                    actor="ui",
                    task_id=task_id,
                    payload={"instruction": instruction, "origin": "ui", "agent": agent.name},
                )
                steps = [
                    {
                        "id": "s1",
                        "capability": "app.action",
                        "resource": f"app:{spec['action']}",
                        "input": {"action": spec["action"], "args": spec["args"]},
                        "depends_on": [],
                        "idempotent": False,
                    }
                ]
                _planner.validate_plan(
                    {"steps": steps}, allowed_capabilities=set(agent.capabilities)
                )
                store.append(
                    id=new_id("ev"),
                    type="plan.proposed",
                    at=now(),
                    actor="planner",
                    task_id=task_id,
                    payload={"steps": steps, "source": "ui", "model": None, "agent": agent.name},
                )
                return _json(
                    self,
                    200,
                    {
                        "task_id": task_id,
                        "instruction": instruction,
                        "steps": steps,
                        "source": "ui",
                        "model": None,
                        "agent": {"name": agent.name, "title": agent.title},
                        "spec": spec,
                    },
                )
            if parsed.path == "/whatsapp_draft_plan":
                from . import agents as _agents
                from . import app_control as _app_control
                from . import planner as _planner
                from .executor import new_id, now

                contact = str(body.get("contact") or body.get("title") or "WhatsApp").strip()[:200]
                message = str(body.get("message") or body.get("text") or "")
                if not message.strip():
                    return _json(self, 400, {"error": "message is required"})
                # Validate individual actions
                _app_control.validate_action("open_app", {"app": "whatsapp"})
                _app_control.validate_action("focus_window", {"title": contact})
                _app_control.validate_action("type_text", {"title": contact, "text": message})
                instruction = f"WhatsApp draft to {contact}: {message[:60]}"
                store = self.svc.store()
                task_id = new_id("task")
                agent = _agents.get_agent("app")
                store.append(
                    id=new_id("ev"),
                    type="task.created",
                    at=now(),
                    actor="ui",
                    task_id=task_id,
                    payload={
                        "instruction": instruction,
                        "origin": "ui",
                        "agent": agent.name,
                        "kind": "whatsapp_draft",
                    },
                )
                steps = [
                    {
                        "id": "s1",
                        "capability": "app.action",
                        "resource": "app:whatsapp",
                        "input": {"action": "open_app", "args": {"app": "whatsapp"}},
                        "depends_on": [],
                        "idempotent": False,
                    },
                    {
                        "id": "s2",
                        "capability": "app.action",
                        "resource": "app:desktop",
                        "input": {"action": "focus_window", "args": {"title": contact}},
                        "depends_on": ["s1"],
                        "idempotent": False,
                    },
                    {
                        "id": "s3",
                        "capability": "app.action",
                        "resource": "app:desktop",
                        "input": {
                            "action": "type_text",
                            "args": {"title": contact, "text": message},
                        },
                        "depends_on": ["s2"],
                        "idempotent": False,
                    },
                ]
                _planner.validate_plan(
                    {"steps": steps}, allowed_capabilities=set(agent.capabilities)
                )
                store.append(
                    id=new_id("ev"),
                    type="plan.proposed",
                    at=now(),
                    actor="planner",
                    task_id=task_id,
                    payload={
                        "steps": steps,
                        "source": "ui",
                        "model": None,
                        "agent": agent.name,
                        "kind": "whatsapp_draft",
                    },
                )
                return _json(
                    self,
                    200,
                    {
                        "task_id": task_id,
                        "instruction": instruction,
                        "steps": steps,
                        "source": "ui",
                        "model": None,
                        "agent": {"name": agent.name, "title": agent.title},
                        "note": "Draft only. No auto-send. Each step requires approval.",
                    },
                )
            if parsed.path == "/repair_plan":
                extra = body.get("context") if isinstance(body.get("context"), dict) else None
                return _json(
                    self, 200, self.svc.make_repair_plan(str(body["task_id"]), extra=extra)
                )
            if parsed.path == "/rerun_plan":
                return _json(self, 200, self.svc.make_rerun_plan(str(body["task_id"])))
            if parsed.path == "/patch_proposal_plan":
                extra = body.get("context") if isinstance(body.get("context"), dict) else None
                return _json(
                    self, 200, self.svc.make_patch_proposal_plan(str(body["task_id"]), extra=extra)
                )
            if parsed.path == "/test_plan":
                cmd = body.get("command")
                return _json(self, 200, self.svc.make_test_plan(str(cmd) if cmd else None))
            if parsed.path == "/chat":
                msg = str(body.get("message") or body.get("text") or "")
                _chat_tid = body.get("task_id")
                return _json(
                    self, 200, self.svc.chat(msg, task_id=str(_chat_tid) if _chat_tid else None)
                )
            if parsed.path == "/mission":
                instruction = str(body.get("instruction") or body.get("message") or "")
                return _json(
                    self,
                    200,
                    self.svc.mission(instruction, auto_repair=bool(body.get("auto_repair", True))),
                )
            if parsed.path == "/self_heal":
                _tid = body.get("task_id")
                _cmd = body.get("command")
                return _json(
                    self,
                    200,
                    self.svc.self_heal(
                        task_id=str(_tid) if _tid else None,
                        command=str(_cmd) if _cmd else None,
                    ),
                )
            if parsed.path == "/orchestrate":
                instruction = str(body.get("instruction") or body.get("message") or "")
                limit = int(body.get("limit", 3))
                return _json(self, 200, self.svc.orchestrate(instruction, limit=limit))
            if parsed.path == "/profile":
                _prof = body.get("profile")
                patch: dict[str, Any] = _prof if isinstance(_prof, dict) else body
                return _json(self, 200, {"profile": self.svc.update_profile(patch)})
            if parsed.path in ("/brain/config", "/brain"):
                brain_patch = body.get("brain") if isinstance(body.get("brain"), dict) else body
                if isinstance(brain_patch, dict):
                    self.svc.save_brain_config(brain_patch)
                return _json(self, 200, self.svc.brain_status())
            if parsed.path == "/reminders":
                return _json(
                    self,
                    200,
                    self.svc.set_reminder(str(body.get("text") or ""), body.get("delay_seconds")),
                )
            if parsed.path == "/reminders/cancel":
                return _json(self, 200, self.svc.cancel_reminder(str(body.get("id") or "")))
            if parsed.path == "/brain/test":
                prompt = str(body.get("prompt") or "Reply with exactly: VICTUS_OK")
                return _json(self, 200, self.svc.test_brain(prompt))
            if parsed.path == "/brain/reflect":
                return _json(self, 200, self.svc.brain_reflect())
            if parsed.path == "/brain/apply":
                return _json(
                    self,
                    200,
                    self.svc.brain_apply(str(body.get("proposal_id") or body.get("id") or "")),
                )
            if parsed.path == "/brain/build":
                return _json(self, 200, self.svc.build_self_brain(source="api"))
            if parsed.path == "/brain/evolve":
                return _json(self, 200, self.svc.evolve_brain())
            if parsed.path == "/brain/learn":
                return _json(
                    self,
                    200,
                    self.svc.brain_learn_web(str(body.get("topic") or body.get("q") or "")),
                )
            if parsed.path == "/knowledge/ask":
                return _json(
                    self,
                    200,
                    self.svc.knowledge_ask(
                        str(body.get("question") or body.get("q") or ""),
                        level=body.get("level"),
                        try_web=bool(body.get("try_web")),
                    ),
                )
            if parsed.path == "/run":
                return _json(self, 200, self.svc.run_next(str(body["task_id"])))
            if parsed.path == "/run_auto":
                limit = int(body.get("limit", 5))
                return _json(
                    self, 200, self.svc.run_until_blocked(str(body["task_id"]), limit=limit)
                )
            if parsed.path == "/run_queue":
                limit = int(body.get("limit", 10))
                return _json(self, 200, self.svc.run_queue(limit=limit))
            if parsed.path == "/security_scan":
                return _json(self, 200, self.svc.security_scan())
            if parsed.path == "/upgrade/propose":
                return _json(self, 200, self.svc.propose_self_upgrade())
            if parsed.path == "/lessons":
                return _json(
                    self, 200, {"lessons": self.svc.list_lessons(limit=int(body.get("limit", 20)))}
                )
            if parsed.path == "/voice/clean":
                vocab = body.get("vocabulary")
                return _json(
                    self,
                    200,
                    self.svc.voice_clean(
                        str(body.get("text", "")),
                        vocabulary=list(vocab) if isinstance(vocab, list) else None,
                        preserve_exact=body.get("preserve_exact"),
                        context=str(body.get("context", "")),
                    ),
                )
            if parsed.path == "/voice/edit":
                vocab = body.get("vocabulary")
                return _json(
                    self,
                    200,
                    self.svc.voice_edit(
                        str(body.get("text", "")),
                        str(body.get("instruction", "")),
                        vocabulary=list(vocab) if isinstance(vocab, list) else None,
                    ),
                )
            if parsed.path == "/voice/route":
                return _json(self, 200, self.svc.voice_route(str(body.get("text", ""))))
            if parsed.path == "/voice/dictate":
                vocab = body.get("vocabulary")
                return _json(
                    self,
                    200,
                    self.svc.voice_dictate(
                        str(body.get("text", "")),
                        vocabulary=list(vocab) if isinstance(vocab, list) else None,
                        preserve_exact=body.get("preserve_exact"),
                        context=str(body.get("context", "")),
                    ),
                )
            if parsed.path == "/voice/config":
                return _json(self, 200, self.svc.save_voice_config(body))
            if parsed.path == "/voice/history/clear":
                return _json(self, 200, self.svc.clear_voice_history())
            if parsed.path == "/approve":
                return _json(
                    self, 200, self.svc.approve(str(body["task_id"]), str(body["step_id"]))
                )
            if parsed.path == "/approve_and_continue":
                limit = int(body.get("limit", 5))
                return _json(
                    self,
                    200,
                    self.svc.approve_and_continue(
                        str(body["task_id"]), str(body["step_id"]), limit=limit
                    ),
                )
            if parsed.path == "/reject":
                store = self.svc.store()
                from .executor import new_id, now

                store.append(
                    id=new_id("ev"),
                    type="approval.rejected",
                    at=now(),
                    actor="ui",
                    task_id=str(body["task_id"]),
                    payload={
                        "step_id": str(body["step_id"]),
                        "reason": str(body.get("reason", "rejected by user")),
                    },
                )
                return _json(self, 200, {"ok": True, "status": "rejected"})
            if parsed.path == "/kill":
                engage_kill(self.svc.db_path)
                return _json(self, 200, {"ok": True, "killed": True})
            if parsed.path == "/resume":
                released = release_kill(self.svc.db_path)
                return _json(self, 200, {"ok": True, "released": released})
            return _json(self, 404, {"error": "not found"})
        except KeyError as exc:
            return _json(self, 400, {"error": f"missing {exc}"})
        except Exception as exc:
            return _json(self, 500, {"error": str(exc)})


def serve(*, host: str = "127.0.0.1", port: int = 8787, db_path: str) -> None:
    import os

    from .executor import now

    Handler.svc = VictusService(
        db_path, workspace_root=os.environ.get("VICTUS_WORKSPACE_ROOT") or os.getcwd()
    )
    Handler.started_at = now()
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"VICTUS server listening on http://{host}:{port}")
    if not _is_loopback(host):
        if _api_token():
            print("VICTUS_API_TOKEN auth enabled for non-loopback bind.")
        else:
            print(
                "WARNING: non-loopback bind WITHOUT VICTUS_API_TOKEN - anyone on the network can call this API. Set VICTUS_API_TOKEN before exposing Victus."
            )
    httpd.serve_forever()
