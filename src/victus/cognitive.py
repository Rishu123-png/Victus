"""Cognitive planning helpers (Phase 5): intent understanding, clause
splitting for hierarchical plans, budget-aware context building.

Sab deterministic/rules-based hai — bina model ke bhi kaam karta hai
(no-model mode). Ye module sirf *samajh* pakadta hai; permission hamesha
kernel ke paas rehti hai (ADR-0001): yahan nikle constraints advisory
hain, approval policy unse kabhi override nahi hoti.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

ACTION_WORDS = {
    "add",
    "banao",
    "batao",
    "bhejo",
    "chalao",
    "check",
    "create",
    "debug",
    "delete",
    "dhundo",
    "fix",
    "kholo",
    "likho",
    "make",
    "open",
    "padho",
    "read",
    "refactor",
    "remove",
    "render",
    "run",
    "samjhao",
    "search",
    "send",
    "summarize",
    "test",
    "update",
    "verify",
    "write",
}

_SEQ_RE = re.compile(
    r"\b(?:aur\s+)?(?:phir|fir|uske\s+baad|iske\s+baad|last\s+me(?:in)?|aakhir\s+me(?:in)?|then|after\s+that|and\s+then)\b\s*",
    re.IGNORECASE,
)
_PREFIX_STRIP_RE = re.compile(
    r"^(?:pehle|phir|fir|then|aur|last\s+me(?:in)?|aakhir\s+me(?:in)?)\b[\s:,]*",
    re.IGNORECASE,
)
_FILE_RE = re.compile(r"[\w./\-]+\.(?:py|md|txt|html?|js|ts|json|toml|csv)\b")
_URL_RE = re.compile(r"https?://\S+")


@dataclass(frozen=True)
class Intent:
    """Natural-language instruction ka structured goal snapshot."""

    goal: str
    target: str | None
    constraints: tuple[str, ...]
    expected_outcome: str | None
    complexity: str  # simple | standard | complex
    privacy: str  # normal | sensitive
    missing_info: tuple[str, ...]
    clause_count: int
    agent_hint: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "target": self.target,
            "constraints": list(self.constraints),
            "expected_outcome": self.expected_outcome,
            "complexity": self.complexity,
            "privacy": self.privacy,
            "missing_info": list(self.missing_info),
            "clause_count": self.clause_count,
            "agent_hint": self.agent_hint,
        }


def split_clauses(instruction: str) -> list[str]:
    """Multi-part instruction ko sequence order wale hisso me todo.

    Markers: ;  pehle/phir/fir  uske baad  last me  then/after that  ", aur".
    Har clause ek mission ban sakta hai (hierarchical planning); baghair
    marker wali instruction ek hi clause rehti hai.
    """
    text = (instruction or "").strip()
    if not text:
        return []
    parts: list[str] = []
    for chunk in text.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        sub = _SEQ_RE.split(chunk)
        if len(sub) == 1 and ", aur " in chunk.lower():
            sub = re.split(r",\s+aur\s+", chunk, flags=re.IGNORECASE)
        parts.extend(sub)
    cleaned: list[str] = []
    for part in parts:
        part = _PREFIX_STRIP_RE.sub("", part.strip()).strip(" .")
        if len(part.split()) >= 2:
            cleaned.append(part)
    if len(cleaned) > 5:
        cleaned = cleaned[:4] + [" ".join(cleaned[4:])]
    return cleaned


def understand(instruction: str) -> Intent:
    """Instruction se structured intent nikalo (deterministic, no-model)."""
    text = (instruction or "").strip()
    lower = text.lower()
    clauses = split_clauses(text)

    url_m = _URL_RE.search(text)
    file_m = _FILE_RE.search(lower)
    target = url_m.group(0) if url_m else (file_m.group(0) if file_m else None)

    constraints: list[str] = []
    if any(
        w in lower
        for w in ("delete mat", "mat delete", "do not delete", "don't delete", "hatao mat")
    ):
        constraints.append("no-delete")
    if any(w in lower for w in ("sirf ", "only ")):
        constraints.append("only-scope")
    if any(
        w in lower
        for w in ("pehle test", "test ke baad", "test karke", "verify karo", "verify first")
    ):
        constraints.append("verify")
    if any(w in lower for w in ("purana", "existing", "purani")):
        constraints.append("preserve-existing")
    if any(w in lower for w in ("bina poochhe", "bina approval", "auto approve")):
        # Advisory note only — kernel approval policy ise override nahi karti.
        constraints.append("no-approval-bypass")

    outcome: str | None = None
    for keys, label in (
        (("test", "pytest", "verify"), "tests pass"),
        (("banao", "create", "make file"), "artifact created"),
        (("screenshot",), "screenshot captured"),
        (("bhejo", "send"), "draft ready (approval required)"),
        (("fix", "debug", "theek karo"), "issue fixed"),
    ):
        if any(k in lower for k in keys):
            outcome = label
            break

    verbs = sum(1 for w in ACTION_WORDS if re.search(rf"\b{re.escape(w)}\b", lower))
    if len(clauses) >= 3 or len(text) > 300 or (len(clauses) == 2 and verbs >= 3):
        complexity = "complex"
    elif len(clauses) == 2 or len(text) > 120 or verbs >= 2:
        complexity = "standard"
    else:
        complexity = "simple"

    privacy = (
        "sensitive"
        if any(
            w in lower
            for w in (
                "password",
                "bank",
                "aadhaar",
                "personal file",
                "private photo",
                "family photo",
                "ghar ke documents",
            )
        )
        else "normal"
    )

    missing: list[str] = []
    if target is None and any(
        w in lower for w in ("patch karo", "replace karo", "fix karo", "edit karo", "change karo")
    ):
        missing.append("target file/path missing")
    if "bhejo" in lower and not re.search(r"\bko\b", lower):
        missing.append("recipient missing")

    agent_hint: str | None = None
    if (target is not None and target.endswith(".py")) or any(
        w in lower
        for w in ("function banao", "code likho", "pytest", "debug", "refactor", "class banao")
    ):
        agent_hint = "coding"
    elif any(w in lower for w in ("screenshot", "kholo", "open karo", "type karo", "screen par")):
        agent_hint = "app"
    elif any(w in lower for w in ("search karo", "research karo", "dhundo", "latest news")):
        agent_hint = "research"
    elif any(w in lower for w in ("render", "video banao", "poster", "thumbnail")):
        agent_hint = "media"

    return Intent(
        goal=text[:200],
        target=target,
        constraints=tuple(constraints),
        expected_outcome=outcome,
        complexity=complexity,
        privacy=privacy,
        missing_info=tuple(missing),
        clause_count=max(len(clauses), 1),
        agent_hint=agent_hint,
    )


def build_context(
    *,
    query: str,
    profile_text: str = "",
    memories: Sequence[Mapping[str, Any]] = (),
    learned: str = "",
    suggestion: str = "",
    budget_chars: int = 2000,
) -> str:
    """Budget-aware planner context: blind truncation ki jagah ranked assembly.

    Priority: profile > self-brain suggestion > learned hints > memories
    (query-overlap se ranked). Budget khatam ho to purani/kam-relevant
    yaadein omit honi ka note lagta hai — context kabhi budget_pages se
    bada nahi hota, aur important hissa hamesha pehle aata hai.
    """
    parts: list[str] = []
    used = 0

    def _add(chunk: str) -> bool:
        nonlocal used
        if not chunk:
            return True
        extra = len(chunk) + (1 if parts else 0)
        if used + extra > budget_chars:
            return False
        parts.append(chunk)
        used += extra
        return True

    if profile_text.strip():
        _add("profile=" + profile_text.strip()[:400])
    if suggestion.strip():
        _add(suggestion.strip()[:300])
    if learned.strip():
        _add("brain_learned=" + learned.strip()[:600])

    q_words = {w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2}
    texts: list[str] = []
    for m in memories:
        t = str(m.get("text", "") if isinstance(m, Mapping) else m).strip()
        if t:
            texts.append(t[:200])

    def _rank(item: tuple[int, str]) -> tuple[int, int]:
        idx, txt = item
        words = set(re.findall(r"[a-z0-9]+", txt.lower()))
        return (len(q_words & words), -idx)

    ranked = [t for _, t in sorted(enumerate(texts), key=_rank, reverse=True)]
    mem_parts: list[str] = []
    omitted = 0
    for t in ranked:
        if len(" | ".join([*mem_parts, t])) <= 700:
            mem_parts.append(t)
        else:
            omitted += 1
    if mem_parts and not _add("memory=" + " | ".join(mem_parts)):
        omitted += len(mem_parts)
    if omitted:
        _add(f"(+{omitted} purani yaadein context budget ke liye omit)")
    return " ".join(parts)[:budget_chars]
