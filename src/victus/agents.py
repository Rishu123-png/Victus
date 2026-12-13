"""Specialist agent registry and routing.

Victus Core is the boss/orchestrator. It routes work to specialist agents.
Agents do not bypass the kernel/executor; they only define scope and planning hints.
"""

from __future__ import annotations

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

    # explicit local workspace/command intents -> coding
    coding_prefixes = ("read ", "list", "write ", "run ", "edit ", "patch ", "fix ", "refactor ")
    if lower.startswith(coding_prefixes):
        return AGENTS["coding"]
    if lower.startswith("search "):
        if any(w in lower for w in ("web ", "online ", "internet ", "news ", "latest ", "http://", "https://")):
            return AGENTS["research"]
        return AGENTS["coding"]

    coding_keywords = (
        "code", "bug", "fix", "refactor", "test", "pytest", "ruff", "mypy", "git", "commit",
        "file", "folder", "function", "class", "error", "traceback", "implement", "patch",
        "workspace", "source", "repo", "repository", "debug", "failing", "broken", "compile",
        "build", "create", "make", "app", "api", "server", "ui", "dashboard", "feature",
    )
    research_keywords = (
        "research", "find out", "look up", "latest", "news", "compare", "what is", "who is",
        "explain", "summarize", "summary", "web", "article", "sources", "citation",
    )
    media_keywords = (
        "render", "video", "reel", "thumbnail", "image", "post", "publish", "instagram",
        "youtube", "social", "caption", "script",
    )

    score = {"coding": 0, "research": 0, "media": 0}
    for k in coding_keywords:
        if k in lower:
            score["coding"] += 2
    for k in research_keywords:
        if k in lower:
            score["research"] += 2
    for k in media_keywords:
        if k in lower:
            score["media"] += 2

    # Strong signals
    if lower.startswith("run "):
        score["coding"] += 5
    if "http://" in lower or "https://" in lower:
        score["research"] += 2
    if "publish" in lower or "render" in lower:
        score["media"] += 3

    # Ambiguity: local "search <query>" (no web words) is coding/workspace
    if lower.startswith("search ") and not any(w in lower for w in ("web", "online", "internet", "news", "latest")):
        score["coding"] += 3

    best = max(score, key=lambda n: score[n])
    if score[best] == 0:
        return AGENTS["research"] if "?" in lower else AGENTS["coding"]
    # tie-breaker
    if best == "research" and score["research"] == score["coding"]:
        return AGENTS["coding"]
    return AGENTS[best]
