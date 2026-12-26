"""Skill registry (backend-only). Used to route work and shape prompts.

No secrets, no exploit tooling, no tracking/spy capabilities.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    keywords: tuple[str, ...] = ()
    allowed_capabilities: tuple[str, ...] = ()


SKILLS: dict[str, Skill] = {
    "software_engineering": Skill(
        name="software_engineering",
        description="Advanced software engineering: architecture, APIs, refactors, debugging, testing, performance, code review.",
        keywords=("code", "bug", "fix", "refactor", "api", "backend", "frontend", "test", "debug", "architecture", "design", "software", "app", "feature", "implement"),
        allowed_capabilities=("workspace.read", "workspace.search", "workspace.write", "workspace.patch", "command.run"),
    ),
    "cybersecurity_defensive": Skill(
        name="cybersecurity_defensive",
        description="Defensive/ethical cybersecurity: secure coding, threat modeling, hardening, dependency risk review, auth/config review, incident checklists.",
        keywords=("security", "secure", "vulnerability", "owasp", "threat", "hardening", "auth", "encryption", "secrets", "cve", "audit", "pentest checklist"),
        allowed_capabilities=("workspace.read", "workspace.search", "command.run"),
    ),
    "education": Skill(
        name="education",
        description="Teaching and learning: explain concepts, step-by-step tutoring, study plans, quizzes, examples.",
        keywords=("teach", "explain", "learn", "study", "tutorial", "guide", "what is", "how does", "quiz", "practice", "exam"),
        allowed_capabilities=(),
    ),
    "research": Skill(
        name="research",
        description="Research and up-to-date information lookup using allowed sources/tools.",
        keywords=("search", "find", "latest", "news", "compare", "best", "docs", "documentation", "who is", "current"),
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
        keywords=("dictate", "dictation", "transcript", "transcribe", "voice note", "speech to text", "speech-to-text", "make this shorter", "turn this into bullets"),
        allowed_capabilities=("voice.clean", "voice.edit", "voice.route"),
    ),
    "automation": Skill(
        name="automation",
        description="Safe local automation: files, commands, desktop actions with approval.",
        keywords=("open", "click", "type", "screenshot", "window", "whatsapp", "chrome", "github", "automate"),
        allowed_capabilities=("app.action", "command.run", "workspace.write", "workspace.patch"),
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
    if not scored:
        return [SKILLS["planning"], SKILLS["software_engineering"]]
    return [s for _, s in scored[:limit]]


def skill_names(text: str) -> list[str]:
    return [s.name for s in detect_skills(text)]


def skills_prompt(text: str) -> str:
    picked = detect_skills(text)
    lines = ["Relevant skills:"]
    for s in picked:
        lines.append(f"- {s.name}: {s.description}")
    return "\n".join(lines)
