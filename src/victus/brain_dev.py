"""Victus Brain Development Engine — brain khud se develop hota hai (safe tareeke se).

Imaandari pehle: ye module LLM ke weights train nahi karta. "Khud se develop"
ka matlab hai Victus apne experiences se seekhta hai, 4 asli tareekon se:

1. **Experiences yaad** — har task ka result (success/fail, kaunsa agent/capability)
   record hota hai.
2. **Patterns** — baar-baar aane wale kaam aur failures se development proposals
   bante hain (macro banao, is failure se bacho, is agent ko prefer karo...).
3. **Example bank (few-shot)** — successful purane plans planner ko context me
   milte hain, isliye agli baar planning behtar hoti hai. Ye bina weights
   badle seekhne ka asli tareeka hai.
4. **Hints / preferences** — user ki pasand aur corrections profile + hints me
   save hoke brain ke context me jaate hain.

Safety boundary (kabhi nahi tooti):
- Brain apna **source code khud silently change nahi karta**.
- Developments pehle **proposal** banti hain; apply sirf user ki explicit
  approval (``/brain/apply`` ya chat) se hota hai.
- Apply sirf memory/hints/macros save karta hai — code change ho to woh purane
  patch-proposal + approval flow se hi hoga.
"""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_EXPERIENCES = 500
MAX_HINTS = 100
MAX_PROPOSALS = 50
REPEAT_THRESHOLD = 3


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"


def normalize_instruction(text: str) -> str:
    """Instruction ko grouping ke liye normal karo (case/punct/spaces ignore)."""
    t = re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower())
    return re.sub(r"\s+", " ", t).strip()


def _tokens(text: str) -> set[str]:
    return {w for w in normalize_instruction(text).split() if len(w) > 2}


def empty_store() -> dict[str, Any]:
    return {
        "experiences": [],
        "hints": [],
        "macros": [],
        "preferences": [],
        "proposals": [],
    }


def load_store(path: str | Path) -> dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            store = empty_store()
            for k in store:
                if isinstance(data.get(k), list):
                    store[k] = data[k]
            return store
    except Exception:
        pass
    return empty_store()


def save_store(path: str | Path, store: dict[str, Any]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    Path(tmp).write_text(json.dumps(store, indent=2, ensure_ascii=False), encoding="utf-8")
    Path(tmp).replace(p)


# --------------------------------------------------------------- recording


def record_experience(
    store: dict[str, Any],
    *,
    instruction: str,
    agent: str | None = None,
    capabilities: list[str] | None = None,
    status: str = "completed",
    failures: list[str] | None = None,
    source: str = "task",
) -> dict[str, Any]:
    exp = {
        "id": _new_id("exp"),
        "at": _now(),
        "instruction": str(instruction)[:300],
        "normalized": normalize_instruction(instruction)[:200],
        "agent": agent or "",
        "capabilities": [str(c) for c in (capabilities or [])][:10],
        "status": str(status),
        "failures": [str(f)[:200] for f in (failures or [])][:5],
        "source": str(source),
    }
    store["experiences"].append(exp)
    store["experiences"] = store["experiences"][-MAX_EXPERIENCES:]
    return exp


def record_hint(store: dict[str, Any], text: str, *, source: str = "user") -> dict[str, Any] | None:
    text = re.sub(r"\s+", " ", str(text or "")).strip()[:300]
    if not text:
        return None
    if any(h.get("text", "").lower() == text.lower() for h in store["hints"]):
        return None
    hint = {"id": _new_id("hint"), "text": text, "at": _now(), "source": str(source)}
    store["hints"].append(hint)
    store["hints"] = store["hints"][-MAX_HINTS:]
    return hint


def record_preference(store: dict[str, Any], text: str) -> dict[str, Any] | None:
    text = re.sub(r"\s+", " ", str(text or "")).strip()[:300]
    if not text:
        return None
    if any(p.lower() == text.lower() for p in store["preferences"]):
        return None
    store["preferences"].append(text)
    store["preferences"] = store["preferences"][-MAX_HINTS:]
    return {"id": _new_id("pref"), "text": text, "at": _now()}


# --------------------------------------------------------------- preference extraction (chat se)

_PREF_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "preference",
        re.compile(r"(?i)(?:mera naam|my name is)\s+(.+?)\s*(?:hai|is)?\.?$"),
        "User ka naam {0} hai",
    ),
    (
        "preference",
        re.compile(
            r"(?i)(?:meri pasandida|meri favourite|meri favorite|my favou?rite)\s+(.+?)\s*(?:hai|is)?\.?$"
        ),
        "User ki pasandida cheez: {0}",
    ),
    ("preference", re.compile(r"(?i)^hamesha\s+(.+?)\.?$"), "Preference: hamesha {0}"),
    ("preference", re.compile(r"(?i)^always\s+(.+?)\.?$"), "Preference: always {0}"),
    (
        "hint",
        re.compile(
            r"(?i)(?:aise nahi(?:,| hai)?\s*(?:aise|is tarah)?\s*karo:?|aise karo:?)\s+(.+?)\.?$"
        ),
        "Correction yaad rakho: {0}",
    ),
]


