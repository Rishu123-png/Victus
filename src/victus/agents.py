"""Specialist agent registry and routing.

Victus Core is the boss/orchestrator. It routes work to specialist agents.
Agents do not bypass the kernel/executor; they only define scope and planning hints.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class AgentSpec:
    name: str
    title: str
    description: str
    capabilities: tuple[str, ...]


AGENTS: dict[str, AgentSpec] = {
    "boss": AgentSpec(
        name="boss",
        title="Victus Boss",
        description="Orchestrates intent, routing, approvals and final response.",
        capabilities=(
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
        ),
    ),
    "app": AgentSpec(
        name="app",
        title="App Control Agent",
        description="Laptop/app automation: open/focus/type/hotkey in allowed desktop apps (approval-gated).",
        capabilities=(
            "app.action",
            "system.info",
            "reminder.list",
            "workspace.list",
            "workspace.read",
            "workspace.search",
            "research.summarise",
        ),
    ),
    "coding": AgentSpec(
        name="coding",
        title="Coding Agent",
        description="Codebase work: read/search/patch/run tests/commands (controlled).",
        capabilities=(
            "workspace.list",
            "workspace.read",
            "workspace.search",
            "workspace.write",
            "workspace.patch",
            "command.run",
            "research.summarise",
        ),
    ),
    "research": AgentSpec(
        name="research",
        title="Research Agent",
        description="Research and synthesis: fetch/summarize information with citations.",
        capabilities=(
            "research.fetch",
            "research.summarise",
            "workspace.list",
            "workspace.read",
            "workspace.search",
            "workspace.write",
        ),
    ),
    "voice": AgentSpec(
        name="voice",
        title="Voice Dictation Agent",
        description="Voice dictation (Notype-inspired): clean raw transcripts, custom vocabulary spelling, edit-mode rewrites, macros and spoken routing. Local-first; no audio stored.",
        capabilities=(
            "voice.clean",
            "voice.edit",
            "voice.route",
            "research.fetch",
            "research.summarise",
            "app.action",
        ),
    ),
    "media": AgentSpec(
        name="media",
        title="Media Agent",
        description="Media/content workflows: research, render, publish drafts/actions.",
        capabilities=(
            "research.fetch",
            "research.summarise",
            "workspace.list",
            "workspace.read",
            "workspace.search",
            "workspace.write",
            "media.render",
            "social.publish",
        ),
    ),
}


def get_agent(name: str) -> AgentSpec:
    return AGENTS.get(name, AGENTS["boss"])


def list_agents() -> list[dict[str, Any]]:
    return [
        {
            "name": a.name,
            "title": a.title,
            "description": a.description,
            "capabilities": list(a.capabilities),
        }
        for a in AGENTS.values()
    ]


def route_instruction(instruction: str) -> AgentSpec:
    raw = instruction.strip()
    lower = raw.lower()

    # PC care + reminders (OpenUltron-style instant commands)
    if any(
        p in lower
        for p in (
            "system status",
            "pc status",
            "laptop status",
            "system info",
            "battery batao",
            "ram kitna",
            "kitna ram",
            "storage batao",
            "disk batao",
            "cpu batao",
            "uptime batao",
        )
    ):
        return AGENTS["app"]
    if "youtube" in lower and any(w in lower for w in ("play", "chalao", "bajao", "open")):
        return AGENTS["app"]
    if "clipboard" in lower or lower.startswith(("lock my", "lock pc", "pc lock", "laptop lock")):
        return AGENTS["app"]
    if "mausam" in lower or "weather" in lower:
        return AGENTS["research"]
    if "timer" in lower:
        return AGENTS["boss"]
    if "remind" in lower or "yaad dila" in lower or "yaad karna" in lower:
        return AGENTS["boss"]
    if any(
        p in lower
        for p in (
            "screen par kya hai",
            "screen padho",
            "screen par dikh",
            "type karo",
            "yeh type",
            "type this:",
        )
    ):
        return AGENTS["app"]

    # explicit local workspace/command intents -> coding
    coding_prefixes = ("read ", "list", "write ", "run ", "edit ", "patch ", "fix ", "refactor ")
    if lower.startswith(coding_prefixes):
        return AGENTS["coding"]
    if lower.startswith("search "):
        if any(
            w in lower
            for w in ("web ", "online ", "internet ", "news ", "latest ", "http://", "https://")
        ):
            return AGENTS["research"]
        return AGENTS["coding"]

    coding_keywords = (
        "code",
        "bug",
        "fix",
        "refactor",
        "test",
        "pytest",
        "ruff",
        "mypy",
        "git",
        "commit",
        "file",
        "folder",
        "function",
        "class",
        "error",
        "traceback",
        "implement",
        "patch",
        "workspace",
        "source",
        "repo",
        "repository",
        "debug",
        "failing",
        "broken",
        "compile",
        "build",
        "create",
        "make",
        "app",
        "api",
        "server",
        "ui",
        "dashboard",
        "feature",
    )
    research_keywords = (
        "research",
        "find out",
        "look up",
        "latest",
        "news",
        "compare",
        "what is",
        "who is",
        "explain",
        "summarize",
        "summary",
        "web",
        "article",
        "sources",
        "citation",
    )
    media_keywords = (
        "render",
        "video",
        "reel",
        "thumbnail",
        "image",
        "post",
        "publish",
        "instagram",
        "youtube",
        "social",
        "caption",
        "script",
    )
    app_keywords = (
        "open whatsapp",
        "open chrome",
        "open vscode",
        "open vs code",
        "open notepad",
        "open calculator",
        "open explorer",
        "open terminal",
        "open browser",
        "open app",
        "open github",
        "open youtube",
        "open google",
        "open gmail",
        "open url",
        "focus window",
        "type text",
        "type in",
        "hotkey",
        "press keys",
        "send message on whatsapp",
        "whatsapp message",
        "desktop app",
        "window",
        "screenshot",
        "screen capture",
        "click",
        "scroll",
        "mouse",
        "control screen",
        "open website",
        "open http",
        "open https",
    )

    voice_keywords = (
        "dictate",
        "dictation",
        "transcript",
        "transcribe",
        "voice note",
        "speech to text",
        "speech-to-text",
        "clean this transcript",
        "voice route",
        "make this shorter",
        "make this longer",
        "make it shorter",
        "make it longer",
        "turn this into",
        "rewrite this",
        "press enter",
    )
    score = {"coding": 0, "research": 0, "media": 0, "app": 0, "voice": 0}
    for k in voice_keywords:
        if k in lower:
            score["voice"] += 4
    for k in coding_keywords:
        if k in lower:
            score["coding"] += 2
    for k in research_keywords:
        if k in lower:
            score["research"] += 2
    for k in media_keywords:
        if k in lower:
            score["media"] += 2
    for k in app_keywords:
        if k in lower:
            score["app"] += 3

    # Strong signals
    if lower.startswith("run "):
        score["coding"] += 5
    if "http://" in lower or "https://" in lower:
        score["research"] += 2
    if "publish" in lower or "render" in lower:
        score["media"] += 3

    # Ambiguity: local "search <query>" (no web words) is coding/workspace
    if lower.startswith("search ") and not any(
        w in lower for w in ("web", "online", "internet", "news", "latest")
    ):
        score["coding"] += 3
    # strong app signals
    if lower.startswith(("open ", "focus ", "type ", "press ")) and any(
        w in lower
        for w in (
            "whatsapp",
            "chrome",
            "vscode",
            "vs code",
            "notepad",
            "calculator",
            "explorer",
            "terminal",
            "window",
            "app",
            "browser",
            "edge",
            "github",
            "youtube",
            "google",
            "gmail",
            "http://",
            "https://",
            "website",
        )
    ):
        score["app"] += 5
    if lower.startswith("open ") and ("http://" in lower or "https://" in lower):
        score["app"] += 8
    if lower in {
        "screenshot",
        "take screenshot",
        "screen capture",
        "screen info",
        "screen size",
        "list windows",
        "active window",
    }:
        score["app"] += 8
    # strong voice signals
    if lower.startswith(
        (
            "dictate",
            "dictation",
            "voice clean",
            "clean transcript",
            "transcribe",
            "voice note",
            "voice route",
        )
    ):
        score["voice"] += 8
    if any(
        p in lower
        for p in (
            "make this shorter",
            "make this longer",
            "turn this into bullets",
            "make this formal",
            "make this friendlier",
        )
    ):
        score["voice"] += 8

    best = max(score, key=lambda n: score[n])
    if score[best] == 0:
        # Fuzzy fallback: keyword phrases ke tokens se overlap — anjaan phrasing
        # bhi sahi agent tak pahuch sakta hai (default coding/research tabhi
        # jab koi strong token match na mile).
        _stop = {
            "the",
            "and",
            "for",
            "what",
            "kya",
            "hai",
            "ka",
            "ki",
            "ke",
            "ko",
            "me",
            "mein",
            "se",
            "par",
            "pe",
            "batao",
            "karo",
            "do",
            "is",
            "in",
            "on",
            "to",
            "of",
        }
        _inq = {
            tok for tok in re.findall(r"[a-z0-9]+", lower) if len(tok) >= 3 and tok not in _stop
        }
        _sets = {
            "coding": {tok for ph in coding_keywords for tok in re.findall(r"[a-z0-9]+", ph)},
            "research": {tok for ph in research_keywords for tok in re.findall(r"[a-z0-9]+", ph)},
            "media": {tok for ph in media_keywords for tok in re.findall(r"[a-z0-9]+", ph)},
            "app": {tok for ph in app_keywords for tok in re.findall(r"[a-z0-9]+", ph)},
            "voice": {tok for ph in voice_keywords for tok in re.findall(r"[a-z0-9]+", ph)},
        }
        _hits = {n: len(_inq & s) for n, s in _sets.items()}
        _top = max(_hits, key=lambda n: _hits[n])
        _shared = _inq & _sets[_top]
        _longest = max((len(tok) for tok in _shared), default=0)
        if _hits[_top] >= 2 or (_hits[_top] == 1 and _longest >= 6):
            return AGENTS[_top]
        return AGENTS["research"] if "?" in lower else AGENTS["coding"]
    # tie-breakers
    if best == "research" and score["research"] == score["coding"]:
        return AGENTS["coding"]
    # prefer app for explicit app commands
    if (
        best == "coding"
        and score["coding"] == score["app"]
        and lower.startswith(("open ", "focus ", "type ", "press "))
    ):
        return AGENTS["app"]
    return AGENTS[best]
