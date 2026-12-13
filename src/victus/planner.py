"""Planner: turns an instruction into a validated step plan.

Phase 1 starts rule-based and can upgrade to gateway-structured planning.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from . import tasks
from .gateway import Gateway, require_keys


ALLOWED_CAPABILITIES = {
    "research.fetch",
    "research.summarise",
    "workspace.list",
    "workspace.read",
    "workspace.search",
    "workspace.write",
    "workspace.patch",
    "command.run",
    "media.render",
    "social.publish",
}


def _normalize_step(raw: Mapping[str, Any], index: int, *, allowed: set[str] | None = None) -> dict[str, Any]:
    step = dict(raw)
    step.setdefault("id", f"s{index+1}")
    step.setdefault("resource", "*")
    step.setdefault("depends_on", [])
    step.setdefault("input", {})
    step.setdefault("idempotent", True)
    require_keys(step, ["id", "capability"])
    cap = str(step["capability"])
    allowed_caps = set(ALLOWED_CAPABILITIES) if allowed is None else set(allowed)
    if cap not in allowed_caps:
        raise ValueError(f"unknown capability: {cap}")
    if not isinstance(step.get("depends_on", []), list):
        raise ValueError("depends_on must be a list")
    if not isinstance(step.get("input", {}), dict):
        raise ValueError("input must be an object")
    return {
        "id": str(step["id"]),
        "capability": cap,
        "resource": str(step.get("resource", "*")),
        "depends_on": list(step.get("depends_on", [])),
        "idempotent": bool(step.get("idempotent", True)),
        "input": dict(step.get("input", {})),
    }


def validate_plan(obj: Any, *, max_steps: int = 5, allowed_capabilities: set[str] | None = None) -> dict[str, Any]:
    require_keys(obj, ["steps"])
    steps_raw = obj["steps"]
    if not isinstance(steps_raw, list) or not steps_raw:
        raise ValueError("steps must be a non-empty list")
    steps = [_normalize_step(s, i, allowed=allowed_capabilities) for i, s in enumerate(steps_raw)]
    # validate DAG (and max steps)
    dag_steps = [tasks.Step(**{k: (tuple(v) if k == "depends_on" else dict(v) if k == "input" else v) for k, v in s.items()}) for s in steps]
    tasks.validate_dag(dag_steps, max_steps=max_steps)
    return {"steps": steps}


def rule_plan(instruction: str, *, allowed_capabilities: set[str] | None = None) -> dict[str, Any]:
    lower = instruction.lower()
    allowed = set(allowed_capabilities) if allowed_capabilities else set(ALLOWED_CAPABILITIES)

    def _can(cap: str) -> bool:
        return cap in allowed

    if lower.startswith("read ") and _can("workspace.read"):
        path = instruction[5:].strip()
        steps = [{"id": "s1", "capability": "workspace.read", "resource": f"workspace:{path}", "input": {"path": path}}]
    elif (lower.startswith("list ") or lower == "list") and _can("workspace.list"):
        path = instruction[5:].strip() or "."
        steps = [{"id": "s1", "capability": "workspace.list", "resource": f"workspace:{path}", "input": {"path": path}}]
    elif lower.startswith("search ") and _can("workspace.search") and not any(w in lower for w in ("web ", "online ", "internet ", "news ")):
        query = instruction[7:].strip()
        steps = [{"id": "s1", "capability": "workspace.search", "resource": "workspace:.", "input": {"query": query, "path": "."}}]
    elif (lower.startswith("patch ") or lower.startswith("replace ")) and _can("workspace.patch"):
        rest = instruction.split(" ", 1)[1] if " " in instruction else ""
        path, old_text, new_text = "", "", ""
        if "::" in rest:
            path_part, remainder = rest.split("::", 1)
            path = path_part.strip()
            if "==>" in remainder:
                old_text, new_text = remainder.split("==>", 1)
            elif ">>>" in remainder:
                old_text, new_text = remainder.split(">>>", 1)
            else:
                old_text = remainder
            # strip one separator space/newline for convenience syntax
            if old_text.startswith(" "):
                old_text = old_text[1:]
            if old_text.startswith("\n"):
                old_text = old_text[1:]
            if new_text.startswith(" "):
                new_text = new_text[1:]
            if new_text.startswith("\n"):
                new_text = new_text[1:]
        steps = [{"id": "s1", "capability": "workspace.patch", "resource": f"workspace:{path}", "input": {"path": path, "old": old_text, "new": new_text}}]
    elif lower.startswith("write ") and _can("workspace.write"):
        rest = instruction[6:]
        if "::" in rest:
            path, content = rest.split("::", 1)
            path, content = path.strip(), content.lstrip()
        else:
            path, content = rest.strip(), ""
        steps = [{"id": "s1", "capability": "workspace.write", "resource": f"workspace:{path}", "input": {"path": path, "content": content}}]
    elif lower in {"test", "tests", "run tests", "run pytest", "pytest"} and _can("command.run"):
        steps = [{"id": "s1", "capability": "command.run", "resource": "workspace:.", "input": {"command": "python -m pytest -q"}}]
    elif lower in {"lint", "run lint", "ruff"} and _can("command.run"):
        steps = [{"id": "s1", "capability": "command.run", "resource": "workspace:.", "input": {"command": "python -m ruff check ."}}]
    elif lower.startswith("run ") and _can("command.run"):
        cmd = instruction[4:].strip()
        # convenience normalization
        if cmd.lower() in {"tests", "test", "pytest"}:
            cmd = "python -m pytest -q"
        steps = [{"id": "s1", "capability": "command.run", "resource": "workspace:.", "input": {"command": cmd}}]
    elif "publish" in lower and _can("social.publish"):
        steps = []
        if _can("research.fetch"):
            steps.append({"id": "s1", "capability": "research.fetch", "resource": "https://example.com", "input": {"q": instruction}})
            steps.append({"id": "s2", "capability": "social.publish", "resource": "instagram:axonix", "depends_on": ["s1"], "idempotent": False, "input": {"text": instruction}})
        else:
            steps.append({"id": "s1", "capability": "social.publish", "resource": "instagram:axonix", "idempotent": False, "input": {"text": instruction}})
    elif ("render" in lower or "video" in lower or "reel" in lower) and _can("media.render"):
        steps = []
        if _can("research.fetch"):
            steps.append({"id": "s1", "capability": "research.fetch", "resource": "https://example.com", "input": {"q": instruction}})
            steps.append({"id": "s2", "capability": "media.render", "resource": "exports/reel.mp4", "depends_on": ["s1"], "input": {"prompt": instruction}})
        else:
            steps.append({"id": "s1", "capability": "media.render", "resource": "exports/reel.mp4", "input": {"prompt": instruction}})
    else:
        # default research/coding fallback
        researchy = any(w in lower for w in ("research", "find", "latest", "news", "who is", "what is", "how to", "look up", "compare", "explain", "search web"))
        if _can("research.fetch") and (researchy or not _can("workspace.search")):
            steps = [{"id": "s1", "capability": "research.fetch", "resource": "https://duckduckgo.com/", "input": {"q": instruction}}]
        elif _can("workspace.search"):
            steps = [{"id": "s1", "capability": "workspace.search", "resource": "workspace:.", "input": {"query": instruction, "path": "."}}]
        elif _can("workspace.list"):
            steps = [{"id": "s1", "capability": "workspace.list", "resource": "workspace:.", "input": {"path": "."}}]
        else:
            # last resort: use any allowed capability
            cap = sorted(allowed)[0]
            steps = [{"id": "s1", "capability": cap, "resource": "*", "input": {"q": instruction}}]
    return validate_plan({"steps": steps}, allowed_capabilities=allowed)


def gateway_plan(
    instruction: str,
    *,
    gateway: Gateway,
    model: str,
    department: str = "core",
    allowed_capabilities: set[str] | None = None,
    agent_name: str | None = None,
    context: str = "",
) -> dict[str, Any]:
    allowed = set(allowed_capabilities) if allowed_capabilities else set(ALLOWED_CAPABILITIES)
    ctx = f" Context: {context[:2000]}" if context else ""
    prompt = (
        "You are Victus planner. Return ONLY JSON object with key 'steps'. "
        "Each step: {id, capability, resource, depends_on, idempotent, input}. "
        f"Agent: {agent_name or 'boss'}. "
        "Allowed capabilities: " + ", ".join(sorted(allowed)) + ". "
        "Max 5 steps. Use only needed steps. "
        f"Instruction: {instruction}.{ctx}"
    )
    return gateway.structured(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        department=department,
        validate=lambda obj: validate_plan(obj, allowed_capabilities=allowed),
        attempts=2,
    )


def make_plan(
    instruction: str,
    *,
    gateway: Gateway | None = None,
    model: str | None = None,
    allowed_capabilities: set[str] | None = None,
    agent_name: str | None = None,
    context: str = "",
) -> dict[str, Any]:
    allowed = set(allowed_capabilities) if allowed_capabilities else set(ALLOWED_CAPABILITIES)
    if gateway is not None and model:
        try:
            plan = gateway_plan(instruction, gateway=gateway, model=model, allowed_capabilities=allowed, agent_name=agent_name, context=context)
            plan["source"] = "gateway"
            plan["model"] = model
            return plan
        except Exception:
            # fail safe to deterministic rules
            plan = rule_plan(instruction, allowed_capabilities=allowed)
            plan["source"] = "rule_fallback"
            plan["model"] = model
            return plan
    plan = rule_plan(instruction, allowed_capabilities=allowed)
    plan["source"] = "rule"
    return plan