def extract_preference(message: str) -> tuple[str, str] | None:
    """User ki baat se preference/hint nikalo. (kind, text) ya None."""
    msg = re.sub(r"\s+", " ", str(message or "")).strip()
    if not msg or len(msg) > 200:
        return None
    _low = msg.lower()
    if "yaad rakho" in _low or "bhool jao" in _low or "bhool jaao" in _low:
        return None  # ye memory-fact flow (remember/recall) ka kaam hai
    for kind, pattern, template in _PREF_PATTERNS:
        m = pattern.search(msg)
        if m:
            value = m.group(1).strip().strip(".")
            if template.startswith(("User ka naam", "User ki pasandida")):
                value = value.split(",")[0].strip()
                value = re.sub(r"\s+(hai|is)$", "", value, flags=re.IGNORECASE).strip()
            if 1 < len(value) <= 120:
                return kind, template.format(value)
    return None


# --------------------------------------------------------------- pattern mining


def mine_patterns(store: dict[str, Any]) -> list[dict[str, Any]]:
    """Experiences se development-proposal drafts banao. Pure function."""
    drafts: list[dict[str, Any]] = []
    exps = store["experiences"]

    # 1) Baar-baar aane wale kaam -> macro proposal
    groups: dict[str, list[dict[str, Any]]] = {}
    for e in exps:
        key = e.get("normalized") or normalize_instruction(e.get("instruction", ""))
        if key:
            groups.setdefault(key, []).append(e)
    for key, items in groups.items():
        if len(items) < REPEAT_THRESHOLD:
            continue
        done = [i for i in items if i.get("status") == "completed"]
        cap_counter: Counter[tuple[str, ...]] = Counter()
        for i in done or items:
            if i.get("capabilities"):
                cap_counter[tuple(i["capabilities"])] += 1
        best_caps = list(cap_counter.most_common(1)[0][0]) if cap_counter else []
        example = (done[0] if done else items[0]).get("instruction", key)
        drafts.append(
            {
                "kind": "macro",
                "key": f"macro:{key[:80]}",
                "title": f"Macro banao: '{example[:60]}' ({len(items)} baar kiya)",
                "detail": (
                    f"Ye kaam tum {len(items)} baar kar chuke ho. Macro bana lene se "
                    "brain isko ek shortcut ki tarah yaad rakhega aur planner ko context me milega."
                ),
                "evidence": len(items),
                "payload": {"instruction": example, "capabilities": best_caps},
            }
        )

    # 2) Baar-baar fail hone wali cheez -> reliability hint proposal
    fail_counter: Counter[str] = Counter()
    fail_example: dict[str, str] = {}
    for e in exps:
        for f in e.get("failures") or []:
            fk = normalize_instruction(f)[:60]
            if fk:
                fail_counter[fk] += 1
                fail_example.setdefault(fk, str(f)[:200])
    for fk, count in fail_counter.most_common(3):
        if count < 2:
            continue
        drafts.append(
            {
                "kind": "reliability",
                "key": f"reliability:{fk}",
                "title": f"Failure pattern ({count}x): {fail_example[fk][:60]}",
                "detail": (
                    "Ye failure baar-baar aaya hai. Hint save karne se brain agli baar "
                    "isko dhyan rakhega aur purana fail hua rasta repeat nahi karega."
                ),
                "evidence": count,
                "payload": {
                    "hint_text": f"Dhyan do: ye failure pehle aa chuka hai — '{fail_example[fk]}'. Wahi rasta bina soche repeat mat karo."
                },
            }
        )

    # 3) Sabse zyada use hone wala agent -> routing hint proposal
    agent_counter: Counter[str] = Counter(e.get("agent") for e in exps if e.get("agent"))
    if agent_counter:
        top_agent, top_count = agent_counter.most_common(1)[0]
        if top_count >= 5:
            drafts.append(
                {
                    "kind": "routing",
                    "key": f"routing:{top_agent}",
                    "title": f"User aksar '{top_agent}' agent ka kaam karta hai ({top_count}x)",
                    "detail": "Routing hint save karne se brain samajhega ki tumhare kaam zyadatar is agent ke hote hain.",
                    "evidence": top_count,
                    "payload": {
                        "hint_text": f"User ke kaam zyadatar '{top_agent}' agent se hote hain — similar kaam me isko pehle socho."
                    },
                }
            )
    # 4) Pakka chalne wali capability -> stable hint proposal
    _ok_counter: Counter[str] = Counter()
    _fail_counter: Counter[str] = Counter()
    for e in exps:
        for c in e.get("capabilities") or []:
            if e.get("status") == "completed":
                _ok_counter[c] += 1
            else:
                _fail_counter[c] += 1
    _stable = [
        (c, n) for c, n in _ok_counter.most_common() if n >= 3 and _fail_counter.get(c, 0) == 0
    ][:2]
    for cap_name, n_ok in _stable:
        drafts.append(
            {
                "kind": "stable_capability",
                "key": f"stable:{cap_name}",
                "title": f"Pakka chalta hai: {cap_name} ({n_ok}x success, 0 fail)",
                "detail": "Ye capability tumhare system par bina fail hue chalti rahi hai — hint save karne se brain similar kaam me isko prefer karega.",
                "evidence": n_ok,
                "payload": {
                    "hint_text": f"'{cap_name}' capability is system par {n_ok} baar bina fail hue chali hai — similar kaam me isko prefer karo."
                },
            }
        )
    return drafts


