"""Core section: executor wiring, plans, run/approve, memory/profile."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Callable, Mapping
from datetime import UTC
from typing import Any, cast

from . import (
    agents,
    app_control,
    cognitive,
    commands,
    embeddings,
    mcp,
    planner,
    reminders,
    system_info,
    tasks,
    voice,
    webtools,
    workspace,
)
from . import profile as profile_mod
from .approval import SQLiteLeaseLedger, make_lease
from .events import EventStore, open_db
from .executor import Executor, new_id, now
from .kernel import Capability, Channel, Effect, Grant, Taint
from .memory import Memory
from .runtime import is_killed
from .service_base import ServiceBase
from .service_media import render_media_card, save_social_draft
from .service_pc import _load_mcp_configs


def demo_caps() -> list[Capability]:
    return [
        Capability(
            "research.fetch",
            Effect.PURE,
            frozenset({Channel.TEXT, Channel.REMOTE, Channel.VOICE}),
            resources=("https://",),
        ),
        Capability(
            "research.summarise",
            Effect.PURE,
            frozenset({Channel.TEXT, Channel.REMOTE, Channel.VOICE}),
        ),
        Capability(
            "workspace.list",
            Effect.PURE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("workspace:",),
        ),
        Capability(
            "workspace.read",
            Effect.PURE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("workspace:",),
        ),
        Capability(
            "workspace.search",
            Effect.PURE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("workspace:",),
        ),
        Capability(
            "workspace.write",
            Effect.REVERSIBLE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("workspace:",),
        ),
        Capability(
            "workspace.patch",
            Effect.REVERSIBLE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("workspace:",),
        ),
        Capability(
            "command.run", Effect.REVERSIBLE, frozenset({Channel.TEXT}), resources=("workspace:",)
        ),
        Capability(
            "media.render",
            Effect.REVERSIBLE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("./exports/", "exports/"),
        ),
        Capability(
            "social.publish",
            Effect.IRREVERSIBLE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("instagram:axonix", "youtube:axonix"),
        ),
        Capability(
            "app.action",
            Effect.REVERSIBLE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("app:",),
        ),
        Capability(
            "voice.clean",
            Effect.PURE,
            frozenset({Channel.TEXT, Channel.VOICE}),
            resources=("voice:",),
        ),
        Capability(
            "voice.edit",
            Effect.PURE,
            frozenset({Channel.TEXT, Channel.VOICE}),
            resources=("voice:",),
        ),
        Capability(
            "voice.route",
            Effect.PURE,
            frozenset({Channel.TEXT, Channel.VOICE}),
            resources=("voice:",),
        ),
        Capability(
            "system.info",
            Effect.PURE,
            frozenset({Channel.TEXT, Channel.REMOTE, Channel.VOICE}),
            resources=("system:",),
        ),
        Capability(
            "reminder.list",
            Effect.PURE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("reminder:",),
        ),
        Capability(
            "reminder.set",
            Effect.REVERSIBLE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("reminder:",),
        ),
        Capability(
            "mcp.call",
            Effect.IRREVERSIBLE,
            frozenset({Channel.TEXT, Channel.REMOTE}),
            resources=("mcp:",),
        ),
    ]


def build_executor(
    store: EventStore,
    *,
    db_path: str,
    grants: tuple[Grant, ...] = (),
    workspace_root: str | None = None,
) -> Executor:
    ex = Executor(store, actor="core", grants=grants, kill_switch=lambda: is_killed(db_path))
    root = workspace_root or os.getcwd()

    def _ok(name: str) -> Callable[[tasks.Step], Mapping[str, Any]]:
        def handler(step: tasks.Step) -> Mapping[str, Any]:
            return {"ok": True, "capability": name, "step_id": step.id, "resource": step.resource}

        return handler

    for cap in demo_caps():
        if cap.name == "workspace.list":
            ex.register(
                cap, lambda step: workspace.list_files(root, str(step.input.get("path", ".")))
            )
        elif cap.name == "workspace.read":
            ex.register(
                cap, lambda step: workspace.read_file(root, str(step.input.get("path", "")))
            )
        elif cap.name == "workspace.search":
            ex.register(
                cap,
                lambda step: workspace.search_text(
                    root, str(step.input.get("query", "")), str(step.input.get("path", "."))
                ),
            )
        elif cap.name == "workspace.write":
            ex.register(
                cap,
                lambda step: workspace.write_file(
                    root, str(step.input.get("path", "")), str(step.input.get("content", ""))
                ),
            )
        elif cap.name == "workspace.patch":
            ex.register(
                cap,
                lambda step: workspace.apply_patch(
                    root,
                    str(step.input.get("path", "")),
                    str(step.input.get("old", "")),
                    str(step.input.get("new", "")),
                ),
            )
        elif cap.name == "command.run":
            ex.register(
                cap, lambda step: commands.run_command(root, str(step.input.get("command", "")))
            )
        elif cap.name == "app.action":
            ex.register(
                cap,
                lambda step: app_control.perform_action(
                    str(step.input.get("action", "")), dict(step.input.get("args") or {})
                ),
            )
        elif cap.name == "voice.clean":

            def _voice_clean(step: tasks.Step) -> Mapping[str, Any]:
                cfg = voice.VoiceStore(db_path).load_config()
                vocab = list(step.input.get("vocabulary") or cfg.get("vocabulary") or [])
                preserve = step.input.get("preserve_exact")
                result = voice.clean_transcript(
                    str(step.input.get("text", "")),
                    vocabulary=vocab,
                    preserve_exact=cfg.get("preserve_exact", False)
                    if preserve is None
                    else bool(preserve),
                    context=str(step.input.get("context", "")),
                )
                result["ok"] = True
                return result

            ex.register(cap, _voice_clean)
        elif cap.name == "voice.edit":

            def _voice_edit(step: tasks.Step) -> Mapping[str, Any]:
                cfg = voice.VoiceStore(db_path).load_config()
                vocab = list(step.input.get("vocabulary") or cfg.get("vocabulary") or [])
                result = voice.edit_transcript(
                    str(step.input.get("text", "")),
                    str(step.input.get("instruction", "")),
                    vocabulary=vocab,
                )
                result["ok"] = True
                return result

            ex.register(cap, _voice_edit)
        elif cap.name == "voice.route":

            def _voice_route(step: tasks.Step) -> Mapping[str, Any]:
                cfg = voice.VoiceStore(db_path).load_config()
                result = voice.route_dictation(
                    str(step.input.get("text", "")), macros=str(cfg.get("macros", ""))
                )
                result["ok"] = True
                return result

            ex.register(cap, _voice_route)
        elif cap.name == "media.render":
            ex.register(cap, lambda step: render_media_card(root, dict(step.input or {})))
        elif cap.name == "social.publish":
            ex.register(cap, lambda step: save_social_draft(root, dict(step.input or {})))
        elif cap.name == "research.fetch":

            def _research_fetch(step: tasks.Step) -> Mapping[str, Any]:
                url = str(step.input.get("url") or "").strip()
                q = str(step.input.get("q") or step.input.get("query") or "").strip()
                if url:
                    page = webtools.fetch_url(url)
                    page["summary"] = (page.get("text") or "")[:1200]
                    return page
                if q:
                    search = webtools.search_web(q)
                    results = search.get("results") or []
                    pages = []
                    for r in results[:2]:
                        try:
                            p = webtools.fetch_url(r["url"], timeout=15, max_chars=4000)
                            pages.append(
                                {
                                    "title": r.get("title"),
                                    "url": r.get("url"),
                                    "snippet": r.get("snippet"),
                                    "excerpt": p.get("text", "")[:1500],
                                }
                            )
                        except Exception as e:
                            pages.append(
                                {
                                    "title": r.get("title"),
                                    "url": r.get("url"),
                                    "snippet": r.get("snippet"),
                                    "error": str(e),
                                }
                            )
                    # build a compact answer
                    answer_parts = []
                    for p in pages:
                        if p.get("excerpt"):
                            answer_parts.append(f"{p.get('title', '')}: {p['excerpt'][:500]}")
                        elif p.get("snippet"):
                            answer_parts.append(f"{p.get('title', '')}: {p['snippet']}")
                    return {
                        "query": q,
                        "results": results,
                        "pages": pages,
                        "answer": "\n\n".join(answer_parts)[:3000],
                        "source": "web",
                    }
                return {"error": "no url or query provided"}

            ex.register(cap, _research_fetch)
        elif cap.name == "research.summarise":

            def _summarise(step: tasks.Step) -> Mapping[str, Any]:
                text = str(
                    step.input.get("text") or step.input.get("q") or step.input.get("query") or ""
                )
                # simple deterministic summary (LLM summarization can be added later via gateway)
                lines = [l.strip() for l in text.splitlines() if l.strip()]
                summary = " ".join(lines[:6])[:800]
                return {"summary": summary, "chars": len(text)}

            ex.register(cap, _summarise)
        elif cap.name == "system.info":
            ex.register(cap, lambda step: system_info.gather_system_info(root))
        elif cap.name == "reminder.set":

            def _remind_set(step: tasks.Step) -> Mapping[str, Any]:
                rs = reminders.ReminderStore(
                    os.path.join(os.path.dirname(db_path) or ".", "reminders.json")
                )
                delay = step.input.get("delay_seconds")
                r = rs.add(
                    str(step.input.get("text", "")),
                    delay_seconds=(int(delay) if delay is not None else None),
                )
                return {"ok": True, "reminder": r}

            ex.register(cap, _remind_set)
        elif cap.name == "reminder.list":

            def _remind_list(step: tasks.Step) -> Mapping[str, Any]:
                rs = reminders.ReminderStore(
                    os.path.join(os.path.dirname(db_path) or ".", "reminders.json")
                )
                return {"ok": True, "reminders": rs.list_pending()}

            ex.register(cap, _remind_list)
        elif cap.name == "mcp.call":

            def _mcp_call(step: tasks.Step) -> Mapping[str, Any]:
                server_name = str(step.input.get("server", ""))
                tool = str(step.input.get("tool", ""))
                arguments = step.input.get("arguments") or {}
                for cfg in _load_mcp_configs(db_path):
                    if str(cfg.get("name") or "") == server_name:
                        with mcp.McpStdioClient(
                            list(cfg.get("command") or []),
                            cwd=str(cfg.get("cwd") or root),
                        ) as client:
                            result = client.call_tool(tool, dict(arguments or {}))
                        return {"ok": True, "server": server_name, "tool": tool, "result": result}
                return {
                    "ok": False,
                    "error": f"MCP server '{server_name}' configured nahi hai (data/mcp_servers.json dekho)",
                }

            ex.register(cap, _mcp_call)
        else:
            ex.register(cap, _ok(cap.name))
    return ex


class CoreMixin(ServiceBase):
    def connect(self) -> sqlite3.Connection:
        return open_db(self.db_path)

    def store(self) -> EventStore:
        return EventStore(self.connect())

    def make_plan(
        self, instruction: str, *, agent_name: str | None = None, extra_context: str = ""
    ) -> dict[str, Any]:
        store = self.store()
        task_id = new_id("task")
        agent = agents.route_instruction(instruction)
        _forced_agent = bool(agent_name and agent_name in agents.AGENTS)
        if _forced_agent:
            agent = agents.AGENTS[cast(str, agent_name)]
        _sb = self._self_brain_suggest(instruction)
        _low_sb = instruction.lower()
        _has_signal = any(
            w in _low_sb
            for w in (
                "timer",
                "remind",
                "yaad dila",
                "yaad karna",
                "mausam",
                "weather",
                "clipboard",
                "system status",
                "pc status",
                "laptop status",
                "system info",
                "battery batao",
                "ram kitna",
                "storage batao",
                "disk batao",
                "cpu batao",
                "uptime batao",
                "youtube",
                "lock my",
                "lock pc",
                "pc lock",
                "laptop lock",
            )
        ) or _low_sb.startswith(
            (
                "read ",
                "list",
                "write ",
                "run ",
                "edit ",
                "patch ",
                "fix ",
                "refactor ",
                "search ",
                "open ",
                "focus ",
                "type ",
                "press ",
                "dictate",
                "transcribe",
            )
        )
        _sb_conf = float(_sb.get("agent_conf") or 0) if _sb else 0.0
        _sb_wins = (
            not _forced_agent
            and _sb is not None
            and _sb.get("agent") not in (None, "")
            and _sb.get("agent") != agent.name
            and (
                _sb_conf >= 0.65
                or (_sb_conf >= 0.5 and agent.name in ("boss", "coding") and not _has_signal)
            )
        )
        if _sb_wins:
            try:
                agent = agents.AGENTS[cast(str, (_sb or {}).get("agent"))]
            except Exception:
                pass
        store.append(
            id=new_id("ev"),
            type="task.created",
            at=now(),
            actor="cli",
            task_id=task_id,
            payload={"instruction": instruction, "origin": "text", "agent": agent.name},
        )
        _privacy = (
            "sensitive"
            if (self.profile_context() or self.recent_memory(instruction, limit=1))
            else "normal"
        )
        gw, model = self.build_gateway(
            complexity=("complex" if len(instruction) > 300 else "standard"),
            privacy=_privacy,
        )
        mem = self.recent_memory(instruction, limit=6)
        _learned = self._brain_learned_context(instruction)
        _sb_line = (
            f"self_brain_suggestion: agent={_sb['agent']} (conf {float(_sb.get('agent_conf') or 0):.2f}), top_capability={_sb.get('capability', '')}"
            if _sb
            else ""
        )
        ctx = cognitive.build_context(
            query=instruction,
            profile_text=self.profile_context(),
            memories=mem,
            learned=_learned,
            suggestion=_sb_line,
        )
        if extra_context:
            ctx = (ctx + "\n" + extra_context.strip())[:2600]
        intent = cognitive.understand(instruction)
        hier: dict[str, Any] | None = None
        if intent.complexity == "complex":
            try:
                hier = planner.hierarchical_plan(
                    instruction,
                    gateway=gw,
                    model=model,
                    allowed_capabilities=set(agent.capabilities),
                    agent_name=agent.name,
                    context=ctx,
                )
            except Exception:
                hier = None
        if hier and len(hier.get("missions") or []) > 1:
            steps = hier["steps"]
            source = str(hier.get("source", "hierarchical"))
            plan_model = hier.get("model") or model
            missions_meta = hier["missions"]
        else:
            plan = planner.make_plan(
                instruction,
                gateway=gw,
                model=model,
                allowed_capabilities=set(agent.capabilities),
                agent_name=agent.name,
                context=ctx,
            )
            steps = plan["steps"]
            source = plan.get("source", "rule")
            plan_model = plan.get("model") or model
            missions_meta = []
        store.append(
            id=new_id("ev"),
            type="plan.proposed",
            at=now(),
            actor="planner",
            task_id=task_id,
            payload={
                "steps": steps,
                "source": source,
                "model": plan_model,
                "agent": agent.name,
                "intent": intent.to_dict(),
                "missions": missions_meta,
                "hierarchical": bool(missions_meta),
                "forced_agent": agent_name if _forced_agent else None,
                "handoff": bool(extra_context),
            },
        )
        self.remember(
            "plan",
            f"agent={agent.name} instruction={instruction} steps={[s['capability'] for s in steps]}",
            source="planner",
            task_id=task_id,
        )
        return {
            "task_id": task_id,
            "instruction": instruction,
            "steps": steps,
            "source": source,
            "model": plan_model,
            "agent": {"name": agent.name, "title": agent.title},
            "intent": intent.to_dict(),
            "missions": missions_meta,
            "hierarchical": bool(missions_meta),
            "forced_agent": agent_name if _forced_agent else None,
            "handoff": bool(extra_context),
        }

    def task_state(self, task_id: str) -> tasks.TaskState:
        store = self.store()
        return tasks.fold(task_id, store.read(task_id=task_id))

    def memory(self) -> Memory:
        return Memory(self.connect())

    def remember(
        self,
        kind: str,
        text: str,
        *,
        source: str = "service",
        task_id: str | None = None,
        trust: str = "trusted",
    ) -> None:
        try:
            mem = self.memory()
            try:
                vec = embeddings.embed(text)
            except Exception:
                vec = None
            mem.observe(
                id=new_id("obs"),
                at=now(),
                kind=kind,
                text=text[:4000],
                source=source,
                trust=trust,
                task_id=task_id,
                vec=vec,
            )
        except Exception:
            return

    def get_profile(self) -> dict[str, Any]:
        try:
            return profile_mod.load_profile(self.db_path, self.workspace_root)
        except Exception:
            return dict(profile_mod.DEFAULT_PROFILE)

    def update_profile(self, patch: dict[str, Any]) -> dict[str, Any]:
        current = self.get_profile()
        current.update(patch or {})
        return profile_mod.save_profile(self.db_path, current)

    def profile_context(self) -> str:
        return profile_mod.profile_context(self.get_profile())

    def recent_memory(self, query: str = "", limit: int = 5) -> list[dict[str, Any]]:
        try:
            mem = self.memory()
            if query.strip():
                try:
                    qvec = embeddings.embed(query)
                except Exception:
                    qvec = None
                hits = mem.search(query, query_vec=qvec, limit=limit)
                return [
                    {"kind": h.kind, "text": h.text, "source": h.source, "score": round(h.score, 4)}
                    for h in hits
                ]
            conn = self.connect()
            rows = conn.execute(
                "SELECT kind, text, source, at, task_id FROM observations ORDER BY rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                {"kind": r[0], "text": r[1], "source": r[2], "at": r[3], "task_id": r[4]}
                for r in rows
            ]
        except Exception:
            return []

    def memory_backfill(self) -> dict[str, Any]:
        """Embed observations/facts jo abhi tak vector-less hain (idempotent)."""
        try:
            return {"ok": True, **self.memory().backfill_vectors(embeddings.embed)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def memory_consolidate(self) -> dict[str, Any]:
        """Exact-duplicate observations hatao (facts audit trail untouched)."""
        try:
            return {"ok": True, **self.memory().consolidate()}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def failure_context(
        self, task_id: str, *, extra: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        store = self.store()
        evs = store.read(task_id=task_id)
        st = tasks.fold(task_id, evs)
        failed_event = None
        for ev in reversed(evs):
            if ev.type == "step.failed":
                failed_event = ev
                break
        failed_step = None
        if failed_event:
            sid = failed_event.payload.get("step_id")
            failed_step = next((s for s in st.steps if s.id == sid), None)
        return {
            "task_id": task_id,
            "instruction": st.instruction,
            "status": st.status.value,
            "error": st.error,
            "failed_event": failed_event.to_json() if failed_event else None,
            "failed_step": {
                "id": failed_step.id,
                "capability": failed_step.capability,
                "resource": failed_step.resource,
                "input": dict(failed_step.input),
            }
            if failed_step
            else None,
            "extra": dict(extra or {}),
        }

    def list_tasks(self) -> list[dict[str, Any]]:
        store = self.store()
        seen: dict[str, list[Any]] = {}
        for ev in store.read():
            if ev.task_id:
                seen.setdefault(ev.task_id, []).append(ev)
        rows: list[dict[str, Any]] = []
        for tid, evs in seen.items():
            st = tasks.fold(tid, evs)
            agent = None
            for ev in evs:
                if ev.type == "task.created":
                    agent = ev.payload.get("agent")
                    break
            rows.append(
                {
                    "task_id": tid,
                    "status": st.status.value,
                    "instruction": st.instruction[:120],
                    "events": st.events,
                    "agent": agent,
                }
            )
        rows.sort(key=lambda r: str(r.get("task_id") or ""))
        return rows

    def active_tasks(self) -> list[dict[str, Any]]:
        active = {"planned", "running", "awaiting_approval"}
        return [t for t in self.list_tasks() if t.get("status") in active]

    def run_queue(self, *, limit: int = 10) -> dict[str, Any]:
        """Run pending tasks in queue order. Stops on approval/failure/kill."""
        ran = []
        for t in self.active_tasks()[: max(1, min(limit, 25))]:
            task_id = t["task_id"]
            st = self.task_state(task_id)
            if st.status.value == "awaiting_approval":
                ran.append(
                    {
                        "task_id": task_id,
                        "status": "awaiting_approval",
                        "detail": "approval required",
                    }
                )
                break
            result = self.run_until_blocked(task_id, limit=10)
            ran.append(
                {
                    "task_id": task_id,
                    "result": result,
                    "status": self.task_state(task_id).status.value,
                }
            )
            st2 = self.task_state(task_id)
            if st2.status.value in {"awaiting_approval", "failed"}:
                break
        return {"ok": True, "ran": ran, "count": len(ran)}

    def _maybe_complete(self, store: EventStore, task_id: str) -> None:
        st = tasks.fold(task_id, store.read(task_id=task_id))
        if st.terminal or not st.steps:
            return
        if st.uncertain_steps():
            return
        if all(s.id in st.completed for s in st.steps):
            store.append(
                id=new_id("ev"),
                type="task.completed",
                at=now(),
                actor="core",
                task_id=task_id,
                payload={},
            )

    def run_next(
        self, task_id: str, *, channel: str = "text", tainted: bool = False
    ) -> dict[str, Any]:
        store = self.store()
        ex = build_executor(
            store, db_path=self.db_path, grants=self.grants, workspace_root=self.workspace_root
        )
        st = tasks.fold(task_id, store.read(task_id=task_id))
        step = st.resume_point()
        if step is None:
            self._maybe_complete(store, task_id)
            st2 = tasks.fold(task_id, store.read(task_id=task_id))
            return {
                "task_id": task_id,
                "status": st2.status.value,
                "detail": "no resumable step",
                "uncertain": [s.id for s in st2.uncertain_steps()],
            }
        ch = Channel(channel)
        taint = Taint.UNTRUSTED if tainted else Taint.TRUSTED
        out = ex.run_step(st, step, channel=ch, tainted=taint)
        self._maybe_complete(store, task_id)
        if not out.ok and not out.needs_approval:
            payload = dict(out.payload)
            summary = str(
                payload.get("stderr") or payload.get("stdout") or payload.get("error") or out.detail
            )[:800]
            self.remember(
                "failure",
                f"step={step.id} cap={step.capability} detail={out.detail} err={summary}",
                source="executor",
                task_id=task_id,
            )
        elif out.ok and not out.needs_approval:
            payload = dict(out.payload)
            if "exit_code" in payload:
                self.remember(
                    "command_result",
                    f"step={step.id} cmd={payload.get('command')} exit={payload.get('exit_code')} ok={payload.get('ok')}",
                    source="executor",
                    task_id=task_id,
                )
        return {
            "task_id": task_id,
            "step_id": step.id,
            "ok": out.ok,
            "needs_approval": out.needs_approval,
            "detail": out.detail,
            "payload": dict(out.payload),
            "status": tasks.fold(task_id, store.read(task_id=task_id)).status.value,
        }

    def run_until_blocked(
        self, task_id: str, *, limit: int = 5, channel: str = "text", tainted: bool = False
    ) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        for _ in range(max(1, min(limit, 10))):
            out = self.run_next(task_id, channel=channel, tainted=tainted)
            results.append(out)
            if out.get("needs_approval"):
                break
            if out.get("detail") == "no resumable step":
                break
            if not out.get("ok"):
                break
            st = self.task_state(task_id)
            if st.terminal:
                break
        st_final = self.task_state(task_id)
        if st_final.status.value in {"completed", "failed"}:
            try:
                self.reflect_task(task_id)
            except Exception:
                pass
        return {"task_id": task_id, "results": results, "status": st_final.status.value}

    def make_test_plan(self, command: str | None = None) -> dict[str, Any]:
        cmd = command or str(self.get_profile().get("test_command") or "python -m pytest -q")
        return self.make_plan(f"run {cmd}")

    @staticmethod
    def _lease_expiry(minutes: int = 15) -> str:
        """Default approval-lease expiry: short-lived (audit H4, was year 2099)."""
        from datetime import datetime, timedelta

        return (datetime.now(UTC) + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def approve_and_continue(
        self,
        task_id: str,
        step_id: str,
        *,
        device_id: str = "cli",
        expires_at: str | None = None,
        limit: int = 5,
    ) -> dict[str, Any]:
        approved = self.approve(task_id, step_id, device_id=device_id, expires_at=expires_at)
        out: dict[str, Any] = {"approved": approved, "task_id": task_id, "step_id": step_id}
        # If lease/approval itself failed (no lease issued), stop.
        if not approved.get("ok") and not approved.get("lease_id"):
            out["status"] = approved.get("status") or self.task_state(task_id).status.value
            out["continued"] = False
            return out

        status = approved.get("status") or self.task_state(task_id).status.value
        out["continued"] = True

        # If approved step already failed, go straight to self-heal suggestion.
        if status == "failed" or (not approved.get("ok") and approved.get("lease_id")):
            out["status"] = "failed"
            try:
                proposal = self.make_patch_proposal_plan(
                    task_id, extra={"after_approve_and_continue": True, "approved_result": approved}
                )
                out["patch_proposal"] = proposal
                try:
                    out["patch_proposal_run"] = self.run_until_blocked(proposal["task_id"], limit=5)
                except Exception:
                    out["patch_proposal_run"] = None
            except Exception:
                out["patch_proposal"] = None
            pstatus = ((out.get("patch_proposal_run") or {}).get("status")) or (
                "planned" if out.get("patch_proposal") else "none"
            )
            out["report"] = {
                "kind": "approve_and_continue",
                "status": "failed",
                "task_id": task_id,
                "proposal_task_id": (out.get("patch_proposal") or {}).get("task_id"),
                "stages": [
                    {"name": "approve_step", "status": "completed"},
                    {"name": "execute_step", "status": "failed"},
                    {
                        "name": "patch_proposal",
                        "status": "completed" if out.get("patch_proposal") else "failed",
                    },
                    {
                        "name": "apply_fix",
                        "status": "awaiting_approval"
                        if pstatus == "awaiting_approval"
                        else "pending",
                    },
                    {"name": "rerun_tests", "status": "pending"},
                ],
            }
            return out

        # Continue until next approval/failure/completion. Safe: never auto-approves.
        run = self.run_until_blocked(task_id, limit=limit)
        out["run"] = run
        out["status"] = run.get("status") or self.task_state(task_id).status.value
        # If it ended in failure, attach a self-coding suggestion.
        if out["status"] == "failed":
            try:
                proposal = self.make_patch_proposal_plan(
                    task_id, extra={"after_approve_and_continue": True}
                )
                out["patch_proposal"] = proposal
                try:
                    out["patch_proposal_run"] = self.run_until_blocked(proposal["task_id"], limit=5)
                except Exception:
                    out["patch_proposal_run"] = None
            except Exception:
                out["patch_proposal"] = None
        pstatus = ((out.get("patch_proposal_run") or {}).get("status")) or (
            "planned" if out.get("patch_proposal") else "none"
        )
        out["report"] = {
            "kind": "approve_and_continue",
            "status": out.get("status"),
            "task_id": task_id,
            "proposal_task_id": (out.get("patch_proposal") or {}).get("task_id"),
            "stages": [
                {"name": "approve_step", "status": "completed"},
                {"name": "continue_run", "status": out.get("status") or "unknown"},
                {
                    "name": "patch_proposal",
                    "status": (
                        "completed"
                        if out.get("patch_proposal")
                        else ("not_needed" if out.get("status") != "failed" else "failed")
                    ),
                },
                {
                    "name": "apply_fix",
                    "status": "awaiting_approval"
                    if pstatus == "awaiting_approval"
                    else ("not_needed" if not out.get("patch_proposal") else "pending"),
                },
                {
                    "name": "rerun_tests",
                    "status": "not_needed" if out.get("status") == "completed" else "pending",
                },
            ],
        }
        return out

    def approve(
        self, task_id: str, step_id: str, *, device_id: str = "cli", expires_at: str | None = None
    ) -> dict[str, Any]:
        if expires_at is None:
            expires_at = self._lease_expiry()
        store = self.store()
        st = tasks.fold(task_id, store.read(task_id=task_id))
        step = next((s for s in st.steps if s.id == step_id), None)
        if step is None:
            return {"ok": False, "error": "unknown step"}
        req = None
        for ev in reversed(store.read(task_id=task_id)):
            if ev.type == "approval.requested" and ev.payload.get("step_id") == step_id:
                req = ev
                break
        if req is None:
            return {"ok": False, "error": "no approval request found"}
        payload = dict(req.payload["payload"])
        lease = make_lease(
            lease_id=new_id("lease"),
            proposal_id=str(req.payload["proposal_id"]),
            payload=payload,
            nonce=new_id("nonce"),
            device_id=device_id,
            expires_at=expires_at,
            approved_by=device_id,
        )
        ledger = SQLiteLeaseLedger(self.connect())
        ledger.put(lease)
        store.append(
            id=new_id("ev"),
            type="approval.granted",
            at=now(),
            actor=device_id,
            task_id=task_id,
            payload={
                "step_id": step_id,
                "lease_id": lease.lease_id,
                "proposal_id": lease.proposal_id,
                "payload_digest": lease.payload_digest,
            },
        )
        st2 = tasks.fold(task_id, store.read(task_id=task_id))
        ex = build_executor(
            store, db_path=self.db_path, grants=self.grants, workspace_root=self.workspace_root
        )
        out = ex.execute_approved_step(
            st2,
            step,
            lease_id=lease.lease_id,
            ledger=ledger,
            channel=Channel(str(req.payload.get("channel", "text"))),
            tainted=Taint(str(req.payload.get("tainted", "trusted"))),
            action_payload=payload,
        )
        self._maybe_complete(store, task_id)
        return {
            "ok": out.ok,
            "detail": out.detail,
            "step_id": step_id,
            "lease_id": lease.lease_id,
            "payload": dict(out.payload),
            "status": tasks.fold(task_id, store.read(task_id=task_id)).status.value,
        }
