"""Planner: turns an instruction into a validated step plan.

Phase 1 starts rule-based and can upgrade to gateway-structured planning.
"""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Mapping
from typing import Any, cast

from . import cognitive, tasks
from . import reminders as reminder_mod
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
    "app.action",
    "voice.clean",
    "voice.edit",
    "voice.route",
    "system.info",
    "reminder.set",
    "reminder.list",
    "mcp.call",
}


def _normalize_step(
    raw: Mapping[str, Any], index: int, *, allowed: set[str] | None = None
) -> dict[str, Any]:
    step = dict(raw)
    step.setdefault("id", f"s{index + 1}")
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
        raise ValueError("depends_on must be a list")  # noqa: TRY004 -- schema validation uses ValueError consistently
    if not isinstance(step.get("input", {}), dict):
        raise ValueError("input must be an object")  # noqa: TRY004 -- schema validation uses ValueError consistently
    return {
        "id": str(step["id"]),
        "capability": cap,
        "resource": str(step.get("resource", "*")),
        "depends_on": list(step.get("depends_on", [])),
        "idempotent": bool(step.get("idempotent", True)),
        "input": dict(step.get("input", {})),
    }


def validate_plan(
    obj: Any, *, max_steps: int = 5, allowed_capabilities: set[str] | None = None
) -> dict[str, Any]:
    require_keys(obj, ["steps"])
    steps_raw = obj["steps"]
    if not isinstance(steps_raw, list) or not steps_raw:
        raise ValueError("steps must be a non-empty list")
    steps = [_normalize_step(s, i, allowed=allowed_capabilities) for i, s in enumerate(steps_raw)]
    # validate DAG (and max steps)
    dag_steps = [
        tasks.Step(
            id=str(s["id"]),
            capability=str(s["capability"]),
            resource=str(s.get("resource", "*")),
            depends_on=tuple(s.get("depends_on") or ()),
            idempotent=bool(s.get("idempotent", True)),
            input=dict(s.get("input") or {}),
        )
        for s in steps
    ]
    tasks.validate_dag(dag_steps, max_steps=max_steps)
    return {"steps": steps}