def make_proposals(store: dict[str, Any]) -> list[dict[str, Any]]:
    """Mining se naye proposals banao (purane proposed/applied se dedup)."""
    known = {
        p.get("payload", {}).get("key")
        for p in store["proposals"]
        if p.get("payload", {}).get("key")
    }
    known |= {p.get("key") for p in store["proposals"] if p.get("key")}
    created: list[dict[str, Any]] = []
    for draft in mine_patterns(store):
        if draft["key"] in known:
            continue
        proposal = {
            "id": _new_id("dev"),
            "kind": draft["kind"],
            "title": draft["title"],
            "detail": draft["detail"],
            "evidence": int(draft["evidence"]),
            "status": "proposed",
            "at": _now(),
            "key": draft["key"],
            "payload": {**draft["payload"], "key": draft["key"]},
        }
        store["proposals"].append(proposal)
        created.append(proposal)
        known.add(draft["key"])
    store["proposals"] = store["proposals"][-MAX_PROPOSALS:]
    return created


def apply_proposal(store: dict[str, Any], proposal_id: str) -> dict[str, Any] | None:
    """User approval ke baad proposal apply karo — sirf memory/hints/macros badalte hain."""
    for p in store["proposals"]:
        if p.get("id") != proposal_id:
            continue
        if p.get("status") == "applied":
            applied_p: dict[str, Any] = p
            return applied_p
        payload = p.get("payload") or {}
        if (
            p.get("kind") == "macro"
            and payload.get("instruction")
            and not any(m.get("instruction") == payload["instruction"] for m in store["macros"])
        ):
            store["macros"].append(
                {
                    "id": _new_id("macro"),
                    "name": "learned:"
                    + normalize_instruction(payload["instruction"])[:30].replace(" ", "_"),
                    "instruction": payload["instruction"],
                    "capabilities": payload.get("capabilities") or [],
                    "at": _now(),
                }
            )
        if payload.get("hint_text"):
            record_hint(store, payload["hint_text"], source="brain_dev")
        if payload.get("preference_text"):
            record_preference(store, payload["preference_text"])
        p["status"] = "applied"
        p["applied_at"] = _now()
        done_p: dict[str, Any] = p
        return done_p
    return None


# --------------------------------------------------------------- example bank / context


def relevant_examples(
    store: dict[str, Any], instruction: str, *, limit: int = 3
) -> list[dict[str, Any]]:
    """Successful purane kaam jo is instruction se milte hain (few-shot seekhna)."""
    want = _tokens(instruction)
    scored: list[tuple[int, dict[str, Any]]] = []
    for e in store["experiences"]:
        if e.get("status") != "completed":
            continue
        have = _tokens(e.get("instruction", ""))
        overlap = len(want & have)
        if overlap:
            scored.append((overlap, e))
    scored.sort(key=lambda x: -x[0])
    return [
        {
            "instruction": e.get("instruction", ""),
            "capabilities": e.get("capabilities") or [],
            "agent": e.get("agent") or "",
        }
        for _, e in scored[:limit]
    ]


