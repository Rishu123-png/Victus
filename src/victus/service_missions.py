"""Missions/orchestration/repair/lessons section of VictusService."""

from __future__ import annotations

import json
import os
from typing import Any, cast

from . import (
    agents,
    planner,
)
from .executor import new_id, now
from .service_base import ServiceBase


class MissionMixin(ServiceBase):
    def mission(self, instruction: str, *, auto_repair: bool = True) -> dict[str, Any]:
        plan = self.make_plan(instruction)
        run = self.run_until_blocked(plan["task_id"], limit=5)
        status = run.get("status")
        last = (run.get("results") or [{}])[-1] if run.get("results") else {}
        next_actions: list[str] = []
        if status == "completed":
            next_actions = ["Mission complete. Review output or give next instruction."]
        elif last.get("needs_approval"):
            next_actions = [
                "Approval required. Review payload and approve/reject the pending step."
            ]
        elif status == "failed":
            next_actions = [
                "Mission failed. Review output, then run Repair plan or Rerun failed step."
            ]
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
        if plan.get("missions"):
            try:
                _st = self.task_state(plan["task_id"])
                _done, _failed = _st.completed, _st.failed
                _active = _st.awaiting | _st.started
            except Exception:
                _done, _failed, _active = set(), set(), set()
            _progress: list[dict[str, Any]] = []
            for _m in plan["missions"]:
                _stats = [
                    "completed"
                    if sid in _done
                    else "failed"
                    if sid in _failed
                    else "active"
                    if sid in _active
                    else "pending"
                    for sid in _m.get("step_ids", [])
                ]
                if _stats and all(x == "completed" for x in _stats):
                    _ms = "completed"
                elif any(x == "failed" for x in _stats):
                    _ms = "failed"
                elif any(x in {"active", "awaiting_approval", "running"} for x in _stats):
                    _ms = "active"
                else:
                    _ms = "pending"
                _progress.append(
                    {
                        "id": _m["id"],
                        "title": _m.get("title", ""),
                        "status": _ms,
                        "completed_steps": sum(1 for x in _stats if x == "completed"),
                        "total_steps": len(_stats),
                    }
                )
            result["mission_progress"] = _progress
            result["hierarchical"] = True
        if auto_repair and status == "failed":
            try:
                result["repair"] = self.make_repair_plan(
                    plan["task_id"], extra={"mission": True, "last_result": last}
                )
                result["next_actions"].insert(
                    0, "Repair plan auto-created. Review and approve its steps."
                )
            except Exception:
                result["repair"] = None
        self.remember(
            "mission",
            f"instruction={instruction[:200]} status={status} repair={'yes' if result.get('repair') else 'no'}",
            source="mission",
            task_id=plan["task_id"],
        )
        return result

    def decompose(self, instruction: str) -> list[dict[str, Any]]:
        # Rule/LLM decomposition into bounded subtasks for the agent army.
        text = (instruction or "").strip()
        lower = text.lower()
        gw, model = self.build_gateway()
        if gw is not None and model:
            try:
                prompt = (
                    "You are Victus Boss agent. Decompose the user goal into 1-3 safe subtasks. "
                    'Return ONLY JSON: {"subtasks":[{"agent":"coding|research|media|boss","instruction":"...","reason":"...","depends_on":[0]}]}. '
                    "Use research for info lookup, coding for files/commands/patch/tests, media for render/export. "
                    "depends_on lists 0-based indices of earlier subtasks whose output this one needs (empty if independent). "
                    "Keep each instruction concrete and executable. No destructive actions.\n"
                    f"Goal: {text}"
                )

                def _validate(o: Any) -> Any:
                    subs = o.get("subtasks") if isinstance(o, dict) else None
                    if isinstance(subs, list) and 1 <= len(subs) <= 3:
                        return o
                    raise ValueError("bad subtasks")

                obj = gw.structured(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    department="core",
                    validate=_validate,
                    attempts=2,
                )
                out: list[dict[str, Any]] = []
                for s in obj["subtasks"]:
                    if not isinstance(s, dict):
                        continue
                    agent = str(s.get("agent") or "coding")
                    if agent not in {"boss", "coding", "research", "media"}:
                        agent = agents.route_instruction(str(s.get("instruction") or text)).name
                    _deps_raw = s.get("depends_on")
                    _deps: list[int] = []
                    if isinstance(_deps_raw, list):
                        _deps = sorted(
                            {
                                int(d)
                                for d in _deps_raw
                                if isinstance(d, int)
                                and not isinstance(d, bool)
                                and 0 <= int(d) < len(out)
                            }
                        )
                    if not _deps and out:
                        _deps = [len(out) - 1]
                    out.append(
                        {
                            "agent": agent,
                            "instruction": str(s.get("instruction") or text)[:400],
                            "reason": str(s.get("reason") or "")[:200],
                            "depends_on": _deps,
                        }
                    )
                if out:
                    return out[:3]
            except Exception:
                pass

        # Deterministic fallback
        has_research = any(
            w in lower
            for w in (
                "research",
                "find info",
                "search",
                "look up",
                "compare",
                "best",
                "latest",
                "what is",
                "how to",
            )
        )
        has_build = any(
            w in lower
            for w in (
                "build",
                "create",
                "implement",
                "add",
                "fix",
                "debug",
                "refactor",
                "code",
                "patch",
                "update",
                "make",
            )
        )
        has_test = any(w in lower for w in ("test", "pytest", "verify", "check"))
        has_media = any(w in lower for w in ("video", "image", "render", "poster", "thumbnail"))
        subtasks: list[dict[str, Any]] = []
        if has_research and (has_build or has_test):
            ri = text if lower.startswith(("research ", "search ", "find ")) else f"research {text}"
            subtasks.append(
                {
                    "agent": "research",
                    "instruction": ri,
                    "reason": "Gather relevant information first.",
                    "depends_on": [],
                }
            )
        if has_build:
            subtasks.append(
                {
                    "agent": "coding",
                    "instruction": text,
                    "reason": "Plan/implement the requested change.",
                    "depends_on": [0] if subtasks else [],
                }
            )
        elif has_test and not (has_research and (has_build or has_test)):
            subtasks.append(
                {
                    "agent": "coding",
                    "instruction": "run tests",
                    "reason": "Run verification.",
                    "depends_on": [],
                }
            )
        elif has_media:
            subtasks.append(
                {
                    "agent": "media",
                    "instruction": text,
                    "reason": "Handle media task.",
                    "depends_on": [],
                }
            )
        elif has_research and not subtasks:
            subtasks.append(
                {
                    "agent": "research",
                    "instruction": text,
                    "reason": "Research the request.",
                    "depends_on": [],
                }
            )
        if not subtasks:
            a = agents.route_instruction(text)
            subtasks.append(
                {
                    "agent": a.name,
                    "instruction": text,
                    "reason": "Single-agent execution.",
                    "depends_on": [],
                }
            )
        if (
            has_test
            and has_build
            and not any(s["instruction"].lower().startswith("run tests") for s in subtasks)
        ):
            subtasks.append(
                {
                    "agent": "coding",
                    "instruction": "run tests",
                    "reason": "Verify after changes.",
                    "depends_on": [len(subtasks) - 1],
                }
            )
        if (
            has_research
            and has_test
            and not has_build
            and not any(s["instruction"].lower() == "run tests" for s in subtasks)
        ):
            subtasks.append(
                {
                    "agent": "coding",
                    "instruction": "run tests",
                    "reason": "Run verification after research.",
                    "depends_on": [len(subtasks) - 1],
                }
            )
        # dedupe (remapping depends_on indices to the kept positions)
        seen: set[tuple[Any, Any]] = set()
        uniq: list[dict[str, Any]] = []
        old_to_new: dict[int, int] = {}
        for old_idx, s in enumerate(subtasks):
            k = (s["agent"], s["instruction"])
            if k in seen:
                continue
            seen.add(k)
            old_to_new[old_idx] = len(uniq)
            uniq.append(s)
        for s in uniq:
            s["depends_on"] = [old_to_new[d] for d in s.get("depends_on", []) if d in old_to_new]
        return uniq[:3]

    def orchestrate(self, instruction: str, *, limit: int = 3) -> dict[str, Any]:
        # Boss army orchestration (Phase 6): decompose -> dependency-aware
        # delegation with handoffs -> bounded runs -> aggregate graph.
        # A failed/blocked subtask skips only its dependents; independent
        # subtasks still run. The assigned agent is forced (no silent
        # re-routing) and dependency outputs travel as bounded handoff
        # context. Kernel approval semantics are unchanged.
        text = (instruction or "").strip()
        raw_subtasks = self.decompose(text)[: max(1, min(limit, 4))]
        subtasks: list[dict[str, Any]] = []
        for i, st in enumerate(raw_subtasks):
            deps0 = sorted(
                {
                    int(d)
                    for d in (st.get("depends_on") or [])
                    if isinstance(d, int) and not isinstance(d, bool) and 0 <= int(d) < i
                }
            )
            subtasks.append(
                {
                    "agent": st.get("agent"),
                    "instruction": st.get("instruction") or text,
                    "reason": st.get("reason"),
                    "depends_on": [d + 1 for d in deps0],
                    "_deps0": deps0,
                }
            )
        results: list[dict[str, Any]] = []
        status_by_idx: dict[int, str] = {}
        detail_by_idx: dict[int, str] = {}
        edges: list[dict[str, str]] = []
        for idx, st in enumerate(subtasks):
            deps: list[int] = st["_deps0"]
            for d in deps:
                edges.append({"from": f"n{d + 1}", "to": f"n{idx + 1}"})
            blocked_by = [d for d in deps if status_by_idx.get(d) != "completed"]
            if blocked_by:
                detail = "dependency nahi chala: " + ", ".join(
                    f"n{d + 1}={status_by_idx.get(d)}" for d in blocked_by
                )
                status_by_idx[idx] = "skipped"
                detail_by_idx[idx] = detail
                results.append(
                    {
                        "index": idx + 1,
                        "agent": st.get("agent"),
                        "instruction": st.get("instruction"),
                        "reason": st.get("reason"),
                        "task_id": None,
                        "status": "skipped",
                        "ok": False,
                        "needs_approval": False,
                        "detail": detail,
                        "depends_on": st["depends_on"],
                        "handoff_from": [],
                    }
                )
                continue
            handoff = "\n".join(
                f"[handoff n{d + 1} ({subtasks[d].get('agent')}): "
                f"status=completed detail={detail_by_idx.get(d, '')[:240]}]"
                for d in deps
            )
            plan = self.make_plan(
                str(st.get("instruction") or text),
                agent_name=st.get("agent"),
                extra_context=handoff,
            )
            run = self.run_until_blocked(plan["task_id"], limit=5)
            status = run.get("status") or "unknown"
            last = (run.get("results") or [{}])[-1] if run.get("results") else {}
            entry: dict[str, Any] = {
                "index": idx + 1,
                "agent": st.get("agent") or (plan.get("agent") or {}).get("name"),
                "instruction": st.get("instruction"),
                "reason": st.get("reason"),
                "task_id": plan["task_id"],
                "status": status,
                "ok": status == "completed",
                "needs_approval": bool(last.get("needs_approval")),
                "detail": last.get("detail"),
                "depends_on": st["depends_on"],
                "handoff_from": [f"n{d + 1}" for d in deps],
            }
            if status == "failed":
                try:
                    entry["repair"] = self.make_repair_plan(
                        plan["task_id"], extra={"orchestrated": True, "parent_instruction": text}
                    )
                except Exception:
                    entry["repair"] = None
            status_by_idx[idx] = status
            detail_by_idx[idx] = str(last.get("detail") or run.get("status") or "")
            results.append(entry)

        overall_ok = bool(results) and all(r["ok"] for r in results)
        summary = f"Orchestrated {len(results)}/{len(subtasks)} subtask(s). " + (
            "ok" if overall_ok else "needs attention"
        )
        next_actions = []
        for r in results:
            if r.get("needs_approval"):
                next_actions.append(
                    f"Approve pending step in task {r['task_id']} ({r.get('agent')})."
                )
            elif r.get("status") == "failed":
                next_actions.append(
                    f"Review failed task {r['task_id']} and run Repair/Patch proposal."
                )
            elif r.get("status") == "skipped":
                next_actions.append(
                    f"Subtask n{r['index']} skipped — pehle uski dependency "
                    f"(n{r['depends_on'][0]}) pura karo."
                )
        if not next_actions:
            next_actions.append(
                "All orchestrated subtasks completed. Review outputs or give next mission."
            )
        mission_id = new_id("mission")
        graph = {
            "mission_id": mission_id,
            "goal": text,
            "nodes": [
                {
                    "id": f"n{i + 1}",
                    "index": i + 1,
                    "agent": r.get("agent"),
                    "instruction": r.get("instruction"),
                    "task_id": r.get("task_id"),
                    "status": r.get("status"),
                    "ok": r.get("ok"),
                    "needs_approval": r.get("needs_approval"),
                    "detail": r.get("detail"),
                    "depends_on": r.get("depends_on") or [],
                }
                for i, r in enumerate(results)
            ],
            "edges": edges,
        }
        self.remember(
            "orchestrate",
            f"mission={mission_id} goal={text[:180]} subtasks={len(results)} ok={overall_ok}",
            source="boss",
            task_id=(results[0]["task_id"] if results else None),
        )
        return {
            "ok": overall_ok,
            "mission_id": mission_id,
            "instruction": text,
            "summary": summary,
            "subtasks": [{k: v for k, v in s.items() if not k.startswith("_")} for s in subtasks],
            "results": results,
            "graph": graph,
            "next_actions": next_actions,
        }

    def self_heal(
        self, *, task_id: str | None = None, command: str | None = None
    ) -> dict[str, Any]:
        # Self-coding loop: run tests/command, and if failed propose a patch + rerun plan.
        if task_id:
            st = self.task_state(task_id)
            if st.status.value == "failed":
                proposal = self.make_patch_proposal_plan(task_id)
                proposal_run = None
                try:
                    proposal_run = self.run_until_blocked(proposal["task_id"], limit=5)
                except Exception:
                    proposal_run = None
                pstatus = (proposal_run or {}).get("status") or "planned"
                next_actions = [
                    "Patch proposal created and started.",
                    "Approve workspace.patch/command step when prompted.",
                    "After fix is applied, rerun tests.",
                ]
                if proposal_run and proposal_run.get("status") == "awaiting_approval":
                    next_actions = [
                        "Patch proposal is waiting for approval. Review diff/command then Approve + Continue."
                    ]
                return {
                    "ok": True,
                    "mode": "patch_proposal",
                    "source_task_id": task_id,
                    "proposal": proposal,
                    "proposal_run": proposal_run,
                    "next_actions": next_actions,
                    "report": {
                        "kind": "self_heal",
                        "source_task_id": task_id,
                        "proposal_task_id": proposal.get("task_id"),
                        "status": pstatus,
                        "stages": [
                            {"name": "detect_failure", "status": "completed"},
                            {"name": "patch_proposal", "status": "completed"},
                            {
                                "name": "apply_fix",
                                "status": "awaiting_approval"
                                if pstatus == "awaiting_approval"
                                else "pending",
                            },
                            {"name": "rerun_tests", "status": "pending"},
                        ],
                    },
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
            "report": {
                "kind": "self_heal",
                "command": cmd,
                "task_id": plan["task_id"],
                "status": status,
                "stages": [
                    {"name": "plan_tests", "status": "completed"},
                    {"name": "run_tests", "status": status},
                    {"name": "patch_proposal", "status": "pending"},
                    {"name": "apply_fix", "status": "pending"},
                    {"name": "rerun_tests", "status": "pending"},
                ],
            },
        }
        last = (run.get("results") or [{}])[-1] if run.get("results") else {}
        if status == "completed":
            result["next_actions"] = ["Tests passed. No fix needed."]
            result["report"]["stages"][2]["status"] = "not_needed"
            result["report"]["stages"][3]["status"] = "not_needed"
            result["report"]["stages"][4]["status"] = "not_needed"
        elif last.get("needs_approval"):
            result["next_actions"] = [
                "Approve the test command to execute (Approve + Continue recommended).",
                "If tests fail, Victus will auto-create a patch proposal.",
            ]
            result["report"]["stages"][1]["status"] = "awaiting_approval"
        elif status == "failed":
            try:
                proposal = self.make_patch_proposal_plan(
                    plan["task_id"], extra={"self_heal": True, "last_result": last}
                )
                proposal_run = None
                try:
                    proposal_run = self.run_until_blocked(proposal["task_id"], limit=5)
                except Exception:
                    proposal_run = None
                result["proposal"] = proposal
                result["proposal_run"] = proposal_run
                pstatus = (proposal_run or {}).get("status") or "planned"
                result["next_actions"] = [
                    "Tests failed. Patch proposal created.",
                    "Review patch proposal and use Approve + Continue.",
                ]
                result["report"]["stages"][2]["status"] = "completed"
                result["report"]["proposal_task_id"] = proposal.get("task_id")
                result["report"]["proposal_status"] = pstatus
                if pstatus == "awaiting_approval":
                    result["report"]["stages"][3]["status"] = "awaiting_approval"
                    result["next_actions"] = [
                        "Patch proposal ready. Approve + Continue to apply/fix step."
                    ]
            except Exception:
                result["next_actions"] = [
                    "Tests failed. Could not auto-create patch proposal; use Repair/Rerun manually."
                ]
                result["report"]["stages"][2]["status"] = "failed"
        else:
            result["next_actions"] = ["Mission paused. Inspect task and continue."]
        self.remember(
            "self_heal",
            f"mode=test_run status={status} task={plan['task_id']} cmd={cmd[:120]}",
            source="self_heal",
            task_id=plan["task_id"],
        )
        return result

    def make_plans(self, instructions: list[str]) -> dict[str, Any]:
        items = []
        for ins in instructions:
            s = str(ins or "").strip()
            if not s:
                continue
            items.append(self.make_plan(s))
        return {"ok": True, "count": len(items), "tasks": items}

    def make_rerun_plan(self, task_id: str) -> dict[str, Any]:
        ctx = self.failure_context(task_id)
        failed_step = ctx.get("failed_step") or {}
        cap = failed_step.get("capability")
        inp = failed_step.get("input") or {}
        if cap == "command.run":
            cmd = str(
                inp.get("command")
                or self.get_profile().get("test_command")
                or "python -m pytest -q"
            )
            # preserve exact command
            plan = planner.validate_plan(
                {
                    "steps": [
                        {
                            "id": "s1",
                            "capability": "command.run",
                            "resource": "workspace:.",
                            "input": {"command": cmd},
                        }
                    ]
                },
                allowed_capabilities=set(agents.get_agent("coding").capabilities),
            )
            agent = agents.get_agent("coding")
            store = self.store()
            new_task_id = new_id("task")
            store.append(
                id=new_id("ev"),
                type="task.created",
                at=now(),
                actor="cli",
                task_id=new_task_id,
                payload={
                    "instruction": f"Rerun: {cmd}",
                    "origin": "rerun",
                    "agent": agent.name,
                    "parent_task_id": task_id,
                },
            )
            store.append(
                id=new_id("ev"),
                type="plan.proposed",
                at=now(),
                actor="planner",
                task_id=new_task_id,
                payload={
                    "steps": plan["steps"],
                    "source": "rerun",
                    "model": None,
                    "agent": agent.name,
                    "rerun_of": task_id,
                },
            )
            return {
                "task_id": new_task_id,
                "parent_task_id": task_id,
                "instruction": f"Rerun: {cmd}",
                "steps": plan["steps"],
                "source": "rerun",
                "model": None,
                "agent": {"name": agent.name, "title": agent.title},
            }
        # fallback: rerun tests
        return self.make_repair_plan(task_id)

    def make_patch_proposal_plan(
        self, task_id: str, *, extra: dict[str, Any] | None = None
    ) -> dict[str, Any]:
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
                    validate=lambda obj: planner.validate_plan(
                        obj, allowed_capabilities=set(agent.capabilities)
                    ),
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
            cmd = str(
                inp.get("command")
                or self.get_profile().get("test_command")
                or "python -m pytest -q"
            )
            steps = [
                {
                    "id": "s1",
                    "capability": "workspace.search",
                    "resource": "workspace:.",
                    "input": {"query": "Traceback", "path": "."},
                },
                {
                    "id": "s2",
                    "capability": "command.run",
                    "resource": "workspace:.",
                    "depends_on": ["s1"],
                    "input": {"command": cmd},
                },
            ]
            plan = planner.validate_plan(
                {"steps": steps}, allowed_capabilities=set(agent.capabilities)
            )
            plan["source"] = "rule_patch_proposal_fallback"
            plan["model"] = model

        store = self.store()
        new_task_id = new_id("task")
        store.append(
            id=new_id("ev"),
            type="task.created",
            at=now(),
            actor="cli",
            task_id=new_task_id,
            payload={
                "instruction": f"Patch proposal: {instruction}",
                "origin": "patch_proposal",
                "agent": agent.name,
                "parent_task_id": task_id,
            },
        )
        store.append(
            id=new_id("ev"),
            type="plan.proposed",
            at=now(),
            actor="planner",
            task_id=new_task_id,
            payload={
                "steps": plan["steps"],
                "source": plan.get("source"),
                "model": plan.get("model"),
                "agent": agent.name,
                "patch_proposal_for": task_id,
            },
        )
        self.remember(
            "patch_proposal",
            f"parent={task_id} source={plan.get('source')} steps={[s['capability'] for s in plan['steps']]}",
            source="planner",
            task_id=new_task_id,
        )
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

    def make_repair_plan(
        self, task_id: str, *, extra: dict[str, Any] | None = None
    ) -> dict[str, Any]:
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
                    validate=lambda obj: planner.validate_plan(
                        obj, allowed_capabilities=set(agent.capabilities)
                    ),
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
                cmd = str(
                    inp.get("command")
                    or self.get_profile().get("test_command")
                    or "python -m pytest -q"
                )
                # inspect then rerun the same command
                steps = [
                    {
                        "id": "s1",
                        "capability": "workspace.search",
                        "resource": "workspace:.",
                        "input": {"query": "FAIL", "path": "."},
                    },
                    {
                        "id": "s2",
                        "capability": "command.run",
                        "resource": "workspace:.",
                        "depends_on": ["s1"],
                        "input": {"command": cmd},
                    },
                ]
            elif cap == "workspace.patch":
                path = str(inp.get("path", "."))
                steps = [
                    {
                        "id": "s1",
                        "capability": "workspace.read",
                        "resource": f"workspace:{path}",
                        "input": {"path": path},
                    },
                ]
            else:
                steps = [
                    {
                        "id": "s1",
                        "capability": "workspace.search",
                        "resource": "workspace:.",
                        "input": {"query": instruction[:40] or "TODO", "path": "."},
                    },
                ]
            plan = planner.validate_plan(
                {"steps": steps}, allowed_capabilities=set(agent.capabilities)
            )
            plan["source"] = "rule_repair"
            plan["model"] = model

        store = self.store()
        new_task_id = new_id("task")
        store.append(
            id=new_id("ev"),
            type="task.created",
            at=now(),
            actor="cli",
            task_id=new_task_id,
            payload={
                "instruction": f"Repair: {instruction}",
                "origin": "repair",
                "agent": agent.name,
                "parent_task_id": task_id,
            },
        )
        source = plan.get("source", "rule_repair")
        store.append(
            id=new_id("ev"),
            type="plan.proposed",
            at=now(),
            actor="planner",
            task_id=new_task_id,
            payload={
                "steps": plan["steps"],
                "source": source,
                "model": plan.get("model"),
                "agent": agent.name,
                "repair_of": task_id,
            },
        )
        self.remember(
            "repair_plan",
            f"parent={task_id} source={source} steps={[s['capability'] for s in plan['steps']]}",
            source="planner",
            task_id=new_task_id,
        )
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

    def _lessons_path(self) -> str:
        root = self.workspace_root or os.getcwd()
        d = os.path.join(root, "data")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "lessons.json")

    def _load_lessons(self) -> list[dict[str, Any]]:
        p = self._lessons_path()
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_lessons(self, items: list[dict[str, Any]]) -> None:
        p = self._lessons_path()
        with open(p, "w", encoding="utf-8") as f:
            json.dump(items[-200:], f, indent=2, ensure_ascii=False)

    def record_lesson(self, lesson: dict[str, Any]) -> dict[str, Any]:
        items = self._load_lessons()
        item = {"id": new_id("lesson"), "at": now(), **lesson}
        items.append(item)
        self._save_lessons(items)
        self.remember("lesson", f"lesson: {str(lesson.get('summary', ''))[:300]}", source="upgrade")
        return item

    def list_lessons(self, limit: int = 20) -> list[dict[str, Any]]:
        return list(reversed(self._load_lessons()))[: max(1, min(limit, 100))]

    def reflect_task(self, task_id: str) -> dict[str, Any]:
        st = self.task_state(task_id)
        evs = self.store().read(task_id=task_id)
        failures = [e for e in evs if e.type in ("step.failed", "task.failed", "command.failed")]
        approvals = [
            e
            for e in evs
            if e.type in ("approval.requested", "approval.granted", "approval.rejected")
        ]
        summary = f"status={st.status.value}; steps={len(st.steps)}; failed={len(st.failed)}; approvals={len(approvals)}"
        lesson = {
            "task_id": task_id,
            "instruction": st.instruction,
            "status": st.status.value,
            "summary": summary,
            "failures": [
                str((e.payload or {}).get("error") or (e.payload or {}).get("reason") or e.type)[
                    :200
                ]
                for e in failures[-5:]
            ],
            "suggestion": "review failed step and propose safe patch/test fix"
            if failures
            else "keep pattern; consider automating similar task",
        }
        try:
            _agent = ""
            for _e in evs:
                if _e.type == "task.created":
                    _agent = str((_e.payload or {}).get("agent") or "")
                    break
            self.brain_record_experience(
                instruction=st.instruction,
                agent=_agent,
                capabilities=[s.capability for s in st.steps],
                status=st.status.value,
                failures=cast("list[str] | None", lesson.get("failures") or []),
                source="task",
            )
        except Exception:
            pass
        return self.record_lesson(lesson)

    def propose_self_upgrade(self) -> dict[str, Any]:
        # Safe: creates a proposal only. No silent self-modification.
        lessons = self.list_lessons(limit=10)
        failure_notes = []
        for l in lessons:
            for f in l.get("failures") or []:
                failure_notes.append(str(f)[:200])
        try:
            _bd = self.brain_reflect()
            _brain_props = [p.get("title") for p in (_bd.get("proposals") or [])][:5]
        except Exception:
            _brain_props = []
        note = {
            "goal": "self upgrade: review recent lessons and improve reliability",
            "lessons": lessons[:5],
            "failure_notes": failure_notes[:10],
            "brain_proposals": _brain_props,
            "next": "Use patch proposal / repair flow with approval before applying any code change.",
        }
        self.record_lesson(
            {
                "instruction": note["goal"],
                "status": "proposed",
                "summary": "self-upgrade proposal created",
                "failures": failure_notes[:5],
                "suggestion": note["next"],
            }
        )
        return {"ok": True, "proposal": note}
