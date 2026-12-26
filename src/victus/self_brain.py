"""Victus Self-Brain — Victus ka apna brain, jo Victus khud banata hai.

Ye koi jhootha label nahi hai: ye ek asal trainable classifier hai
(multinomial Naive Bayes, pure stdlib) jo Victus apne experiences +
seed examples par khud train karta hai, khud ko holdout data par test
karta hai (accuracy measure hoti hai), aur naya version save karta hai.

Do kaam ye brain seekhta hai:
1. **Agent pehchanna** — instruction kis agent ka kaam hai
   (boss/coding/research/voice/app/media).
2. **Pehla capability pehchanna** — plan ka pehla step kaunsa hoga.

Use: service.make_plan me jab rule-routing kamzor/fallback ho (koi strong
keyword signal na mila ho) aur self-brain confidence ≥0.5 se doosra agent
bataye — ya confidence bohot strong (≥0.65) ho — to routing wahi agent
leti hai. Explicit strong signals (timer/weather/system status aadi) par
self-brain override nahi karta. Gateway planner ko bhi suggestion context
me milta hai. Experienced data badhne par brain auto-retrain hota hai
(har 10 naye experiences par) — matlab brain khud banta rehta hai.

Imaandari: ye Ollama jaise bade LLM ka replacement nahi hai. Ye Victus
ka apna chhota, tez, offline brain hai jo apne hi data se banta hai.
Bade sochne ke liye Ollama brain, turant pehchanne ke liye self-brain.
Code (source) kabhi automatically change nahi hota — sirf is brain ke
weights (JSON) bante hain, purana version history me safe rehta hai.
"""

from __future__ import annotations

import json
import math
import re
import uuid
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

STOPWORDS = {
    "ka",
    "ki",
    "ke",
    "ko",
    "mein",
    "me",
    "hai",
    "hain",
    "karo",
    "kar",
    "karke",
    "do",
    "batao",
    "dikhao",
    "lagao",
    "kya",
    "aur",
    "yeh",
    "woh",
    "is",
    "iss",
    "us",
    "the",
    "a",
    "an",
    "to",
    "of",
    "in",
    "on",
    "se",
    "ne",
    "par",
    "pe",
    "please",
    "victus",
    "boss",
    "mera",
    "meri",
    "mere",
    "tum",
    "tumhe",
    "aap",
}

# Seed examples: brain ko pehle din se kaam karne ke liye chhota base data.
# (instruction, agent, pehla capability) — real experiences isko aur behtar banate hain.
SEED_EXAMPLES: list[tuple[str, str, str]] = [
    ("Delhi ka mausam kaisa hai", "research", "research.fetch"),
    ("aaj ki khabrein batao", "research", "research.fetch"),
    ("latest technology news search karo", "research", "research.fetch"),
    ("bahar kitni garmi hai aaj", "research", "research.fetch"),
    ("mumbai me baarish hogi kya", "research", "research.fetch"),
    ("gold rate aaj kya hai search karke batao", "research", "research.fetch"),
    ("who is the prime minister of india latest news", "research", "research.fetch"),
    ("is article ko summarise karo", "research", "research.summarise"),
    ("iss web page ka summary banao", "research", "research.summarise"),
    ("explain photosynthesis in simple words", "research", "research.summarise"),
    ("system status batao", "app", "system.info"),
    ("laptop ki battery kitni hai", "app", "system.info"),
    ("ram aur cpu usage dikhao", "app", "system.info"),
    ("kitni storage bachi hai disk me", "app", "system.info"),
    ("pc lock karo", "app", "app.action"),
    ("clipboard me kya hai copy dikhao", "app", "app.action"),
    ("youtube par lofi music chalao", "app", "app.action"),
    ("screen ki brightness kam karo", "app", "app.action"),
    ("chrome kholo aur github open karo", "app", "app.action"),
    ("5 minute ka timer lagao", "boss", "reminder.set"),
    ("10 minute me yaad dila dena", "boss", "reminder.set"),
    ("subah ke liye alarm laga do", "boss", "reminder.set"),
    ("mere pending reminders dikhao", "boss", "reminder.list"),
    ("kaun se reminder lage hue hain list karo", "boss", "reminder.list"),
    ("mcp tools list karo", "boss", "mcp.call"),
    ("mcp server ke tools dikhao", "boss", "mcp.call"),
    ("project me TODO dhoondo search karo", "coding", "workspace.search"),
    ("is repo me error wali file dhundo", "coding", "workspace.search"),
    ("README file kholo aur padho", "coding", "workspace.read"),
    ("src folder ki file padhke batao", "coding", "workspace.read"),
    ("ek notes file banao likhke do", "coding", "workspace.write"),
    ("nayi file create karke usme likho", "coding", "workspace.write"),
    ("pytest chalao aur tests ka result batao", "coding", "command.run"),
    ("tests run karke dikhao", "coding", "command.run"),
    ("is function me bug fix karo patch lagao", "coding", "workspace.patch"),
    ("mic wala text clean karke do", "voice", "voice.clean"),
    ("is transcript ko saaf karo punctuation lagao", "voice", "voice.clean"),
    ("is text ko chhota karo edit karke", "voice", "voice.edit"),
    ("is paragraph ko bullets me badlo edit karo", "voice", "voice.edit"),
    ("yeh baat whatsapp par route karo bhejhne wala text", "voice", "voice.route"),
    ("is hisse ko whatsapp route pe daalo", "voice", "voice.route"),
    ("ek video render karo intro ke liye", "media", "media.render"),
    ("thumbnail image render karo video ke liye", "media", "media.render"),
    ("instagram par post caption likho publish karo", "media", "social.publish"),
    ("reel ke liye caption banao social post karo", "media", "social.publish"),
]