def planner_context(store: dict[str, Any], instruction: str) -> str:
    """Brain ka seekha hua context planner/chat prompt ke liye (chhota rakho)."""
    lines: list[str] = []
    hints = [h.get("text", "") for h in store["hints"][-5:] if h.get("text")]
    if hints:
        lines.append("Brain learned hints (user se seekha):")
        lines += [f"- {h}" for h in hints]
    prefs = store["preferences"][-5:]
    if prefs:
        lines.append("User preferences (seekhi hui):")
        lines += [f"- {p}" for p in prefs]
    _rel: dict[str, dict[str, int]] = {}
    for _e in store["experiences"]:
        for _c in _e.get("capabilities") or []:
            _slot = _rel.setdefault(_c, {"ok": 0, "fail": 0})
            _slot["ok" if _e.get("status") == "completed" else "fail"] += 1
    _bad = [
        f"{c} (fail {v['fail']}x)"
        for c, v in _rel.items()
        if v["fail"] >= 2 and v["fail"] >= v["ok"]
    ]
    if _bad:
        lines.append("Dhyan do — ye pehle fail hue hain, inpar bharosa kam rakho:")
        lines += [f"- {b}" for b in _bad[:4]]
    _good = [
        f"{c} ({v['ok']}x bina fail)" for c, v in _rel.items() if v["ok"] >= 3 and v["fail"] == 0
    ]
    if _good:
        lines.append("Pakka chalne wale kaam (trustworthy capabilities):")
        lines += [f"- {g}" for g in _good[:4]]
    examples = relevant_examples(store, instruction, limit=3)
    if examples:
        lines.append(
            "Past successful examples (khud seekhe hue, in jaisa pattern follow karo agar fit baithe):"
        )
        for ex in examples:
            lines.append(f"- '{ex['instruction'][:80]}' -> {', '.join(ex['capabilities'])}")
    if store["macros"]:
        lines.append("Learned macros (baar-baar ke kaam):")
        for m in store["macros"][-5:]:
            lines.append(f"- {m.get('instruction', '')[:80]}")
    text = "\n".join(lines)
    return text[:1200] if lines else ""


def training_data(store: dict[str, Any]) -> list[dict[str, Any]]:
    """Future fine-tuning export: successful (instruction -> plan) pairs."""
    out = []
    for e in store["experiences"]:
        if e.get("status") == "completed" and e.get("capabilities"):
            out.append(
                {
                    "instruction": e.get("instruction", ""),
                    "agent": e.get("agent") or "",
                    "capabilities": e.get("capabilities") or [],
                }
            )
    return out


# --------------------------------------------------------------- report


def _stage(experiences: int) -> tuple[str, str]:
    if experiences < 10:
        return "1 · Shuruaat", "Brain seekhna shuru kar raha hai — thode experiences aur chahiye."
    if experiences < 30:
        return (
            "2 · Seekh raha hai",
            "Patterns dikhne lage hain — brain apne kaam se seekh raha hai.",
        )
    if experiences < 100:
        return (
            "3 · Adaptive",
            "Brain kaafi patterns jaanta hai aur purane successful examples use karta hai.",
        )
    return (
        "4 · Self-developing",
        "Brain lagatar khud ko improve kar raha hai (memory + patterns + examples se).",
    )


def learning_report(store: dict[str, Any], *, lessons_count: int = 0) -> dict[str, Any]:
    exps = store["experiences"]
    done = sum(1 for e in exps if e.get("status") == "completed")
    failed = sum(1 for e in exps if e.get("status") in {"failed", "error"})
    reliability: dict[str, dict[str, int]] = {}
    for e in exps:
        ok = e.get("status") == "completed"
        for c in e.get("capabilities") or []:
            slot = reliability.setdefault(c, {"ok": 0, "fail": 0})
            slot["ok" if ok else "fail"] += 1
    stage, stage_note = _stage(len(exps))
    return {
        "stage": stage,
        "stage_note": stage_note,
        "experiences": len(exps),
        "completed": done,
        "failed": failed,
        "success_rate_pct": int((100 * done / len(exps)) if exps else 0),
        "lessons": int(lessons_count),
        "capability_reliability": reliability,
        "hints": len(store["hints"]),
        "preferences": len(store["preferences"]),
        "macros": len(store["macros"]),
        "pending_proposals": sum(1 for p in store["proposals"] if p.get("status") == "proposed"),
        "applied_proposals": sum(1 for p in store["proposals"] if p.get("status") == "applied"),
        "note": "Stage experience count par hai. Asli seekhna memory, patterns aur successful examples se hota hai — LLM ke weights train nahi hote, aur code bina approval change nahi hota.",
    }
