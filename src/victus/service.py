"""Small service layer wiring store, kernel, executor and approvals."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Mapping

from . import agents, commands, planner, tasks, webtools, workspace
from .approval import MemoryLeaseLedger, SQLiteLeaseLedger, make_lease
from .config import find_config, load_config
from .events import EventStore, open_db
from .executor import Executor, new_id, now, step_approval_payload
from .gateway import Budget, Gateway, GroqProvider, ModelProfile, OpenAICompatibleProvider
from .kernel import Capability, Channel, Effect, Grant, Taint
from .memory import Memory
from . import profile as profile_mod
from .runtime import is_killed


def demo_caps() -> list[Capability]:
    return [
        Capability("research.fetch", Effect.PURE, frozenset({Channel.TEXT, Channel.REMOTE, Channel.VOICE}), resources=("https://",)),
        Capability("research.summarise", Effect.PURE, frozenset({Channel.TEXT, Channel.REMOTE, Channel.VOICE})),
        Capability("workspace.list", Effect.PURE, frozenset({Channel.TEXT, Channel.REMOTE}), resources=("workspace:",)),
        Capability("workspace.read", Effect.PURE, frozenset({Channel.TEXT, Channel.REMOTE}), resources=("workspace:",)),
        Capability("workspace.search", Effect.PURE, frozenset({Channel.TEXT, Channel.REMOTE}), resources=("workspace:",)),
        Capability("workspace.write", Effect.REVERSIBLE, frozenset({Channel.TEXT, Channel.REMOTE}), resources=("workspace:",)),
        Capability("workspace.patch", Effect.REVERSIBLE, frozenset({Channel.TEXT, Channel.REMOTE}), resources=("workspace:",)),
        Capability("command.run", Effect.REVERSIBLE, frozenset({Channel.TEXT}), resources=("workspace:",)),
        Capability("media.render", Effect.REVERSIBLE, frozenset({Channel.TEXT, Channel.REMOTE}), resources=("./exports/", "exports/")),
        Capability("social.publish", Effect.IRREVERSIBLE, frozenset({Channel.TEXT, Channel.REMOTE}), resources=("instagram:axonix","youtube:axonix")),
    ]


def build_executor(store: EventStore, *, db_path: str, grants: tuple[Grant, ...] = (), workspace_root: str | None = None) -> Executor:
    ex = Executor(store, actor="core", grants=grants, kill_switch=lambda: is_killed(db_path))
    root = workspace_root or os.getcwd()

    def _ok(name: str):
        def handler(step: tasks.Step) -> Mapping[str, Any]:
            return {"ok": True, "capability": name, "step_id": step.id, "resource": step.resource}
        return handler

    for cap in demo_caps():
        if cap.name == "workspace.list":
            ex.register(cap, lambda step: workspace.list_files(root, str(step.input.get("path", "."))))
        elif cap.name == "workspace.read":
            ex.register(cap, lambda step: workspace.read_file(root, str(step.input.get("path", ""))))
        elif cap.name == "workspace.search":
            ex.register(cap, lambda step: workspace.search_text(root, str(step.input.get("query", "")), str(step.input.get("path", "."))))
        elif cap.name == "workspace.write":
            ex.register(cap, lambda step: workspace.write_file(root, str(step.input.get("path", "")), str(step.input.get("content", ""))))
        elif cap.name == "workspace.patch":
            ex.register(cap, lambda step: workspace.apply_patch(root, str(step.input.get("path", "")), str(step.input.get("old", "")), str(step.input.get("new", ""))))
        elif cap.name == "command.run":
            ex.register(cap, lambda step: commands.run_command(root, str(step.input.get("command", ""))))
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
                            pages.append({"title": r.get("title"), "url": r.get("url"), "snippet": r.get("snippet"), "excerpt": p.get("text", "")[:1500]})
                        except Exception as e:
                            pages.append({"title": r.get("title"), "url": r.get("url"), "snippet": r.get("snippet"), "error": str(e)})
                    # build a compact answer
                    answer_parts = []
                    for p in pages:
                        if p.get("excerpt"):
                            answer_parts.append(f"{p.get('title','')}: {p['excerpt'][:500]}")
                        elif p.get("snippet"):
                            answer_parts.append(f"{p.get('title','')}: {p['snippet']}")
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
                text = str(step.input.get("text") or step.input.get("q") or step.input.get("query") or "")
                # simple deterministic summary (LLM summarization can be added later via gateway)
                lines = [l.strip() for l in text.splitlines() if l.strip()]
                summary = " ".join(lines[:6])[:800]
                return {"summary": summary, "chars": len(text)}
            ex.register(cap, _summarise)
        else:
            ex.register(cap, _ok(cap.name))
    return ex


@dataclass
class VictusService:
    db_path: str
    grants: tuple[Grant, ...] = ()
    workspace_root: str | None = None
    config_path: str | None = None

    def _load_config(self):
        path = find_config(self.config_path)
        if path is None:
            return None
        try:
            return load_config(path)
        except Exception:
            return None

    def build_gateway(self) -> tuple[Gateway | None, str | None]:
        cfg = self._load_config()

        # Env overrides (easy local-first setup)
        env_base_url = os.environ.get("VICTUS_LLM_BASE_URL", "").strip()
        env_model = os.environ.get("VICTUS_LLM_MODEL", "").strip()
        env_provider = os.environ.get("VICTUS_LLM_PROVIDER", "").strip()
        env_api_key = os.environ.get("VICTUS_LLM_API_KEY", "").strip()
        env_enabled = os.environ.get("VICTUS_LLM_ENABLED", "").strip().lower()

        planner_cfg = dict(cfg.planner) if cfg and cfg.planner else {}
        enabled = bool(planner_cfg.get("enabled", False))
        if env_enabled in {"1", "true", "yes", "on"}:
            enabled = True
        if env_enabled in {"0", "false", "no", "off"}:
            enabled = False
        if env_base_url or env_model:
            enabled = True

        provider_name = env_provider or str(planner_cfg.get("provider", "openai_compatible"))
        base_url = env_base_url or str(planner_cfg.get("base_url", "http://127.0.0.1:11434/v1"))
        model_id = env_model or str(planner_cfg.get("model", ""))
        api_key_env = str(planner_cfg.get("api_key_env", "") or "")
        api_key = env_api_key or (os.environ.get(api_key_env, "") if api_key_env else "")
        timeout_s = float(planner_cfg.get("timeout_s", 60))

        # Backward-compatible fallback: pick a planning model name from catalogue
        if not model_id and cfg and cfg.models:
            enabled_models = [m for m in cfg.models if m.get("enabled", True)]
            chosen = None
            for m in enabled_models:
                uses = [str(u).lower() for u in (m.get("use_for") or [])]
                if any("planning" in u for u in uses):
                    chosen = m
                    break
            if chosen is None and enabled_models:
                chosen = enabled_models[0]
            if chosen:
                model_id = str(chosen.get("id", ""))

        if not enabled:
            return None, model_id or None

        try:
            if provider_name == "groq":
                # Optional legacy adapter; only used when explicitly configured.
                key = api_key or os.environ.get("GROQ_API_KEY", "")
                provider = GroqProvider(key, timeout=timeout_s)
            else:
                provider = OpenAICompatibleProvider(
                    base_url=base_url,
                    api_key=api_key,
                    timeout=timeout_s,
                    provider_name=provider_name,
                )
        except Exception:
            return None, model_id or None

        catalogue: list[ModelProfile] = []
        for m in (cfg.models if cfg else []):
            try:
                catalogue.append(ModelProfile(
                    id=str(m["id"]),
                    provider=str(m.get("provider", provider_name)),
                    context=int(m.get("context", 8192)),
                    tools=bool(m.get("tools", False)),
                    json_mode=bool(m.get("json_mode", False)),
                    vision=bool(m.get("vision", False)),
                    cost_per_mtok_in=float(m.get("cost_per_mtok_in", 0.0)),
                    cost_per_mtok_out=float(m.get("cost_per_mtok_out", 0.0)),
                    latency=str(m.get("latency", "normal")),
                ))
            except Exception:
                continue
        if model_id and not any(p.id == model_id for p in catalogue):
            catalogue.append(ModelProfile(id=model_id, provider=provider_name, context=32768, tools=True, json_mode=True))

        budgets = {name: Budget(tokens_allowed=int(limit)) for name, limit in ((cfg.budgets if cfg else {}) or {}).items()}
        gw = Gateway(
            provider=provider,
            catalogue=tuple(catalogue) or (ModelProfile(id=model_id or "local-planner", provider=provider_name, context=32768, tools=True, json_mode=True),),
            budgets=budgets,
            default_budget_tokens=int((cfg.budgets.get("default", 100000) if cfg else 100000)),
            strict_budgets=False,
            kill_switch=lambda: is_killed(self.db_path),
        )
        return gw, model_id or None

    def connect(self):
        return open_db(self.db_path)

    def store(self) -> EventStore:
        return EventStore(self.connect())

    def make_plan(self, instruction: str) -> dict[str, Any]:
        store = self.store()
        task_id = new_id("task")
        agent = agents.route_instruction(instruction)
        store.append(id=new_id("ev"), type="task.created", at=now(), actor="cli", task_id=task_id,
                     payload={"instruction": instruction, "origin": "text", "agent": agent.name})
        gw, model = self.build_gateway()
        mem = self.recent_memory(instruction, limit=3)
        mem_context = json.dumps(mem, ensure_ascii=False)[:1500] if mem else ""
        ctx = "profile=" + self.profile_context() + (" memory=" + mem_context if mem_context else "")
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
        store.append(id=new_id("ev"), type="plan.proposed", at=now(), actor="planner", task_id=task_id,
                     payload={"steps": steps, "source": source, "model": plan.get("model"), "agent": agent.name})
        self.remember("plan", f"agent={agent.name} instruction={instruction} steps={[s['capability'] for s in steps]}", source="planner", task_id=task_id)
        return {
            "task_id": task_id,
            "instruction": instruction,
            "steps": steps,
            "source": source,
            "model": plan.get("model") or model,
            "agent": {"name": agent.name, "title": agent.title},
        }

    def task_state(self, task_id: str) -> tasks.TaskState:
        store = self.store()
        return tasks.fold(task_id, store.read(task_id=task_id))

    def memory(self) -> Memory:
        return Memory(self.connect())

    def remember(self, kind: str, text: str, *, source: str = "service", task_id: str | None = None, trust: str = "trusted") -> None:
        try:
            mem = self.memory()
            mem.observe(id=new_id("obs"), at=now(), kind=kind, text=text[:4000], source=source, trust=trust, task_id=task_id)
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
                hits = mem.search(query, limit=limit)
                return [{"kind": h.kind, "text": h.text, "source": h.source, "score": round(h.score, 4)} for h in hits]
            conn = self.connect()
            rows = conn.execute(
                "SELECT kind, text, source, at, task_id FROM observations ORDER BY rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [{"kind": r[0], "text": r[1], "source": r[2], "at": r[3], "task_id": r[4]} for r in rows]
        except Exception:
            return []

    def failure_context(self, task_id: str, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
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
            } if failed_step else None,
            "extra": dict(extra or {}),
        }

    def list_tasks(self) -> list[dict[str, Any]]:
        store = self.store()
        seen: dict[str, list] = {}
        for ev in store.read():
            if ev.task_id:
                seen.setdefault(ev.task_id, []).append(ev)
        rows = []
        for tid, evs in seen.items():
            st = tasks.fold(tid, evs)
            agent = None
            for ev in evs:
                if ev.type == "task.created":
                    agent = ev.payload.get("agent")
                    break
            rows.append({"task_id": tid, "status": st.status.value, "instruction": st.instruction[:80], "events": st.events, "agent": agent})
        return rows

    def _maybe_complete(self, store: EventStore, task_id: str) -> None:
        st = tasks.fold(task_id, store.read(task_id=task_id))
        if st.terminal or not st.steps:
            return
        if st.uncertain_steps():
            return
        if all(s.id in st.completed for s in st.steps):
            store.append(id=new_id("ev"), type="task.completed", at=now(), actor="core", task_id=task_id, payload={})

    def run_next(self, task_id: str, *, channel: str = "text", tainted: bool = False) -> dict[str, Any]:
        store = self.store()
        ex = build_executor(store, db_path=self.db_path, grants=self.grants, workspace_root=self.workspace_root)
        st = tasks.fold(task_id, store.read(task_id=task_id))
        step = st.resume_point()
        if step is None:
            self._maybe_complete(store, task_id)
            st2 = tasks.fold(task_id, store.read(task_id=task_id))
            return {"task_id": task_id, "status": st2.status.value, "detail": "no resumable step", "uncertain": [s.id for s in st2.uncertain_steps()]}
        ch = Channel(channel)
        taint = Taint.UNTRUSTED if tainted else Taint.TRUSTED
        out = ex.run_step(st, step, channel=ch, tainted=taint)
        self._maybe_complete(store, task_id)
        if not out.ok and not out.needs_approval:
            payload = dict(out.payload)
            summary = str(payload.get("stderr") or payload.get("stdout") or payload.get("error") or out.detail)[:800]
            self.remember("failure", f"step={step.id} cap={step.capability} detail={out.detail} err={summary}", source="executor", task_id=task_id)
        elif out.ok and not out.needs_approval:
            payload = dict(out.payload)
            if "exit_code" in payload:
                self.remember("command_result", f"step={step.id} cmd={payload.get('command')} exit={payload.get('exit_code')} ok={payload.get('ok')}", source="executor", task_id=task_id)
        return {
            "task_id": task_id,
            "step_id": step.id,
            "ok": out.ok,
            "needs_approval": out.needs_approval,
            "detail": out.detail,
            "payload": dict(out.payload),
            "status": tasks.fold(task_id, store.read(task_id=task_id)).status.value,
        }

    def run_until_blocked(self, task_id: str, *, limit: int = 5, channel: str = "text", tainted: bool = False) -> dict[str, Any]:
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
        return {"task_id": task_id, "results": results, "status": self.task_state(task_id).status.value}

    def chat(self, message: str, *, task_id: str | None = None) -> dict[str, Any]:
        msg = (message or "").strip()
        if not msg:
            return {"reply": "Tell me what you want to build or solve.", "mode": "empty"}
        self.remember("chat_user", f"user: {msg[:1000]}", source="chat", task_id=task_id)

        lower = msg.lower()
        profile = self.get_profile()
        mem = self.recent_memory(msg, limit=4)
        context = {
            "profile": profile,
            "recent_memory": mem,
            "workspace_root": self.workspace_root,
            "agents": [a.get("name") for a in agents.list_agents()],
        }

        # If local LLM is enabled, use it for conversational problem-solving.
        gw, model = self.build_gateway()
        if gw is not None and model:
            try:
                prompt = (
                    "You are Victus, a local-first personal AI brain (boss/orchestrator). "
                    "Discuss projects with the user, solve problems step by step, explain tradeoffs clearly, "
                    "and propose safe next actions. You can suggest Victus actions like: plan, read/search files, run tests, patch code, research web. "
                    "Be practical and concise. If info is missing, ask 1-2 focused questions. "
                    "Do not claim to have executed actions unless they were executed.\n"
                    f"Project profile: {json.dumps(profile, ensure_ascii=False)[:1500]}\n"
                    f"Recent memory: {json.dumps(mem, ensure_ascii=False)[:1500]}\n"
                    f"User: {msg}"
                )
                resp = gw.complete(model=model, messages=[{"role": "user", "content": prompt}], department="core", max_tokens=700, temperature=0.2)
                reply = resp["choices"][0]["message"]["content"].strip()
                self.remember("chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id)
                return {"reply": reply, "mode": "llm", "model": model}
            except Exception:
                pass

        # Deterministic fallback (still useful without LLM)
        # 1) If it looks like a research/info question, search.
        researchy = any(w in lower for w in ("search", "find", "latest", "what is", "who is", "how to", "research", "compare", "best", "news"))
        if researchy and not lower.startswith(("read ", "list ", "run ", "write ", "patch ")):
            try:
                search = webtools.search_web(msg, max_results=5)
                results = search.get("results") or []
                if results:
                    lines = [f"I found {len(results)} result(s) (source: {search.get('source')})."]
                    for i, r in enumerate(results[:5], 1):
                        lines.append(f"{i}. {r.get('title')} — {r.get('url')}")
                        if r.get('snippet'):
                            lines.append(f"   {r.get('snippet')[:180]}")
                    lines.append("\nNext step: tell me which one to open/summarize, or say 'plan ...' and I’ll turn it into an executable task.")
                    reply = "\n".join(lines)
                    self.remember("chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id)
                    return {"reply": reply, "mode": "research_fallback", "results": results}
            except Exception as e:
                # fall through
                err = str(e)

        # 2) If it looks like build/fix/debug request, propose a plan.
        actiony = any(w in lower for w in ("build", "create", "fix", "debug", "implement", "add", "change", "make", "run tests", "test", "patch", "refactor"))
        if actiony:
            agent = agents.route_instruction(msg)
            reply = (
                f"Samjha. Main isko {agent.title} mode me le sakta hoon.\n\n"
                f"Plan of attack:\n"
                f"1) Scope confirm karun (goal + expected output)\n"
                f"2) Relevant files/context check karun\n"
                f"3) Safe plan banaun (risky steps approval ke saath)\n"
                f"4) Implement + test + report\n\n"
                f"Agar aap ready ho to likho: `plan {msg}` ya seedha `run tests`/`read <file>`/`search <term>`."
            )
            self.remember("chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id)
            return {"reply": reply, "mode": "plan_guidance", "agent": agent.name}

        # 3) Generic problem-solving response
        reply = (
            "Main Victus hoon. Hum project discuss karke solve kar sakte hain.\n\n"
            "Aap mujhe ye do:\n"
            "- Goal kya hai?\n"
            "- Current problem/error kya hai?\n"
            "- Expected result kya chahiye?\n\n"
            "Main turant next step suggest kar dunga (research, file read, plan, patch, test)."
        )
        self.remember("chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id)
        return {"reply": reply, "mode": "guided"}

    def mission(self, instruction: str, *, auto_repair: bool = True) -> dict[str, Any]:
        plan = self.make_plan(instruction)
        run = self.run_until_blocked(plan["task_id"], limit=5)
        status = run.get("status")
        last = (run.get("results") or [{}])[-1] if run.get("results") else {}
        next_actions: list[str] = []
        if status == "completed":
            next_actions = ["Mission complete. Review output or give next instruction."]
        elif last.get("needs_approval"):
            next_actions = ["Approval required. Review payload and approve/reject the pending step."]
        elif status == "failed":
            next_actions = ["Mission failed. Review output, then run Repair plan or Rerun failed step."]
        else:
            next_actions = ["Mission paused. Run next step or inspect task details."]

        result = {
            "ok": status == "completed",
            "task_id": plan["task_id"],
            "instruction": instruction,
            "agent": plan.get("agent"),
            "plan": plan.get("steps"),
            "run": run,
            "status": status,
            "repair": None,
            "next_actions": next_actions,
            "summary": f"Mission {status}. agent={((plan.get('agent') or {}).get('name'))} steps={len(plan.get('steps') or [])}",
        }
        if auto_repair and status == "failed":
            try:
                result["repair"] = self.make_repair_plan(plan["task_id"], extra={"mission": True, "last_result": last})
                result["next_actions"].insert(0, "Repair plan auto-created. Review and approve its steps.")
            except Exception:
                result["repair"] = None
        self.remember("mission", f"instruction={instruction[:200]} status={status} repair={'yes' if result.get('repair') else 'no'}", source="mission", task_id=plan["task_id"])
        return result

    def decompose(self, instruction: str) -> list[dict[str, str]]:
        # Rule/LLM decomposition into bounded subtasks for the agent army.
        text = (instruction or "").strip()
        lower = text.lower()
        gw, model = self.build_gateway()
        if gw is not None and model:
            try:
                prompt = (
                    "You are Victus Boss agent. Decompose the user goal into 1-3 safe subtasks. "
                    "Return ONLY JSON: {\"subtasks\":[{\"agent\":\"coding|research|media|boss\",\"instruction\":\"...\",\"reason\":\"...\"}]}. "
                    "Use research for info lookup, coding for files/commands/patch/tests, media for render/export. "
                    "Keep each instruction concrete and executable. No destructive actions.\n"
                    f"Goal: {text}"
                )
                def _validate(o):
                    if isinstance(o, dict) and isinstance(o.get("subtasks"), list) and 1 <= len(o.get("subtasks")) <= 3:
                        return o
                    raise ValueError("bad subtasks")
                obj = gw.structured(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    department="core",
                    validate=_validate,
                    attempts=2,
                )
                out = []
                for s in obj["subtasks"]:
                    if not isinstance(s, dict):
                        continue
                    agent = str(s.get("agent") or "coding")
                    if agent not in {"boss", "coding", "research", "media"}:
                        agent = agents.route_instruction(str(s.get("instruction") or text)).name
                    out.append({"agent": agent, "instruction": str(s.get("instruction") or text)[:400], "reason": str(s.get("reason") or "")[:200]})
                if out:
                    return out[:3]
            except Exception:
                pass

        # Deterministic fallback
        has_research = any(w in lower for w in ("research", "find info", "search", "look up", "compare", "best", "latest", "what is", "how to"))
        has_build = any(w in lower for w in ("build", "create", "implement", "add", "fix", "debug", "refactor", "code", "patch", "update", "make"))
        has_test = any(w in lower for w in ("test", "pytest", "verify", "check"))
        has_media = any(w in lower for w in ("video", "image", "render", "poster", "thumbnail"))
        subtasks: list[dict[str, str]] = []
        if has_research and (has_build or has_test):
            ri = text if lower.startswith(("research ", "search ", "find ")) else f"research {text}"
            subtasks.append({"agent": "research", "instruction": ri, "reason": "Gather relevant information first."})
        if has_build:
            subtasks.append({"agent": "coding", "instruction": text, "reason": "Plan/implement the requested change."})
        elif has_test and not (has_research and (has_build or has_test)):
            subtasks.append({"agent": "coding", "instruction": "run tests", "reason": "Run verification."})
        elif has_media:
            subtasks.append({"agent": "media", "instruction": text, "reason": "Handle media task."})
        elif has_research and not subtasks:
            subtasks.append({"agent": "research", "instruction": text, "reason": "Research the request."})
        if not subtasks:
            a = agents.route_instruction(text)
            subtasks.append({"agent": a.name, "instruction": text, "reason": "Single-agent execution."})
        if has_test and has_build and not any(s["instruction"].lower().startswith("run tests") for s in subtasks):
            subtasks.append({"agent": "coding", "instruction": "run tests", "reason": "Verify after changes."})
        if has_research and has_test and not has_build and not any(s["instruction"].lower() == "run tests" for s in subtasks):
            subtasks.append({"agent": "coding", "instruction": "run tests", "reason": "Run verification after research."})
        # dedupe
        seen = set()
        uniq = []
        for s in subtasks:
            k = (s["agent"], s["instruction"])
            if k in seen:
                continue
            seen.add(k)
            uniq.append(s)
        return uniq[:3]

    def orchestrate(self, instruction: str, *, limit: int = 3) -> dict[str, Any]:
        # Boss army orchestration: decompose goal -> delegate to agents -> run bounded -> aggregate.
        text = (instruction or "").strip()
        subtasks = self.decompose(text)[: max(1, min(limit, 4))]
        results = []
        overall_ok = True
        for idx, st in enumerate(subtasks, 1):
            sub_instruction = st.get("instruction") or text
            plan = self.make_plan(sub_instruction)
            run = self.run_until_blocked(plan["task_id"], limit=5)
            status = run.get("status")
            last = (run.get("results") or [{}])[-1] if run.get("results") else {}
            entry = {
                "index": idx,
                "agent": st.get("agent") or (plan.get("agent") or {}).get("name"),
                "instruction": sub_instruction,
                "reason": st.get("reason"),
                "task_id": plan["task_id"],
                "status": status,
                "ok": status == "completed",
                "needs_approval": bool(last.get("needs_approval")),
                "detail": last.get("detail"),
            }
            # If failed, attach repair proposal (but do not execute)
            if status == "failed":
                try:
                    entry["repair"] = self.make_repair_plan(plan["task_id"], extra={"orchestrated": True, "parent_instruction": text})
                except Exception:
                    entry["repair"] = None
                overall_ok = False
            elif status != "completed":
                overall_ok = False
            results.append(entry)
            # stop on hard failure/approval block to keep control with user
            if last.get("needs_approval") or status == "failed":
                break

        summary = f"Orchestrated {len(results)}/{len(subtasks)} subtask(s). " + ("ok" if overall_ok and results and all(r['ok'] for r in results) else "needs attention")
        next_actions = []
        for r in results:
            if r.get("needs_approval"):
                next_actions.append(f"Approve pending step in task {r['task_id']} ({r.get('agent')}).")
            elif r.get("status") == "failed":
                next_actions.append(f"Review failed task {r['task_id']} and run Repair/Patch proposal.")
        if not next_actions:
            next_actions.append("All orchestrated subtasks completed. Review outputs or give next mission.")
        self.remember("orchestrate", f"goal={text[:180]} subtasks={len(results)} ok={overall_ok}", source="boss", task_id=(results[0]["task_id"] if results else None))
        return {
            "ok": overall_ok and len(results) > 0 and all(r["ok"] for r in results),
            "instruction": text,
            "summary": summary,
            "subtasks": subtasks,
            "results": results,
            "next_actions": next_actions,
        }

    def self_heal(self, *, task_id: str | None = None, command: str | None = None) -> dict[str, Any]:
        # Self-coding loop: run tests/command, and if failed propose a patch + rerun plan.
        if task_id:
            st = self.task_state(task_id)
            if st.status.value == "failed":
                proposal = self.make_patch_proposal_plan(task_id)
                return {
                    "ok": True,
                    "mode": "patch_proposal",
                    "source_task_id": task_id,
                    "proposal": proposal,
                    "next_actions": [
                        "Patch proposal created. Review the proposed steps.",
                        "Approve workspace.patch step to apply fix (if present).",
                        "Then approve/run the rerun test step.",
                    ],
                }
            # Not failed: fall back to running tests (fresh self-heal).
            task_id = None

        # No task_id: run tests
        cmd = command or str(self.get_profile().get("test_command") or "python -m pytest -q")
        plan = self.make_test_plan(cmd)
        run = self.run_until_blocked(plan["task_id"], limit=5)
        status = run.get("status")
        result: dict[str, Any] = {
            "ok": status == "completed",
            "mode": "test_run",
            "task_id": plan["task_id"],
            "command": cmd,
            "run": run,
            "status": status,
            "proposal": None,
            "next_actions": [],
        }
        last = (run.get("results") or [{}])[-1] if run.get("results") else {}
        if status == "completed":
            result["next_actions"] = ["Tests passed. No fix needed."]
        elif last.get("needs_approval"):
            result["next_actions"] = [
                "Approve the command.run step to execute tests.",
                "After test result, run Self-heal again if it fails.",
            ]
        elif status == "failed":
            try:
                result["proposal"] = self.make_patch_proposal_plan(plan["task_id"], extra={"self_heal": True, "last_result": last})
                result["next_actions"] = [
                    "Tests failed. Patch proposal created.",
                    "Review proposal steps. Approve patch (if any), then rerun tests.",
                ]
            except Exception:
                result["next_actions"] = ["Tests failed. Could not auto-create patch proposal; use Repair/Rerun manually."]
        else:
            result["next_actions"] = ["Mission paused. Inspect task and continue."]
        self.remember("self_heal", f"mode=test_run status={status} task={plan['task_id']} cmd={cmd[:120]}", source="self_heal", task_id=plan["task_id"])
        return result

    def make_test_plan(self, command: str | None = None) -> dict[str, Any]:
        cmd = command or str(self.get_profile().get("test_command") or "python -m pytest -q")
        return self.make_plan(f"run {cmd}")

    def make_rerun_plan(self, task_id: str) -> dict[str, Any]:
        ctx = self.failure_context(task_id)
        failed_step = ctx.get("failed_step") or {}
        cap = failed_step.get("capability")
        inp = failed_step.get("input") or {}
        if cap == "command.run":
            cmd = str(inp.get("command") or self.get_profile().get("test_command") or "python -m pytest -q")
            instruction = f"run {cmd}" if not cmd.startswith("python -m pytest") else "run tests"
            # preserve exact command
            plan = planner.validate_plan({"steps":[{"id":"s1","capability":"command.run","resource":"workspace:.","input":{"command":cmd}}]}, allowed_capabilities=set(agents.get_agent("coding").capabilities))
            agent = agents.get_agent("coding")
            store = self.store()
            new_task_id = new_id("task")
            store.append(id=new_id("ev"), type="task.created", at=now(), actor="cli", task_id=new_task_id,
                         payload={"instruction": f"Rerun: {cmd}", "origin": "rerun", "agent": agent.name, "parent_task_id": task_id})
            store.append(id=new_id("ev"), type="plan.proposed", at=now(), actor="planner", task_id=new_task_id,
                         payload={"steps": plan["steps"], "source": "rerun", "model": None, "agent": agent.name, "rerun_of": task_id})
            return {"task_id": new_task_id, "parent_task_id": task_id, "instruction": f"Rerun: {cmd}", "steps": plan["steps"], "source": "rerun", "model": None, "agent": {"name": agent.name, "title": agent.title}}
        # fallback: rerun tests
        return self.make_repair_plan(task_id)

    def make_patch_proposal_plan(self, task_id: str, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        # Ask LLM (if configured) to propose a patch/test repair plan. Falls back to safe repair plan.
        ctx = self.failure_context(task_id, extra=extra)
        agent = agents.get_agent("coding")
        gw, model = self.build_gateway()
        instruction = ctx.get("instruction") or "repair failed task"
        failure_text = json.dumps(ctx, ensure_ascii=False)[:6000]
        profile_text = self.profile_context()

        plan = None
        if gw is not None and model:
            try:
                prompt = (
                    "You are Victus coding repair planner. Return ONLY JSON object with key 'steps'. "
                    "Each step: {id, capability, resource, depends_on, idempotent, input}. "
                    "Allowed capabilities: " + ", ".join(sorted(agent.capabilities)) + ". "
                    "Max 5 steps. Goal: fix the failure safely. "
                    "Prefer: read/search relevant file, workspace.patch with exact old/new, rerun the failing command. "
                    "For workspace.patch input use {path,old,new}. For command.run input use {command}. "
                    "Do not propose destructive commands.\n"
                    f"Project profile: {profile_text}\n"
                    f"Original task: {instruction}\n"
                    f"Failure context JSON: {failure_text}"
                )
                plan = gw.structured(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    department="core",
                    validate=lambda obj: planner.validate_plan(obj, allowed_capabilities=set(agent.capabilities)),
                    attempts=2,
                )
                plan["source"] = "gateway_patch_proposal"
                plan["model"] = model
            except Exception:
                plan = None

        if plan is None:
            # Fallback: inspect + rerun (no guessed patch without LLM)
            failed_step = ctx.get("failed_step") or {}
            inp = failed_step.get("input") or {}
            cmd = str(inp.get("command") or self.get_profile().get("test_command") or "python -m pytest -q")
            steps = [
                {"id": "s1", "capability": "workspace.search", "resource": "workspace:.", "input": {"query": "Traceback", "path": "."}},
                {"id": "s2", "capability": "command.run", "resource": "workspace:.", "depends_on": ["s1"], "input": {"command": cmd}},
            ]
            plan = planner.validate_plan({"steps": steps}, allowed_capabilities=set(agent.capabilities))
            plan["source"] = "rule_patch_proposal_fallback"
            plan["model"] = model

        store = self.store()
        new_task_id = new_id("task")
        store.append(id=new_id("ev"), type="task.created", at=now(), actor="cli", task_id=new_task_id,
                     payload={"instruction": f"Patch proposal: {instruction}", "origin": "patch_proposal", "agent": agent.name, "parent_task_id": task_id})
        store.append(id=new_id("ev"), type="plan.proposed", at=now(), actor="planner", task_id=new_task_id,
                     payload={"steps": plan["steps"], "source": plan.get("source"), "model": plan.get("model"), "agent": agent.name, "patch_proposal_for": task_id})
        self.remember("patch_proposal", f"parent={task_id} source={plan.get('source')} steps={[s['capability'] for s in plan['steps']]}", source="planner", task_id=new_task_id)
        return {
            "task_id": new_task_id,
            "parent_task_id": task_id,
            "instruction": f"Patch proposal: {instruction}",
            "steps": plan["steps"],
            "source": plan.get("source"),
            "model": plan.get("model") or model,
            "agent": {"name": agent.name, "title": agent.title},
            "failure_context": ctx,
        }

    def make_repair_plan(self, task_id: str, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        ctx = self.failure_context(task_id, extra=extra)
        agent = agents.get_agent("coding")
        gw, model = self.build_gateway()
        instruction = ctx.get("instruction") or "repair failed task"
        failure_text = json.dumps(ctx, ensure_ascii=False)[:6000]
        mem_text = json.dumps(self.recent_memory(instruction, limit=5), ensure_ascii=False)[:2000]
        profile_text = self.profile_context()

        # Try LLM gateway for repair plan if available
        plan = None
        source = "rule"
        if gw is not None and model:
            try:
                prompt = (
                    "You are Victus repair planner. Return ONLY JSON object with key 'steps'. "
                    "Each step: {id, capability, resource, depends_on, idempotent, input}. "
                    "Allowed capabilities: " + ", ".join(sorted(agent.capabilities)) + ". "
                    "Max 5 steps. Prefer: inspect relevant files, propose workspace.patch (exact old/new) if confident, then rerun the failing command/tests. "
                    "All actions are approval-gated by the system; still avoid destructive actions. "
                    "If you propose workspace.patch, include precise old/new strings. "
                    "Original task: " + instruction + "\n"
                    "Failure context JSON: " + failure_text + "\n"
                    "Relevant memory: " + mem_text + "\n"
                    "Project profile: " + profile_text
                )
                plan = gw.structured(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    department="core",
                    validate=lambda obj: planner.validate_plan(obj, allowed_capabilities=set(agent.capabilities)),
                    attempts=2,
                )
                plan["source"] = "gateway_repair"
                plan["model"] = model
            except Exception:
                plan = None

        if plan is None:
            # Deterministic safe fallback
            steps = []
            failed_step = ctx.get("failed_step") or {}
            cap = failed_step.get("capability")
            inp = failed_step.get("input") or {}
            if cap == "command.run":
                cmd = str(inp.get("command") or self.get_profile().get("test_command") or "python -m pytest -q")
                # inspect then rerun the same command
                steps = [
                    {"id": "s1", "capability": "workspace.search", "resource": "workspace:.", "input": {"query": "FAIL", "path": "."}},
                    {"id": "s2", "capability": "command.run", "resource": "workspace:.", "depends_on": ["s1"], "input": {"command": cmd}},
                ]
            elif cap == "workspace.patch":
                path = str(inp.get("path", "."))
                steps = [
                    {"id": "s1", "capability": "workspace.read", "resource": f"workspace:{path}", "input": {"path": path}},
                ]
            else:
                steps = [
                    {"id": "s1", "capability": "workspace.search", "resource": "workspace:.", "input": {"query": instruction[:40] or "TODO", "path": "."}},
                ]
            plan = planner.validate_plan({"steps": steps}, allowed_capabilities=set(agent.capabilities))
            plan["source"] = "rule_repair"
            plan["model"] = model

        store = self.store()
        new_task_id = new_id("task")
        store.append(id=new_id("ev"), type="task.created", at=now(), actor="cli", task_id=new_task_id,
                     payload={"instruction": f"Repair: {instruction}", "origin": "repair", "agent": agent.name, "parent_task_id": task_id})
        source = plan.get("source", "rule_repair")
        store.append(id=new_id("ev"), type="plan.proposed", at=now(), actor="planner", task_id=new_task_id,
                     payload={"steps": plan["steps"], "source": source, "model": plan.get("model"), "agent": agent.name, "repair_of": task_id})
        self.remember("repair_plan", f"parent={task_id} source={source} steps={[s['capability'] for s in plan['steps']]}", source="planner", task_id=new_task_id)
        return {
            "task_id": new_task_id,
            "parent_task_id": task_id,
            "instruction": f"Repair: {instruction}",
            "steps": plan["steps"],
            "source": source,
            "model": plan.get("model") or model,
            "agent": {"name": agent.name, "title": agent.title},
            "failure_context": ctx,
        }

    def approve(self, task_id: str, step_id: str, *, device_id: str = "cli", expires_at: str = "2099-01-01T00:00:00Z") -> dict[str, Any]:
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
            lease_id=new_id("lease"), proposal_id=str(req.payload["proposal_id"]), payload=payload,
            nonce=new_id("nonce"), device_id=device_id, expires_at=expires_at, approved_by=device_id,
        )
        ledger = SQLiteLeaseLedger(self.connect())
        ledger.put(lease)
        store.append(id=new_id("ev"), type="approval.granted", at=now(), actor=device_id, task_id=task_id,
                     payload={"step_id": step_id, "lease_id": lease.lease_id, "proposal_id": lease.proposal_id, "payload_digest": lease.payload_digest})
        st2 = tasks.fold(task_id, store.read(task_id=task_id))
        ex = build_executor(store, db_path=self.db_path, grants=self.grants, workspace_root=self.workspace_root)
        out = ex.execute_approved_step(st2, step, lease_id=lease.lease_id, ledger=ledger,
                                       channel=Channel(str(req.payload.get("channel","text"))),
                                       tainted=Taint(str(req.payload.get("tainted","trusted"))),
                                       action_payload=payload)
        self._maybe_complete(store, task_id)
        return {"ok": out.ok, "detail": out.detail, "step_id": step_id, "lease_id": lease.lease_id, "payload": dict(out.payload), "status": tasks.fold(task_id, store.read(task_id=task_id)).status.value}