def tokenize(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9]+", str(text or "").lower())
    return [t for t in toks if len(t) >= 2 and t not in STOPWORDS]


class NaiveBayes:
    """Chhota multinomial Naive Bayes classifier (weights JSON me save hote hain)."""

    def __init__(self, alpha: float = 1.0) -> None:
        self.alpha = alpha
        self.classes: list[str] = []
        self.doc_counts: dict[str, int] = {}
        self.token_counts: dict[str, dict[str, int]] = {}
        self.token_totals: dict[str, int] = {}
        self.vocab: list[str] = []
        self.total_docs = 0

    def fit(self, pairs: list[tuple[str, str]]) -> NaiveBayes:
        vocab: set[str] = set()
        counts: dict[str, Counter[str]] = defaultdict(Counter)
        docs: Counter[str] = Counter()
        for text, label in pairs:
            toks = tokenize(text)
            vocab.update(toks)
            counts[label].update(toks)
            docs[label] += 1
        self.classes = sorted(docs.keys())
        self.doc_counts = dict(docs)
        self.token_counts = {c: dict(counts[c]) for c in self.classes}
        self.token_totals = {c: sum(counts[c].values()) for c in self.classes}
        self.vocab = sorted(vocab)
        self.total_docs = sum(docs.values())
        return self

    def _scores(self, text: str) -> dict[str, float]:
        toks = tokenize(text)
        v = max(1, len(self.vocab))
        scores: dict[str, float] = {}
        for c in self.classes:
            score = math.log(
                (self.doc_counts.get(c, 0) + 1) / (self.total_docs + len(self.classes))
            )
            denom = self.token_totals.get(c, 0) + self.alpha * v
            tc = self.token_counts.get(c, {})
            for t in toks:
                score += math.log((tc.get(t, 0) + self.alpha) / denom)
            scores[c] = score
        return scores

    def predict(self, text: str) -> tuple[str, float]:
        if not self.classes:
            return "", 0.0
        scores = self._scores(text)
        best = max(scores, key=lambda c: scores[c])
        # confidence: softmax of scores
        mx = max(scores.values())
        exps = {c: math.exp(s - mx) for c, s in scores.items()}
        total = sum(exps.values()) or 1.0
        return best, round(exps[best] / total, 4)

    def predict_top(self, text: str, k: int = 3) -> list[tuple[str, float]]:
        if not self.classes:
            return []
        scores = self._scores(text)
        mx = max(scores.values())
        exps = {c: math.exp(s - mx) for c, s in scores.items()}
        total = sum(exps.values()) or 1.0
        ranked = sorted(exps.items(), key=lambda kv: -kv[1])
        return [(c, round(v / total, 4)) for c, v in ranked[:k]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "alpha": self.alpha,
            "classes": self.classes,
            "doc_counts": self.doc_counts,
            "token_counts": self.token_counts,
            "token_totals": self.token_totals,
            "vocab": self.vocab,
            "total_docs": self.total_docs,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NaiveBayes:
        nb = cls(alpha=float(data.get("alpha", 1.0)))
        nb.classes = list(data.get("classes") or [])
        nb.doc_counts = {str(k): int(v) for k, v in (data.get("doc_counts") or {}).items()}
        nb.token_counts = {
            str(k): {str(t): int(c) for t, c in (v or {}).items()}
            for k, v in (data.get("token_counts") or {}).items()
        }
        nb.token_totals = {str(k): int(v) for k, v in (data.get("token_totals") or {}).items()}
        nb.vocab = list(data.get("vocab") or [])
        nb.total_docs = int(data.get("total_docs") or 0)
        return nb


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def seed_samples() -> list[dict[str, Any]]:
    return [
        {"instruction": t, "agent": a, "capability": c, "source": "seed"}
        for t, a, c in SEED_EXAMPLES
    ]


def _accuracy(
    model: NaiveBayes, pairs: list[tuple[str, str]], key_index: int, samples: list[dict[str, Any]]
) -> int:
    if not samples:
        return 0
    correct = 0
    for s in samples:
        label, _ = model.predict(s["instruction"])
        if label == s["agent" if key_index == 0 else "capability"]:
            correct += 1
    return round(100 * correct / len(samples))


def make_artifact(
    samples: list[dict[str, Any]],
    *,
    source: str,
    trained_on_experiences: int,
    prev: dict[str, Any] | None,
) -> dict[str, Any]:
    """Dataset se brain banao: holdout par khud ko test karo, phir full data par final train."""
    samples = [s for s in samples if s.get("instruction") and s.get("agent")]
    train = [s for i, s in enumerate(samples) if i % 5 != 4]
    test = [s for i, s in enumerate(samples) if i % 5 == 4]
    if len(train) < 3 or not test:
        train, test = samples, samples
        note = "Holdout nahi bana (data kam hai) — isliye train accuracy dikhayi hai. Aur experiences aate hi asal holdout accuracy milegi."
    else:
        note = "Accuracy holdout test par hai (har 5th sample test me rakha, brain ne use nahi seekha tha) — asli samajhdari ka measure."
    eval_agent = NaiveBayes().fit([(s["instruction"], s["agent"]) for s in train])
    eval_cap = NaiveBayes().fit(
        [(s["instruction"], s["capability"]) for s in train if s.get("capability")]
    )
    agent_acc = _accuracy(eval_agent, [], 0, test)
    cap_acc = _accuracy(eval_cap, [], 1, [s for s in test if s.get("capability")])
    agent_model = NaiveBayes().fit([(s["instruction"], s["agent"]) for s in samples])
    cap_model = NaiveBayes().fit(
        [(s["instruction"], s["capability"]) for s in samples if s.get("capability")]
    )
    prev_version = int((prev or {}).get("version") or 0)
    history = list((prev or {}).get("history") or [])
    entry = {
        "version": prev_version + 1,
        "at": _now(),
        "source": str(source),
        "samples": len(samples),
        "agent_accuracy_pct": agent_acc,
        "capability_accuracy_pct": cap_acc,
    }
    history.append(entry)
    return {
        "version": prev_version + 1,
        "trained_at": entry["at"],
        "source": str(source),
        "samples": len(samples),
        "seed_samples": sum(1 for s in samples if s.get("source") == "seed"),
        "experience_samples": sum(1 for s in samples if s.get("source") == "experience"),
        "knowledge_samples": sum(1 for s in samples if s.get("source") == "knowledge"),
        "agent_accuracy_pct": agent_acc,
        "capability_accuracy_pct": cap_acc,
        "eval_note": note,
        "trained_on_experiences": int(trained_on_experiences),
        "history": history[-20:],
        "agent_model": agent_model.to_dict(),
        "capability_model": cap_model.to_dict(),
        "id": "selfbrain-" + uuid.uuid4().hex[:8],
    }


def suggest(artifact: dict[str, Any] | None, instruction: str) -> dict[str, Any] | None:
    if not artifact or not artifact.get("agent_model"):
        return None
    try:
        agent_model = NaiveBayes.from_dict(artifact["agent_model"])
        cap_model = NaiveBayes.from_dict(artifact.get("capability_model") or {})
        agent, agent_conf = agent_model.predict(instruction)
        cap, cap_conf = cap_model.predict(instruction) if cap_model.classes else ("", 0.0)
        if not agent:
            return None
        return {
            "agent": agent,
            "agent_conf": agent_conf,
            "capability": cap,
            "capability_conf": cap_conf,
            "top_agents": [[c, cf] for c, cf in agent_model.predict_top(instruction, 3)],
            "version": int(artifact.get("version") or 0),
        }
    except Exception:
        return None


def load_artifact(path: str | Path) -> dict[str, Any] | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_artifact(path: str | Path, artifact: dict[str, Any]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    Path(tmp).write_text(json.dumps(artifact, indent=2, ensure_ascii=False), encoding="utf-8")
    Path(tmp).replace(p)
