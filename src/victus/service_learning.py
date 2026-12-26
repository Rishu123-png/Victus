"""Learning section: brain_dev experiences, self-brain, world knowledge."""

from __future__ import annotations

import os
import re
from typing import Any

from . import (
    brain_dev,
    knowledge,
    self_brain,
    skills,
)
from .service_base import ServiceBase


class LearningMixin(ServiceBase):
    def _brain_learning_path(self) -> str:
        root = self.workspace_root or os.getcwd()
        d = os.path.join(root, "data")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "brain_learning.json")

    def _brain_store_load(self) -> dict[str, Any]:
        return brain_dev.load_store(self._brain_learning_path())

    def _brain_store_save(self, store: dict[str, Any]) -> None:
        brain_dev.save_store(self._brain_learning_path(), store)

    def skills_status(self) -> dict[str, Any]:
        return {"skills": skills.skill_report()}

    def set_skill_enabled(self, name: str, enabled: bool) -> dict[str, Any]:
        """Skill enable/disable — persisted in brain store, kernel permission
        declarations validated at load; disabling never widens anything."""
        ok = skills.set_skill_enabled(name, enabled)
        if ok:
            try:
                store = self._brain_store_load()
                disabled = {str(x) for x in (store.get("disabled_skills") or [])}
                if enabled:
                    disabled.discard(name)
                else:
                    disabled.add(name)
                store["disabled_skills"] = sorted(disabled)
                self._brain_store_save(store)
            except Exception:
                pass
        return {"ok": ok, "name": name, "enabled": bool(enabled and ok)}

    def brain_record_experience(
        self,
        *,
        instruction: str,
        agent: str = "",
        capabilities: list[str] | None = None,
        status: str = "completed",
        failures: list[str] | None = None,
        source: str = "task",
    ) -> dict[str, Any]:
        store = self._brain_store_load()
        exp = brain_dev.record_experience(
            store,
            instruction=instruction,
            agent=agent,
            capabilities=capabilities,
            status=status,
            failures=failures,
            source=source,
        )
        self._brain_store_save(store)
        try:
            _st = self.self_brain_status()
            if len(store["experiences"]) - int(_st.get("trained_on_experiences") or 0) >= 10:
                self.build_self_brain(source="auto")
        except Exception:
            pass
        return exp

    def _brain_learned_context(self, instruction: str) -> str:
        try:
            return brain_dev.planner_context(self._brain_store_load(), instruction)
        except Exception:
            return ""

    def _brain_learn_summary(self) -> dict[str, Any]:
        try:
            rep = brain_dev.learning_report(self._brain_store_load())
            return {
                "stage": rep["stage"],
                "experiences": rep["experiences"],
                "pending_proposals": rep["pending_proposals"],
                "macros": rep["macros"],
                "hints": rep["hints"],
            }
        except Exception:
            return {
                "stage": "1 · Shuruaat",
                "experiences": 0,
                "pending_proposals": 0,
                "macros": 0,
                "hints": 0,
            }

    def brain_learning_report(self) -> dict[str, Any]:
        try:
            return brain_dev.learning_report(
                self._brain_store_load(), lessons_count=len(self._load_lessons())
            )
        except Exception as e:
            return {"stage": "1 · Shuruaat", "experiences": 0, "error": str(e)}

    def brain_reflect(self) -> dict[str, Any]:
        """Brain khud reflect kare: experiences se patterns -> proposals (apply approval se)."""
        store = self._brain_store_load()
        created = brain_dev.make_proposals(store)
        self._brain_store_save(store)
        pending = [p for p in store["proposals"] if p.get("status") == "proposed"]
        return {
            "ok": True,
            "new_proposals": created,
            "proposals": pending,
            "learning": self.brain_learning_report(),
        }

    def _brain_mirror_preference(self, text: str) -> None:
        try:
            prof = self.get_profile()
            prefs = list(prof.get("preferences") or [])
            if text not in prefs:
                prefs.append(text)
            patch: dict[str, Any] = {"preferences": prefs[-50:]}
            m = re.match(r"User ka naam (.+?) hai$", text)
            if m:
                patch["user_name"] = m.group(1).strip()
            self.update_profile(patch)
        except Exception:
            pass

    def brain_apply(self, proposal_id: str) -> dict[str, Any]:
        """User approval ke baad hi apply. Sirf memory/hints/macros save hote hain."""
        store = self._brain_store_load()
        p = brain_dev.apply_proposal(store, proposal_id)
        if p is None:
            return {"ok": False, "error": f"proposal nahi mila: {proposal_id}"}
        self._brain_store_save(store)
        pref_text = (p.get("payload") or {}).get("preference_text")
        if pref_text:
            self._brain_mirror_preference(str(pref_text))
        return {"ok": True, "proposal": p, "learning": self.brain_learning_report()}

    def brain_learn_from_chat(self, kind: str, text: str) -> dict[str, Any]:
        store = self._brain_store_load()
        if kind == "preference":
            brain_dev.record_preference(store, text)
        else:
            brain_dev.record_hint(store, text, source="chat")
        self._brain_store_save(store)
        if kind == "preference":
            self._brain_mirror_preference(text)
        return {"kind": kind, "text": text}

    def brain_training_data(self) -> list[dict[str, Any]]:
        return brain_dev.training_data(self._brain_store_load())

    def _self_brain_path(self) -> str:
        root = self.workspace_root or os.getcwd()
        d = os.path.join(root, "data")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "self_brain.json")

    def _self_brain_dataset(self) -> tuple[list[dict[str, Any]], int]:
        samples = self_brain.seed_samples()
        exp_n = 0
        try:
            store = self._brain_store_load()
            seen: dict[str, dict[str, Any]] = {}
            for e in reversed(store.get("experiences") or []):
                if (
                    e.get("status") != "completed"
                    or not e.get("agent")
                    or not e.get("capabilities")
                ):
                    continue
                key = e.get("normalized") or brain_dev.normalize_instruction(
                    e.get("instruction", "")
                )
                if key and key not in seen:
                    seen[key] = {
                        "instruction": e.get("instruction", ""),
                        "agent": e["agent"],
                        "capability": e["capabilities"][0],
                        "source": "experience",
                    }
            exp_samples = list(seen.values())
            samples += exp_samples
            exp_n = len(exp_samples)
            # World Brain se training: har built-in topic ek research sample hai —
            # knowledge badhega to self-brain bhi samajhdar hoga.
            try:
                for _ke in knowledge.all_builtin():
                    samples.append(
                        {
                            "instruction": f"{_ke.get('topic', '')} kya hai",
                            "agent": "research",
                            "capability": "research.fetch",
                            "source": "knowledge",
                        }
                    )
            except Exception:
                pass
        except Exception:
            pass
        return samples, exp_n

    def build_self_brain(self, *, source: str = "manual") -> dict[str, Any]:
        prev = self_brain.load_artifact(self._self_brain_path())
        samples, _exp_n = self._self_brain_dataset()
        try:
            trained_on = len(self._brain_store_load().get("experiences") or [])
        except Exception:
            trained_on = 0
        artifact = self_brain.make_artifact(
            samples, source=source, trained_on_experiences=trained_on, prev=prev
        )
        self_brain.save_artifact(self._self_brain_path(), artifact)
        st = self.self_brain_status()
        st["ok"] = True
        return st

    def self_brain_status(self) -> dict[str, Any]:
        art = self_brain.load_artifact(self._self_brain_path())
        if not art:
            return {
                "built": False,
                "version": 0,
                "samples": 0,
                "seed_samples": 0,
                "experience_samples": 0,
                "agent_accuracy_pct": 0,
                "capability_accuracy_pct": 0,
                "trained_on_experiences": 0,
                "history": [],
            }
        return {
            "built": True,
            "version": int(art.get("version") or 0),
            "trained_at": art.get("trained_at", ""),
            "source": art.get("source", ""),
            "samples": int(art.get("samples") or 0),
            "seed_samples": int(art.get("seed_samples") or 0),
            "experience_samples": int(art.get("experience_samples") or 0),
            "knowledge_samples": int(art.get("knowledge_samples") or 0),
            "agent_accuracy_pct": int(art.get("agent_accuracy_pct") or 0),
            "capability_accuracy_pct": int(art.get("capability_accuracy_pct") or 0),
            "eval_note": art.get("eval_note", ""),
            "trained_on_experiences": int(art.get("trained_on_experiences") or 0),
            "history": art.get("history") or [],
        }

    def _self_brain_summary(self) -> dict[str, Any]:
        try:
            st = self.self_brain_status()
            return {
                "built": st["built"],
                "version": st["version"],
                "agent_accuracy_pct": st["agent_accuracy_pct"],
                "samples": st["samples"],
            }
        except Exception:
            return {"built": False, "version": 0, "agent_accuracy_pct": 0, "samples": 0}

    def _self_brain_suggest(self, instruction: str) -> dict[str, Any] | None:
        try:
            return self_brain.suggest(
                self_brain.load_artifact(self._self_brain_path()), instruction
            )
        except Exception:
            return None

    def evolve_brain(self) -> dict[str, Any]:
        before = self.self_brain_status()
        reflected = self.brain_reflect()
        after = self.build_self_brain(source="evolve")
        return {
            "ok": True,
            "before": {
                "version": before["version"],
                "agent_accuracy_pct": before["agent_accuracy_pct"],
            },
            "after": {
                "version": after["version"],
                "agent_accuracy_pct": after["agent_accuracy_pct"],
                "capability_accuracy_pct": after["capability_accuracy_pct"],
                "samples": after["samples"],
            },
            "reflect": {"proposals": reflected.get("proposals") or []},
            "self_brain": after,
        }

    def _knowledge_path(self) -> str:
        root = self.workspace_root or os.getcwd()
        d = os.path.join(root, "data")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "learned_knowledge.json")

    def _knowledge_entries(self) -> list[dict[str, Any]]:
        return knowledge.all_builtin() + knowledge.load_learned(self._knowledge_path())

    def knowledge_report(self) -> dict[str, Any]:
        learned = knowledge.load_learned(self._knowledge_path())
        return knowledge.knowledge_report(self._knowledge_entries(), learned=len(learned))

    def _knowledge_summary(self) -> dict[str, Any]:
        try:
            rep = self.knowledge_report()
            bl = rep.get("by_level") or {}
            return {
                "total": rep.get("total", 0),
                "beginner": bl.get("beginner", 0),
                "intermediate": bl.get("intermediate", 0),
                "advanced": bl.get("advanced", 0),
                "learned": rep.get("learned", 0),
            }
        except Exception:
            return {"total": 0, "beginner": 0, "intermediate": 0, "advanced": 0, "learned": 0}

    @staticmethod
    def _knowledge_small(entry: dict[str, Any]) -> dict[str, Any]:
        return {
            k: entry.get(k)
            for k in ("id", "topic", "title", "domain", "level", "source", "source_url")
        }

    def knowledge_search(
        self, query: str, level: str | None = None, limit: int = 3
    ) -> list[dict[str, Any]]:
        return [
            {"score": s, "entry": self._knowledge_small(e)}
            for s, e in knowledge.search(self._knowledge_entries(), query, level=level, limit=limit)
        ]

    def _knowledge_context(self, msg: str) -> str:
        try:
            entry, score = knowledge.best_match(
                self._knowledge_entries(), msg, knowledge.level_from_text(msg)
            )
            if entry and score >= 2:
                return f"{entry.get('title', '')} ({entry.get('level', '')}): {str(entry.get('answer', ''))[:350]}"
        except Exception:
            pass
        return ""

    def _knowledge_reply(self, entry: dict[str, Any]) -> str:
        src_line = ""
        if entry.get("source") == "internet" and entry.get("source_url"):
            src_line = f"\n— World Brain (internet se seekha tha: {entry.get('source_url')})"
        else:
            src_line = (
                f"\n— World Brain ({entry.get('domain', '')}, {entry.get('level', '')} level)"
            )
        return f"{entry.get('title', '')} ({entry.get('level', '')}):\n{entry.get('answer', '')}{src_line}"

    def knowledge_ask(
        self, question: str, level: str | None = None, try_web: bool = False
    ) -> dict[str, Any]:
        lvl = level or knowledge.level_from_text(question)
        entry, score = knowledge.best_match(self._knowledge_entries(), question, lvl)
        if entry and score >= 2:
            return {
                "ok": True,
                "mode": "knowledge",
                "reply": self._knowledge_reply(entry),
                "entry": self._knowledge_small(entry),
                "score": score,
            }
        if try_web:
            out = self.brain_learn_web(question)
            if out.get("ok") and out.get("entry"):
                return {
                    "ok": True,
                    "mode": "knowledge_learned",
                    "reply": self._knowledge_reply(out["entry"]),
                    "entry": self._knowledge_small(out["entry"]),
                }
            return {
                "ok": False,
                "mode": "knowledge_error",
                "reply": f"Iska jawab mere world brain me nahi hai aur internet se bhi nahi mil paya ({out.get('error', 'network')}). Bolo: 'internet se seekho <topic>' to main khud seekh lunga.",
            }
        return {
            "ok": False,
            "mode": "knowledge_miss",
            "reply": "Ye mere world brain me abhi nahi hai boss. 'internet se seekho <topic>' bolo to main internet se seekh kar bataunga.",
        }

    def brain_learn_web(self, topic: str, fetcher: Any = None) -> dict[str, Any]:
        """Internet se nayi jaankari gather karo, brain me jodo, khud ko retrain karo."""
        topic = re.sub(r"\s+", " ", str(topic or "")).strip()
        if len(topic) < 2:
            return {"ok": False, "error": "Topic bahut chhota hai.", "topic": topic}
        learned = knowledge.load_learned(self._knowledge_path())
        existing = knowledge.find_learned(learned, topic)
        if existing:
            return {
                "ok": True,
                "already": True,
                "entry": existing,
                "topic": topic,
                "learning": self.knowledge_report(),
                "self_brain": self._self_brain_summary(),
            }
        builtin_entry, bscore = knowledge.best_match(knowledge.all_builtin(), topic)
        if builtin_entry and bscore >= 3:
            return {
                "ok": True,
                "already": True,
                "builtin": True,
                "entry": builtin_entry,
                "topic": topic,
                "learning": self.knowledge_report(),
                "self_brain": self._self_brain_summary(),
            }
        try:
            entry = knowledge.learn_from_web(topic, fetcher=fetcher)
        except Exception as e:
            return {"ok": False, "error": str(e), "topic": topic}
        learned, _added = knowledge.add_learned(learned, entry)
        knowledge.save_learned(self._knowledge_path(), learned)
        try:
            store = self._brain_store_load()
            brain_dev.record_hint(
                store,
                f"Internet se seekha: {entry.get('title', topic)} — {((entry.get('facts') or [''])[0])[:120]}",
                source="web_learn",
            )
            self._brain_store_save(store)
        except Exception:
            pass
        try:
            sb = self.build_self_brain(source="learn")
            sb_small = {
                "version": sb.get("version"),
                "agent_accuracy_pct": sb.get("agent_accuracy_pct"),
            }
        except Exception:
            sb_small = {}
        return {
            "ok": True,
            "already": False,
            "entry": entry,
            "topic": topic,
            "learning": self.knowledge_report(),
            "self_brain": sb_small,
        }
