"""Skill registry (backend-only). Used to route work and shape prompts.

No secrets, no exploit tooling, no tracking/spy capabilities.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    keywords: tuple[str, ...] = ()
    allowed_capabilities: tuple[str, ...] = ()


DISABLED_SKILLS: set[str] = set()
"""User-disabled skill names (in-memory; service persists + reapplies)."""


def validate_capabilities(caps: Iterable[str]) -> tuple[str, ...]:
    """Keep only kernel-registered capabilities, deduped, order preserved.

    A skill/plugin can never declare authority the kernel does not have:
    unknown capability strings are dropped here, at declaration time.
    Lazy planner import avoids a module cycle (planner -> gateway ...).
    """
    from .planner import ALLOWED_CAPABILITIES

    out: list[str] = []
    for cap in caps:
        c = str(cap)
        if c in ALLOWED_CAPABILITIES and c not in out:
            out.append(c)
    return tuple(out)


def unknown_capabilities(caps: Iterable[str]) -> list[str]:
    from .planner import ALLOWED_CAPABILITIES

    return [str(c) for c in caps if str(c) not in ALLOWED_CAPABILITIES]


def set_skill_enabled(name: str, enabled: bool) -> bool:
    """Enable/disable a skill. Returns False for unknown skill names."""
    if name not in SKILLS:
        return False
    if enabled:
        DISABLED_SKILLS.discard(name)
    else:
        DISABLED_SKILLS.add(name)
    return True


def is_skill_enabled(name: str) -> bool:
    return name not in DISABLED_SKILLS


def skill_report() -> list[dict[str, Any]]:
    return [
        {
            "name": s.name,
            "description": s.description,
            "capabilities": list(s.allowed_capabilities),
            "unknown_capabilities": unknown_capabilities(s.allowed_capabilities),
            "enabled": s.name not in DISABLED_SKILLS,
            "plugin": ":" in s.name,
        }
        for s in SKILLS.values()
    ]


SKILLS: dict[str, Skill] = {
    "software_engineering": Skill(
        name="software_engineering",
        description="Advanced software engineering: architecture, APIs, refactors, debugging, testing, performance, code review.",
        keywords=(
            "code",
            "bug",
            "fix",
            "refactor",
            "api",
            "backend",
            "frontend",
            "test",
            "debug",
            "architecture",
            "design",
            "software",
            "app",
            "feature",
            "implement",
        ),
        allowed_capabilities=(
            "workspace.read",
            "workspace.search",
            "workspace.write",
            "workspace.patch",
            "command.run",
        ),
    ),
    "cybersecurity_defensive": Skill(
        name="cybersecurity_defensive",
        description="Defensive/ethical cybersecurity: secure coding, threat modeling, hardening, dependency risk review, auth/config review, incident checklists.",
        keywords=(
            "security",
            "secure",
            "vulnerability",
            "owasp",
            "threat",
            "hardening",
            "auth",
            "encryption",
            "secrets",
            "cve",
            "audit",
            "pentest checklist",
        ),
        allowed_capabilities=("workspace.read", "workspace.search", "command.run"),
    ),
    "education": Skill(
        name="education",
        description="Teaching and learning: explain concepts, step-by-step tutoring, study plans, quizzes, examples.",
        keywords=(
            "teach",
            "explain",
            "learn",
            "study",
            "tutorial",
            "guide",
            "what is",
            "how does",
            "quiz",
            "practice",
            "exam",
        ),
        allowed_capabilities=(),
    ),
    "research": Skill(
        name="research",
        description="Research and up-to-date information lookup using allowed sources/tools.",
        keywords=(
            "search",
            "find",
            "latest",
            "news",
            "compare",
            "best",
            "docs",
            "documentation",
            "who is",
            "current",
        ),
        allowed_capabilities=(),
    ),
    "planning": Skill(
        name="planning",
        description="Break goals into safe executable steps, multi-task sequencing, dependency-aware plans.",
        keywords=("plan", "roadmap", "steps", "organize", "multi task", "multitask", "schedule"),
        allowed_capabilities=(),
    ),
    "voice_dictation": Skill(
        name="voice_dictation",
        description="Voice dictation: clean raw speech transcripts (filler removal, punctuation, vocabulary spelling), edit-mode rewrites of selected text, voice macros and spoken routing to apps/search. Local-first, no audio stored.",
        keywords=(
            "dictate",
            "dictation",
            "transcript",
            "transcribe",
            "voice note",
            "speech to text",
            "speech-to-text",
            "make this shorter",
            "turn this into bullets",
        ),
        allowed_capabilities=("voice.clean", "voice.edit", "voice.route"),
    ),
    "automation": Skill(
        name="automation",
        description="Safe local automation: files, commands, desktop actions with approval.",
        keywords=(
            "open",
            "click",
            "type",
            "screenshot",
            "window",
            "whatsapp",
            "chrome",
            "github",
            "automate",
        ),
        allowed_capabilities=("app.action", "command.run", "workspace.write", "workspace.patch"),
    ),
    "pc_care": Skill(
        name="pc_care",
        description="PC care (OpenUltron/JARVIS-style instant commands): system status, RAM/CPU/disk/battery/uptime, top processes — no AI needed.",
        keywords=(
            "system status",
            "pc status",
            "laptop status",
            "ram",
            "battery",
            "cpu",
            "disk",
            "storage",
            "uptime",
            "process",
            "system info",
        ),
        allowed_capabilities=("system.info",),
    ),
    "reminders": Skill(
        name="reminders",
        description="Reminders and timers: 'remind me in 10 minutes to ...', list/cancel pending reminders. Local only.",
        keywords=("remind", "reminder", "timer", "alarm", "yaad dila"),
        allowed_capabilities=("reminder.set", "reminder.list"),
    ),
    "mcp_tools": Skill(
        name="mcp_tools",
        description="MCP tools: bahar ke MCP servers (data/mcp_servers.json) ke tools use karo — har call approval-gated (isair/jarvis-style).",
        keywords=("mcp", "mcp tools", "mcp server"),
        allowed_capabilities=("mcp.call",),
    ),
}


def detect_skills(text: str, *, limit: int = 4) -> list[Skill]:
    t = (text or "").lower()
    scored: list[tuple[int, Skill]] = []
    for skill in SKILLS.values():
        score = sum(1 for kw in skill.keywords if kw in t)
        if score:
            scored.append((score, skill))
    scored.sort(key=lambda x: (-x[0], x[0]))
    picked = [s for _, s in scored[:limit] if s.name not in DISABLED_SKILLS]
    if picked:
        return picked
    fallback = [
        SKILLS[n]
        for n in ("planning", "software_engineering")
        if n in SKILLS and n not in DISABLED_SKILLS
    ]
    if fallback:
        return fallback
    return [s for s in SKILLS.values() if s.name not in DISABLED_SKILLS][:1]


def skill_names(text: str) -> list[str]:
    return [s.name for s in detect_skills(text)]


def skills_prompt(text: str) -> str:
    picked = detect_skills(text)
    lines = ["Relevant skills:"]
    for s in picked:
        lines.append(f"- {s.name}: {s.description}")
    return "\n".join(lines)


def load_plugin_skills(directory: str | Path) -> list[str]:
    """Drop-in skill plugins: famous-repo skills Victus ke andar install karo.

    *directory* ke har ``*.py`` file me ``PLUGIN_SKILLS`` (dicts ki list:
    name/description/keywords/allowed_capabilities) ya ``register_skills()``
    (Skill/dict list return kare) hona chahiye. Names ``<file>:<name>``
    namespace me merge hote hain taaki collisions na hon. Broken files skip.
    Sirf trusted directories se load karo — plugin files Python code hain
    (repo install karna = uska code chalana). Default me loader OFF hai;
    service sirf ``VICTUS_ENABLE_PLUGINS=1`` par autoload karta hai.
    """
    import importlib.util
    from pathlib import Path

    loaded: list[str] = []
    root = Path(directory)
    if not root.is_dir():
        return loaded
    for path in sorted(root.glob("*.py")):
        if path.name.startswith("_"):
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"victus_plugin_{path.stem}", path)
            if spec is None or spec.loader is None:
                continue
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            items = list(getattr(mod, "PLUGIN_SKILLS", []) or [])
            reg = getattr(mod, "register_skills", None)
            if callable(reg):
                items.extend(list(reg() or []))
        except Exception:
            continue
        for item in items:
            try:
                if isinstance(item, Skill):
                    name, desc = item.name, item.description
                    kws = [str(k) for k in item.keywords]
                    caps = list(validate_capabilities(str(c) for c in item.allowed_capabilities))
                elif isinstance(item, dict):
                    name = str(item.get("name") or "")
                    desc = str(item.get("description") or "")
                    kws = [str(k) for k in (item.get("keywords") or [])]
                    caps = list(
                        validate_capabilities(
                            str(c) for c in (item.get("allowed_capabilities") or [])
                        )
                    )
                else:
                    continue
                if not re.fullmatch(r"[a-z0-9_-]+", name or ""):
                    continue
                full = f"{path.stem}:{name}"
                SKILLS[full] = Skill(
                    name=full,
                    description=desc,
                    keywords=tuple(kws),
                    allowed_capabilities=tuple(caps),
                )
                loaded.append(full)
            except Exception:
                continue
    return loaded