def rule_plan(instruction: str, *, allowed_capabilities: set[str] | None = None) -> dict[str, Any]:
    lower = instruction.lower()
    allowed = set(allowed_capabilities) if allowed_capabilities else set(ALLOWED_CAPABILITIES)

    def _can(cap: str) -> bool:
        return cap in allowed

    _open_rev = re.match(r"([a-z][a-z ]{1,30}?)\s+kholo\s*$", lower)
    _open_fwd = re.match(r"(?:open|kholo)\s+([a-z][a-z ]{1,30}?)\s*$", lower)
    _open_m = _open_rev or _open_fwd
    _open_name = _open_m.group(1).strip() if _open_m else ""
    _KNOWN_OPEN = {
        "chrome",
        "google chrome",
        "notepad",
        "calculator",
        "calc",
        "vscode",
        "code",
        "explorer",
        "files",
        "whatsapp",
        "telegram",
        "spotify",
        "discord",
        "paint",
        "wordpad",
        "terminal",
        "settings",
        "edge",
        "firefox",
        "vlc",
        "github desktop",
    }

    voice_clean_prefixes = (
        "dictate ",
        "voice clean ",
        "clean transcript",
        "clean this:",
        "transcribe ",
    )
    if any(lower.startswith(p) for p in voice_clean_prefixes) and _can("voice.clean"):
        rest = instruction
        for pfx in voice_clean_prefixes:
            if lower.startswith(pfx):
                rest = instruction[len(pfx) :].lstrip(" :")
                break
        steps: list[dict[str, Any]] = [
            {
                "id": "s1",
                "capability": "voice.clean",
                "resource": "voice:dictation",
                "input": {"text": rest},
            }
        ]
    elif lower.startswith("voice route ") and _can("voice.route"):
        steps = [
            {
                "id": "s1",
                "capability": "voice.route",
                "resource": "voice:dictation",
                "input": {"text": instruction[len("voice route ") :].strip()},
            }
        ]
    elif (
        "::" in instruction
        and any(
            w in lower.split("::", 1)[0]
            for w in (
                "shorter",
                "longer",
                "bullet",
                "formal",
                "friendlier",
                "polite",
                "heading",
                "title",
                "summar",
            )
        )
        and _can("voice.edit")
    ):
        left, right = instruction.split("::", 1)
        steps = [
            {
                "id": "s1",
                "capability": "voice.edit",
                "resource": "voice:selected-text",
                "input": {"instruction": left.strip(), "text": right.strip()},
            }
        ]
    elif any(
        lower.startswith(pfx)
        for pfx in (
            "make this shorter:",
            "make this longer:",
            "make this formal:",
            "make this friendlier:",
            "turn this into bullets:",
        )
    ) and _can("voice.edit"):
        left, right = instruction.split(":", 1)
        steps = [
            {
                "id": "s1",
                "capability": "voice.edit",
                "resource": "voice:selected-text",
                "input": {"instruction": left.strip(), "text": right.strip()},
            }
        ]
    elif lower in {"list windows", "show windows", "windows"} and _can("app.action"):
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:desktop",
                "input": {"action": "list_windows", "args": {}},
            }
        ]
    elif lower in {"screenshot", "take screenshot", "screen capture"} and _can("app.action"):
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:screen",
                "input": {"action": "screenshot", "args": {}},
            }
        ]
    elif lower in {"screen info", "screen size"} and _can("app.action"):
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:screen",
                "input": {"action": "screen_info", "args": {}},
            }
        ]
    elif (
        "youtube" in lower
        and any(w in lower for w in ("play", "chalao", "bajao"))
        and _can("app.action")
    ):
        q = instruction.strip()
        q = re.sub(r"(?i)^play\s+", "", q)
        q = re.sub(r"(?i)^youtube\s+(par\s+)?", "", q)
        q = re.sub(r"(?i)\s+on\s+youtube\s*$", "", q)
        q = re.sub(r"(?i)\s+(chalao|bajao)\s*$", "", q)
        q = re.sub(r"(?i)^play\s+", "", q).strip() or "lofi music"
        url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q)
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:url",
                "input": {"action": "open_url", "args": {"url": url}},
            }
        ]
    elif any(
        lower.startswith(pfx)
        for pfx in (
            "copy karo:",
            "copy to clipboard:",
            "clipboard me likho:",
            "clipboard me daalo:",
            "yeh copy karo:",
        )
    ) and _can("app.action"):
        text = instruction.split(":", 1)[1].strip() if ":" in instruction else ""
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:desktop",
                "input": {"action": "clipboard_write", "args": {"text": text}},
            }
        ]
    elif (
        "timer" in lower
        and reminder_mod.parse_delay_seconds(instruction) is not None
        and _can("reminder.set")
    ):
        steps = [
            {
                "id": "s1",
                "capability": "reminder.set",
                "resource": "reminder:pending",
                "input": {
                    "text": "Timer khatam!",
                    "delay_seconds": reminder_mod.parse_delay_seconds(instruction),
                },
            }
        ]
    elif any(
        p in lower
        for p in (
            "screen par kya hai",
            "screen padho",
            "read my screen",
            "what is on my screen",
            "screen dikhao",
            "screen par dikh",
        )
    ) and _can("app.action"):
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:screen",
                "input": {"action": "read_screen", "args": {}},
            }
        ]
    elif any(p in lower for p in ("screenshot lo", "screenshot nikalo", "screen shot lo")) and _can(
        "app.action"
    ):
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:screen",
                "input": {"action": "screenshot", "args": {}},
            }
        ]
    elif any(
        lower.startswith(pfx)
        for pfx in ("yeh type karo:", "type karo:", "type this:", "likho yeh:")
    ) and _can("app.action"):
        _txt = instruction.split(":", 1)[1].strip() if ":" in instruction else ""
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:desktop",
                "input": {"action": "type_text", "args": {"text": _txt}},
            }
        ]
    elif _open_name in _KNOWN_OPEN and _can("app.action"):
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": f"app:{_open_name}",
                "input": {"action": "open_app", "args": {"app": _open_name}},
            }
        ]
    elif (
        _can("workspace.write")
        and (_py_m := re.search(r"([\w\-]+\.py)\b", lower))
        and any(p in lower for p in ("test file banao", "tests banao", "test banao"))
    ):
        _p = _py_m.group(1)
        _path = (
            _p
            if _p.startswith("tests/")
            else ("tests/" + _p if _p.startswith("test_") else "tests/test_" + _p)
        )
        _content = '"""Victus local coding: auto-generated test file."""\n\n\ndef test_placeholder():\n    assert True\n'
        steps = [
            {
                "id": "s1",
                "capability": "workspace.write",
                "resource": f"workspace:{_path}",
                "input": {"path": _path, "content": _content},
            }
        ]
    elif (
        _can("workspace.write")
        and (_py_m := re.search(r"([\w\-]+\.py)\b", lower))
        and any(p in lower for p in ("python file", "py file"))
        and any(w in lower for w in ("banao", "create", "nayi", "new"))
    ):
        _path = _py_m.group(1)
        _content = '"""Victus local coding: auto-generated script."""\n\n\ndef main():\n    pass\n\n\nif __name__ == "__main__":\n    main()\n'
        steps = [
            {
                "id": "s1",
                "capability": "workspace.write",
                "resource": f"workspace:{_path}",
                "input": {"path": _path, "content": _content},
            }
        ]
    elif (
        _can("workspace.write")
        and "function" in lower
        and any(w in lower for w in ("banao", "likho", "create"))
    ):
        _fm = re.search(r"([a-zA-Z_]\w*)\s+function\s+(?:banao|likho)", instruction) or re.search(
            r"function\s+(?:banao\s+de\s+|banao\s+|likho\s+)?([a-zA-Z_]\w*)", instruction
        )
        _fn = _fm.group(1) if _fm else ""
        if _fn and _fn.lower() not in {"banao", "likho", "create", "function"}:
            _content = f'def {_fn}():\n    """TODO: {_fn} implement karo."""\n    raise NotImplementedError\n'
            steps = [
                {
                    "id": "s1",
                    "capability": "workspace.write",
                    "resource": f"workspace:{_fn}.py",
                    "input": {"path": f"{_fn}.py", "content": _content},
                }
            ]
        else:
            steps = [
                {
                    "id": "s1",
                    "capability": "workspace.write",
                    "resource": "workspace:script.py",
                    "input": {"path": "script.py", "content": "def main():\n    pass\n"},
                }
            ]
    elif lower in {
        "lock my pc",
        "lock pc",
        "lock my laptop",
        "pc lock karo",
        "laptop lock karo",
        "lock karo",
        "pc lock kar do",
    } and _can("app.action"):
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:desktop",
                "input": {"action": "lock_pc", "args": {}},
            }
        ]
    elif "clipboard" in lower and _can("app.action"):
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:desktop",
                "input": {"action": "clipboard_read", "args": {}},
            }
        ]
    elif any(
        p in lower
        for p in (
            "system status",
            "pc status",
            "laptop status",
            "system info",
            "battery batao",
            "kitna ram",
            "ram kitna",
            "storage batao",
            "disk batao",
            "cpu batao",
        )
    ) and _can("system.info"):
        steps = [{"id": "s1", "capability": "system.info", "resource": "system:info", "input": {}}]
    elif any(p in lower for p in ("my reminders", "list reminders", "pending reminders")) and _can(
        "reminder.list"
    ):
        steps = [
            {"id": "s1", "capability": "reminder.list", "resource": "reminder:pending", "input": {}}
        ]
    elif reminder_mod.is_reminder_intent(instruction) and _can("reminder.set"):
        steps = [
            {
                "id": "s1",
                "capability": "reminder.set",
                "resource": "reminder:pending",
                "input": {
                    "text": reminder_mod.extract_reminder_text(instruction),
                    "delay_seconds": reminder_mod.parse_delay_seconds(instruction),
                },
            }
        ]
    elif lower.startswith("open ") and _can("app.action") and not lower.startswith("open file "):
        target = instruction[5:].strip()
        target_lower = target.lower()
        url_shortcuts = {
            "github": "https://github.com",
            "youtube": "https://www.youtube.com",
            "google": "https://www.google.com",
            "gmail": "https://mail.google.com",
            "chatgpt": "https://chatgpt.com",
        }
        if target_lower.startswith(("http://", "https://")):
            steps = [
                {
                    "id": "s1",
                    "capability": "app.action",
                    "resource": "app:url",
                    "input": {"action": "open_url", "args": {"url": target}},
                }
            ]
        elif target_lower in url_shortcuts:
            steps = [
                {
                    "id": "s1",
                    "capability": "app.action",
                    "resource": "app:url",
                    "input": {"action": "open_url", "args": {"url": url_shortcuts[target_lower]}},
                }
            ]
        elif (
            "." in target_lower
            and " " not in target_lower
            and not any(
                target_lower.endswith(ext)
                for ext in (
                    ".py",
                    ".md",
                    ".txt",
                    ".json",
                    ".toml",
                    ".html",
                    ".js",
                    ".ts",
                    ".css",
                    ".yml",
                    ".yaml",
                    ".exe",
                    ".lnk",
                )
            )
        ):
            # domain-like target, e.g. github.com/foo
            url = "https://" + target
            steps = [
                {
                    "id": "s1",
                    "capability": "app.action",
                    "resource": "app:url",
                    "input": {"action": "open_url", "args": {"url": url}},
                }
            ]
        elif target and not any(
            target_lower.endswith(ext)
            for ext in (
                ".py",
                ".md",
                ".txt",
                ".json",
                ".toml",
                ".html",
                ".js",
                ".ts",
                ".css",
                ".yml",
                ".yaml",
            )
        ):
            steps = [
                {
                    "id": "s1",
                    "capability": "app.action",
                    "resource": f"app:{target}",
                    "input": {"action": "open_app", "args": {"app": target}},
                }
            ]
        elif _can("workspace.read"):
            steps = [
                {
                    "id": "s1",
                    "capability": "workspace.read",
                    "resource": f"workspace:{target}",
                    "input": {"path": target},
                }
            ]
        else:
            steps = [
                {
                    "id": "s1",
                    "capability": "app.action",
                    "resource": f"app:{target}",
                    "input": {"action": "open_app", "args": {"app": target}},
                }
            ]
    elif lower.startswith("focus ") and _can("app.action"):
        title = instruction.split(" ", 1)[1].strip() if " " in instruction else ""
        title = title.removeprefix("window ").strip()
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:desktop",
                "input": {"action": "focus_window", "args": {"title": title}},
            }
        ]
    elif lower.startswith("hotkey ") and _can("app.action"):
        keys = instruction.split(" ", 1)[1].strip().lower()
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:desktop",
                "input": {"action": "hotkey", "args": {"keys": keys}},
            }
        ]
    elif lower.startswith("type ") and _can("app.action") and "::" in instruction:
        # format: type <title>::<text>  OR type :: <text>
        rest = instruction.split(" ", 1)[1]
        title, text = rest.split("::", 1)
        args = {"text": text}
        if title.strip():
            args["title"] = title.strip()
        steps = [
            {
                "id": "s1",
                "capability": "app.action",
                "resource": "app:desktop",
                "input": {"action": "type_text", "args": args},
            }
        ]
    elif lower.startswith("read ") and _can("workspace.read"):
        path = instruction[5:].strip()
        steps = [
            {
                "id": "s1",
                "capability": "workspace.read",
                "resource": f"workspace:{path}",
                "input": {"path": path},
            }
        ]
    elif (lower.startswith("list ") or lower == "list") and _can("workspace.list"):
        path = instruction[5:].strip() or "."
        steps = [
            {
                "id": "s1",
                "capability": "workspace.list",
                "resource": f"workspace:{path}",
                "input": {"path": path},
            }
        ]
    elif (
        lower.startswith("search ")
        and _can("workspace.search")
        and not any(w in lower for w in ("web ", "online ", "internet ", "news "))
    ):
        query = instruction[7:].strip()
        steps = [
            {
                "id": "s1",
                "capability": "workspace.search",
                "resource": "workspace:.",
                "input": {"query": query, "path": "."},
            }
        ]
    elif lower.startswith(("patch ", "replace ")) and _can("workspace.patch"):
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
            old_text = old_text.removeprefix(" ")
            old_text = old_text.removeprefix("\n")
            new_text = new_text.removeprefix(" ")
            new_text = new_text.removeprefix("\n")
        steps = [
            {
                "id": "s1",
                "capability": "workspace.patch",
                "resource": f"workspace:{path}",
                "input": {"path": path, "old": old_text, "new": new_text},
            }
        ]
    elif lower.startswith("write ") and _can("workspace.write"):
        rest = instruction[6:]
        if "::" in rest:
            path, content = rest.split("::", 1)
            path, content = path.strip(), content.lstrip()
        else:
            path, content = rest.strip(), ""
        steps = [
            {
                "id": "s1",
                "capability": "workspace.write",
                "resource": f"workspace:{path}",
                "input": {"path": path, "content": content},
            }
        ]
    elif lower in {"test", "tests", "run tests", "run pytest", "pytest"} and _can("command.run"):
        steps = [
            {
                "id": "s1",
                "capability": "command.run",
                "resource": "workspace:.",
                "input": {"command": "python -m pytest -q"},
            }
        ]
    elif lower in {"lint", "run lint", "ruff"} and _can("command.run"):
        steps = [
            {
                "id": "s1",
                "capability": "command.run",
                "resource": "workspace:.",
                "input": {"command": "python -m ruff check ."},
            }
        ]
    elif lower.startswith("run ") and _can("command.run"):
        cmd = instruction[4:].strip()
        # convenience normalization
        if cmd.lower() in {"tests", "test", "pytest"}:
            cmd = "python -m pytest -q"
        steps = [
            {
                "id": "s1",
                "capability": "command.run",
                "resource": "workspace:.",
                "input": {"command": cmd},
            }
        ]
    elif "publish" in lower and _can("social.publish"):
        steps = []
        if _can("research.fetch"):
            steps.append(
                {
                    "id": "s1",
                    "capability": "research.fetch",
                    "resource": "https://example.com",
                    "input": {"q": instruction},
                }
            )
            steps.append(
                {
                    "id": "s2",
                    "capability": "social.publish",
                    "resource": "instagram:axonix",
                    "depends_on": ["s1"],
                    "idempotent": False,
                    "input": {"text": instruction},
                }
            )
        else:
            steps.append(
                {
                    "id": "s1",
                    "capability": "social.publish",
                    "resource": "instagram:axonix",
                    "idempotent": False,
                    "input": {"text": instruction},
                }
            )
    elif ("render" in lower or "video" in lower or "reel" in lower) and _can("media.render"):
        steps = []
        if _can("research.fetch"):
            steps.append(
                {
                    "id": "s1",
                    "capability": "research.fetch",
                    "resource": "https://example.com",
                    "input": {"q": instruction},
                }
            )
            steps.append(
                {
                    "id": "s2",
                    "capability": "media.render",
                    "resource": "exports/reel.mp4",
                    "depends_on": ["s1"],
                    "input": {"prompt": instruction},
                }
            )
        else:
            steps.append(
                {
                    "id": "s1",
                    "capability": "media.render",
                    "resource": "exports/reel.mp4",
                    "input": {"prompt": instruction},
                }
            )
    else:
        # default research/coding fallback
        researchy = any(
            w in lower
            for w in (
                "research",
                "find",
                "latest",
                "news",
                "who is",
                "what is",
                "how to",
                "look up",
                "compare",
                "explain",
                "search web",
            )
        )
        if _can("research.fetch") and (researchy or not _can("workspace.search")):
            steps = [
                {
                    "id": "s1",
                    "capability": "research.fetch",
                    "resource": "https://duckduckgo.com/",
                    "input": {"q": instruction},
                }
            ]
        elif _can("workspace.search"):
            steps = [
                {
                    "id": "s1",
                    "capability": "workspace.search",
                    "resource": "workspace:.",
                    "input": {"query": instruction, "path": "."},
                }
            ]
        elif _can("workspace.list"):
            steps = [
                {
                    "id": "s1",
                    "capability": "workspace.list",
                    "resource": "workspace:.",
                    "input": {"path": "."},
                }
            ]
        else:
            # last resort: use any allowed capability
            cap = min(allowed)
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
    return cast(
        dict[str, Any],
        gateway.structured(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            department=department,
            validate=lambda obj: validate_plan(obj, allowed_capabilities=allowed),
            attempts=2,
        ),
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
            plan = gateway_plan(
                instruction,
                gateway=gateway,
                model=model,
                allowed_capabilities=allowed,
                agent_name=agent_name,
                context=context,
            )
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


# ---------------------------------------------------------------------------
# Hierarchical planning (Phase 5): GOAL -> MISSIONs -> step DAGs.
# Har mission apna chhota DAG hai (max 5 steps); missions sequence me chalte
# hain (agla mission pichhle ke last step par depend karta hai). Flattened
# steps ek hi task me execute hote hain — isliye approval pause/resume aur
# event-fold recovery bilkul waise hi kaam karte hain jaise flat plans par.
# Mission grouping step-id prefix (m1.s1) aur task payload metadata se milti hai.
# ---------------------------------------------------------------------------

MAX_MISSIONS = 5
MAX_STEPS_PER_MISSION = 5
MAX_TOTAL_STEPS = 25


def validate_hierarchical(
    goal: str,
    missions_raw: list[dict[str, Any]],
    *,
    allowed_capabilities: set[str] | None = None,
) -> dict[str, Any]:
    """Missions ko validate karke ek flattened, DAG-valid plan banao."""
    if not isinstance(missions_raw, list) or not missions_raw:
        raise ValueError("hierarchical plan needs at least one mission")
    if len(missions_raw) > MAX_MISSIONS:
        raise ValueError(f"too many missions ({len(missions_raw)} > max {MAX_MISSIONS})")
    flat: list[dict[str, Any]] = []
    missions: list[dict[str, Any]] = []
    prev_last: str | None = None
    for i, mraw in enumerate(missions_raw):
        if (
            not isinstance(mraw, dict)
            or not isinstance(mraw.get("steps"), list)
            or not mraw["steps"]
        ):
            raise ValueError(f"mission {i + 1} has no steps")
        if len(mraw["steps"]) > MAX_STEPS_PER_MISSION:
            raise ValueError(
                f"mission {i + 1} has {len(mraw['steps'])} steps (max {MAX_STEPS_PER_MISSION})"
            )
        validated = validate_plan(
            {"steps": mraw["steps"]},
            max_steps=MAX_STEPS_PER_MISSION,
            allowed_capabilities=allowed_capabilities,
        )["steps"]
        prefix = f"m{i + 1}"
        id_map = {str(s["id"]): f"{prefix}.{s['id']}" for s in validated}
        step_ids: list[str] = []
        for j, s in enumerate(validated):
            ns = dict(s)
            ns["id"] = id_map[str(s["id"])]
            deps = [id_map.get(str(d), str(d)) for d in s.get("depends_on", [])]
            if j == 0 and prev_last is not None:
                deps = [prev_last, *deps]
            ns["depends_on"] = deps
            flat.append(ns)
            step_ids.append(ns["id"])
        if step_ids:
            prev_last = step_ids[-1]
        missions.append(
            {
                "id": prefix,
                "title": str(mraw.get("title") or f"Mission {i + 1}")[:120],
                "step_ids": step_ids,
            }
        )
    checked = validate_plan(
        {"steps": flat},
        max_steps=MAX_TOTAL_STEPS,
        allowed_capabilities=allowed_capabilities,
    )
    return {
        "goal": goal,
        "missions": missions,
        "steps": checked["steps"],
        "budget": {
            "max_missions": MAX_MISSIONS,
            "max_steps_per_mission": MAX_STEPS_PER_MISSION,
            "max_total_steps": MAX_TOTAL_STEPS,
        },
    }


def hierarchical_plan(
    instruction: str,
    *,
    gateway: Gateway | None = None,
    model: str | None = None,
    allowed_capabilities: set[str] | None = None,
    agent_name: str | None = None,
    context: str = "",
) -> dict[str, Any] | None:
    """Complex multi-clause instruction ko missions me todo; single ho to None.

    Har clause apna plan banta hai (gateway ho to wahi, warna rules) — har
    mission phir bhi ≤5 steps ke validated DAG se guzarta hai.
    """
    clauses = cognitive.split_clauses(instruction)
    if len(clauses) < 2:
        return None
    missions_raw: list[dict[str, Any]] = []
    sources: list[str] = []
    for clause in clauses[:MAX_MISSIONS]:
        sub = make_plan(
            clause,
            gateway=gateway,
            model=model,
            allowed_capabilities=allowed_capabilities,
            agent_name=agent_name,
            context=context,
        )
        sources.append(str(sub.get("source", "rule")))
        missions_raw.append({"title": clause, "steps": sub["steps"]})
    out = validate_hierarchical(
        instruction.strip(), missions_raw, allowed_capabilities=allowed_capabilities
    )
    out["source"] = (
        "hierarchical_gateway" if any(s == "gateway" for s in sources) else "hierarchical_rule"
    )
    out["model"] = model
    return out
