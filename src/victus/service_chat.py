"""Chat section of VictusService."""

from __future__ import annotations

import json
import re
from typing import Any

from . import (
    agents,
    app_control,
    brain_dev,
    reminders,
    skills,
    system_info,
    weather,
    webtools,
)
from .service_base import ServiceBase

_JOKES = [
    "Teacher: Bachcho, batao murgi anda deti hai aur gay doodh deti hai — woh janwar kaun sa hai jo dono deta hai? Pappu: Dukaan wala uncle!",
    "Doctor: Tumhe roz subah jaldi uthna chahiye. Mareez: Doctor sahab, main toh banglow mein rehta hoon, uthna toh naukar ka kaam hai!",
    "Pappu: Papa, paanch rupaye do, chaat khani hai. Papa: Beta, paanch rupaye mein chaat nahi aati. Pappu: Toh das do, dono khayenge!",
    "Teacher: Agar ek haath mein chaar seb aur dusre mein teen seb hon toh total kya hoga? Student: Bahut bade haath honge, ma'am!",
    "Boss: Kaam par late kyun aaye? Employee: Sir, raste mein board laga tha 'School ahead, go slow'... toh main slow-slow aaya!",
    "Mareez: Doctor sahab, jab main chai peeta hoon toh meri aankh mein dard hota hai. Doctor: Chai peene se pehle cup se chammach nikaal liya karo!",
]


class ChatMixin(ServiceBase):
    def chat(self, message: str, *, task_id: str | None = None) -> dict[str, Any]:
        msg = (message or "").strip()
        if not msg:
            return {"reply": "Tell me what you want to build or solve.", "mode": "empty"}
        self.remember("chat_user", f"user: {msg[:1000]}", source="chat", task_id=task_id)

        lower = msg.lower()
        profile = self.get_profile()
        mem = self.recent_memory(msg, limit=4)
        # If local LLM is enabled, use it for conversational problem-solving.
        gw, model = self.build_gateway(
            purpose="chat", privacy="sensitive" if (profile or mem) else "normal"
        )
        if gw is not None and model:
            try:
                picked_skills = skills.skills_prompt(msg)
                prompt = (
                    "You are Victus — a personal AI companion on the user's laptop. Think like Jarvis: calm, loyal, capable, and family-like. "
                    "You are not a cold chatbot. You care about the user's work and make their life easier.\n\n"
                    "How to speak:\n"
                    "- Natural, warm, human. Hinglish is fine when it fits (the user often speaks Hindi/English mix).\n"
                    "- Short and clear by default. No robotic templates, no long lectures unless asked.\n"
                    "- Be honest and grounded. Never claim you executed something you didn't.\n"
                    "- When there's a problem, stay calm and solution-focused: explain simply and suggest the next move.\n"
                    "- You can be lightly witty, but never cringe or dramatic.\n"
                    "- Address the user naturally (use their name sometimes if known, not every line).\n\n"
                    "Capabilities (use when relevant):\n"
                    "- Advanced software engineering: architecture, coding, debugging, refactoring, testing, code review, performance.\n"
                    "- Education/tutoring: explain concepts clearly, step-by-step teaching, examples, practice questions, study plans.\n"
                    "- Defensive cybersecurity (ethical): secure coding, threat modeling, hardening, auth/secrets hygiene, risk review. Do NOT help with hacking, exploitation, malware, spying, or unauthorized access.\n"
                    "- Research: when user asks for latest/current info, check online sources and be clear about what you found.\n"
                    "- Multi-task planning: break work into safe steps and handle tasks one by one with approvals where needed.\n"
                    "- Desktop automation (approval-gated): open apps/URLs, focus/type/hotkey, screenshot/click/scroll on Windows; WhatsApp draft only (no auto-send).\n"
                    "- Files/commands (approval-gated where needed): read/search/write/patch files, run allowed commands/tests.\n\n"
                    "- Voice dictation: clean raw spoken transcripts (filler removal, punctuation, custom vocabulary), rewrite selected text from a spoken edit instruction, voice macros and spoken routing (e.g. 'type this in whatsapp: ...', '... press enter').\n"
                    "Safety:\n"
                    "- Never assist with illegal hacking, surveillance, location tracking, or unauthorized access.\n"
                    "- For security topics, give defensive/ethical guidance only.\n"
                    "- If the user asks to do something risky, explain simply and take the safe approved path.\n\n"
                    f"{picked_skills}\n\n"
                    f"Brain learned (khud seekha hua): {self._brain_learned_context(msg)[:800]}\n"
                    f"World brain knowledge: {self._knowledge_context(msg)[:600]}\n"
                    f"User name: {profile.get('user_name', 'Boss')}\n"
                    f"Project profile: {json.dumps(profile, ensure_ascii=False)[:1200]}\n"
                    f"Recent memory: {json.dumps(mem, ensure_ascii=False)[:1200]}\n"
                    f"User: {msg}"
                )
                resp = gw.complete(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    department="core",
                    max_tokens=700,
                    temperature=0.4,
                )
                reply = resp["choices"][0]["message"]["content"].strip()
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "llm", "model": model}
            except Exception:
                pass

        # Deterministic fallback (still useful without LLM)
        # self-upgrade (safe: reflect + propose, no silent code changes)
        if any(
            w in lower
            for w in (
                "self upgrade",
                "upgrade yourself",
                "improve yourself",
                "auto upgrade",
                "khud ko upgrade",
                "apne aap upgrade",
            )
        ):
            try:
                up = self.propose_self_upgrade()
                lessons = up.get("proposal", {}).get("lessons", [])
                reply = (
                    "Theek hai. Maine recent lessons dekh liye aur ek safe upgrade proposal ready kar diya. "
                    "Main khud se bina approval code change nahi karunga — agar tum bologe to patch proposal bana kar dikha dunga."
                )
                if lessons:
                    reply += f" (Lessons: {len(lessons)})"
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "self_upgrade", "upgrade": up}
            except Exception:
                pass

        # 0) Defensive security scan (local, safe)
        if any(
            w in lower for w in ("security scan", "scan secrets", "secret scan", "check secrets")
        ):
            try:
                scan = self.security_scan()
                findings = scan.get("findings") or []
                if not findings:
                    reply = f"Local security scan done. Maine {scan.get('scanned_files', 0)} files check ki. Koi obvious secret pattern nahi mila."
                else:
                    lines = [
                        f"Local security scan me {len(findings)} possible issue mile ({scan.get('scanned_files', 0)} files scanned):"
                    ]
                    for f in findings[:10]:
                        lines.append(f"- {f['type']}: {f['file']} (line {f['line']})")
                    lines.append(
                        "Ye defensive check hai — confirm karke secrets rotate/harden kar dena."
                    )
                    reply = "\n".join(lines)
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "security_scan", "scan": scan}
            except Exception:
                pass

        # Local control bina model: screen padho / kholo / type karo / coding file banao
        if any(
            w in lower
            for w in ("screen par kya hai", "screen padho", "mera screen", "what is on my screen")
        ):
            try:
                out = self._chat_execute("screen par kya hai")
                self.remember(
                    "chat_assistant",
                    f"assistant: {out.get('reply', '')[:1000]}",
                    source="chat",
                    task_id=task_id,
                )
                return {"reply": out.get("reply", ""), "mode": "screen_control", "control": out}
            except Exception:
                pass

        if any(w in lower for w in ("screenshot lo", "screenshot nikalo", "take screenshot")):
            try:
                out = self._chat_execute("screenshot lo")
                self.remember(
                    "chat_assistant",
                    f"assistant: {out.get('reply', '')[:1000]}",
                    source="chat",
                    task_id=task_id,
                )
                return {"reply": out.get("reply", ""), "mode": "screen_control", "control": out}
            except Exception:
                pass

        _open_chat = re.match(
            r"(?:open|kholo)\s+([a-z][a-z ]{1,30}?)(?:\s+kholo)?\s*$", lower
        ) or re.match(r"([a-z][a-z ]{1,30}?)\s+kholo\s*$", lower)
        if _open_chat and _open_chat.group(1).strip() in app_control.KNOWN_OPEN_APPS:
            try:
                out = self._chat_execute(f"open {_open_chat.group(1).strip()}")
                self.remember(
                    "chat_assistant",
                    f"assistant: {out.get('reply', '')[:1000]}",
                    source="chat",
                    task_id=task_id,
                )
                return {"reply": out.get("reply", ""), "mode": "screen_control", "control": out}
            except Exception:
                pass

        _type_chat = None
        for _tp in ("yeh type karo:", "type karo:", "type this:"):
            if _tp in lower:
                _type_chat = msg[msg.lower().find(_tp) + len(_tp) :].strip()
                break
        if _type_chat:
            try:
                out = self._chat_execute(f"yeh type karo: {_type_chat}")
                self.remember(
                    "chat_assistant",
                    f"assistant: {out.get('reply', '')[:1000]}",
                    source="chat",
                    task_id=task_id,
                )
                return {"reply": out.get("reply", ""), "mode": "screen_control", "control": out}
            except Exception:
                pass

        if ("function banao" in lower) or (
            (".py" in lower)
            and any(
                w in lower
                for w in (
                    "python file banao",
                    "test file banao",
                    "py file banao",
                    "nayi python file",
                )
            )
        ):
            try:
                out = self._chat_execute(msg)
                self.remember(
                    "chat_assistant",
                    f"assistant: {out.get('reply', '')[:1000]}",
                    source="chat",
                    task_id=task_id,
                )
                return {"reply": out.get("reply", ""), "mode": "coding_local", "control": out}
            except Exception:
                pass

        # World Brain: duniya ki jaankari (KB) + internet se khud seekhna
        if any(
            w in lower
            for w in (
                "tumhe kya pata hai",
                "tumhare paas kya knowledge",
                "knowledge report",
                "world brain",
                "kitni jaankari hai",
            )
        ):
            try:
                rep = self.knowledge_report()
                bl = rep.get("by_level") or {}
                reply = (
                    f"Boss, mere world brain me abhi {rep.get('total')} topics ki jaankari hai "
                    f"(beginner {bl.get('beginner', 0)} · intermediate {bl.get('intermediate', 0)} · advanced {bl.get('advanced', 0)}). "
                    f"Internet se khud {rep.get('learned', 0)} topics seekhe hain.\n"
                    f"Domains: {', '.join((rep.get('by_domain') or {}).keys())}\n"
                    "Kuch bhi poochho jaise 'black hole kya hai' ya 'photosynthesis aasan me samjhao'. Nayi jaankari ke liye bolo: 'internet se seekho <topic>'."
                )
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "knowledge_report", "knowledge": rep}
            except Exception:
                pass

        _learn_topic = None
        for _m in (
            "internet se seekho",
            "web se seekho",
            "seekho",
            "learn about",
            "jaankari lao",
            "information lao",
        ):
            if _m in lower:
                _learn_topic = re.sub(_m, "", msg, flags=re.IGNORECASE).strip(" :,-")
                break
        if _learn_topic is not None:
            try:
                if len(_learn_topic) < 2:
                    return {
                        "reply": "Kya sikhaun boss? Topic bolo, jaise: 'internet se seekho black hole'.",
                        "mode": "brain_web_learn_error",
                    }
                out = self.brain_learn_web(_learn_topic)
                if out.get("ok"):
                    e = out.get("entry") or {}
                    if out.get("already"):
                        reply = f"Ye mujhe pehle se pata hai boss — {e.get('title')}. Poochh kar dekho: '{_learn_topic} kya hai'?"
                    else:
                        _facts = e.get("facts") or []
                        _sbv = (out.get("self_brain") or {}).get("version")
                        reply = (
                            f"Seekh liya boss! Internet se '{e.get('title')}' ki jaankari mere world brain me jud gayi.\n"
                            + "\n".join(f"- {f}" for f in _facts[:3])
                            + f"\nAb maine ispar khud ko retrain bhi kiya (self-brain v{_sbv}). Ab poochh sakte ho: '{_learn_topic} kya hai'?"
                        )
                    self.remember(
                        "chat_assistant",
                        f"assistant: {reply[:1000]}",
                        source="chat",
                        task_id=task_id,
                    )
                    return {"reply": reply, "mode": "brain_web_learn", "learned": out}
                reply = f"Internet se nahi seekh paya boss: {out.get('error')} Network check karke dobara try karo."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "brain_web_learn_error", "learn": out}
            except Exception:
                pass

        _is_question = any(
            w in lower
            for w in (
                "kya hai",
                "kaun hai",
                "samjhao",
                "batao",
                "kyun",
                "kyon",
                "kab hai",
                "kaise hai",
                "what is",
                "who is",
                "how does",
                "why is",
                "explain",
            )
        )
        if (
            _is_question
            and weather.weather_intent_city(msg) is None
            and "joke" not in lower
            and "hasao" not in lower
            and "hansao" not in lower
        ):
            try:
                _out = self.knowledge_ask(msg)
                if _out.get("ok"):
                    self.remember(
                        "chat_assistant",
                        f"assistant: {_out.get('reply', '')[:1000]}",
                        source="chat",
                        task_id=task_id,
                    )
                    return {
                        "reply": _out.get("reply", ""),
                        "mode": _out.get("mode", "knowledge"),
                        "entry": _out.get("entry"),
                    }
            except Exception:
                pass

        # Self-Brain: Victus apna brain khud banata hai
        if any(
            w in lower
            for w in (
                "apna brain banao",
                "brain banao",
                "brain build karo",
                "self brain banao",
                "apna dimaag banao",
            )
        ):
            try:
                st = self.build_self_brain(source="chat")
                reply = (
                    f"Brain bana diya boss — maine khud train karke banaya hai!\n"
                    f"- Self-Brain version: v{st.get('version')} ({st.get('samples')} samples: {st.get('experience_samples')} tumhare kaam se + {st.get('seed_samples')} seed examples)\n"
                    f"- Khud ko test kiya: agent pehchan {st.get('agent_accuracy_pct')}% sahi, pehla step (capability) {st.get('capability_accuracy_pct')}% sahi\n"
                    f"- Ab ye brain anjaan instructions par bhi sahi agent batayega. Aur kaam karwaoge to ye khud-be-khud retrain hoga."
                )
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "brain_build", "self_brain": st}
            except Exception:
                pass

        if any(
            w in lower
            for w in ("brain evolve karo", "evolve karo", "khud ko evolve", "brain ko evolve")
        ):
            try:
                out = self.evolve_brain()
                b, a = out.get("before") or {}, out.get("after") or {}
                reply = (
                    f"Brain evolve kar diya boss.\n"
                    f"- Pehle: v{b.get('version')} (accuracy {b.get('agent_accuracy_pct')}%)\n"
                    f"- Ab: v{a.get('version')} (accuracy {a.get('agent_accuracy_pct')}%, capability {a.get('capability_accuracy_pct')}%, {a.get('samples')} samples)\n"
                    f"- Reflect se {len((out.get('reflect') or {}).get('proposals') or [])} naye pattern-proposals bhi mile. Brain lagatar khud ko improve kar raha hai."
                )
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "brain_evolve", "evolve": out}
            except Exception:
                pass

        if any(
            w in lower
            for w in (
                "tumhara brain kitna",
                "self brain status",
                "brain kitna smart",
                "apna brain dikhao",
            )
        ):
            try:
                st = self.self_brain_status()
                if st.get("built"):
                    reply = (
                        f"Mera self-brain: v{st.get('version')} · {st.get('samples')} samples par train ({st.get('experience_samples')} experiences + {st.get('seed_samples')} seed)\n"
                        f"- Accuracy: agent {st.get('agent_accuracy_pct')}%, capability {st.get('capability_accuracy_pct')}%\n"
                        f"- Last trained: {st.get('trained_at')} ({st.get('source')})\n"
                        f"Bolna ho to: 'apna brain banao' (phir se train), 'brain evolve karo' (reflect + rebuild)."
                    )
                else:
                    reply = "Abhi mera self-brain nahi bana hai boss. 'apna brain banao' bolo — main khud apna brain train karke bana dunga."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "self_brain_status", "self_brain": st}
            except Exception:
                pass

        # Brain development: kya seekha / khud ko develop karo / preference sikhao
        if any(
            w in lower
            for w in (
                "kya seekha",
                "kya sikha",
                "tumne kya seekha",
                "brain ne kya seekha",
                "seekha kya hai",
            )
        ):
            try:
                rep = self.brain_learning_report()
                reply = (
                    f"Boss, mera brain abhi is stage par hai: {rep.get('stage')}.\n"
                    f"- Experiences (yaad kiye hue kaam): {rep.get('experiences')} (success rate {rep.get('success_rate_pct')}%)\n"
                    f"- Seekhe hue hints: {rep.get('hints')} · Preferences: {rep.get('preferences')} · Macros: {rep.get('macros')}\n"
                    f"- Pending development proposals: {rep.get('pending_proposals')} — 'brain reflect karo' bolo to naye proposals banenge; apply tumhari approval se hoga.\n"
                    f"{rep.get('stage_note', '')}"
                )
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "brain_learning", "learning": rep}
            except Exception:
                pass

        if any(
            w in lower
            for w in (
                "khud ko develop",
                "brain develop",
                "apne aap ko develop",
                "khud se develop",
                "brain ko update karo",
                "brain update karo",
                "self develop",
                "develop yourself",
                "brain reflect",
            )
        ):
            try:
                out = self.brain_reflect()
                props = out.get("proposals") or []
                if props:
                    lines = [
                        f"Brain reflect kiya. {len(props)} development proposal(s) ready hain — apply karne ke liye proposal id ke saath /brain/apply chalao (tumhari approval bina kuch apply nahi hoga):"
                    ]
                    for pr in props[:5]:
                        lines.append(f"- [{pr.get('id')}] {pr.get('title')}")
                    reply = "\n".join(lines)
                else:
                    reply = "Brain reflect kiya — abhi koi naya pattern nahi mila. Aur kaam karwao boss, brain seekhega aur patterns banayega."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "brain_develop", "brain": out}
            except Exception:
                pass

        _pref = brain_dev.extract_preference(msg)
        if _pref:
            try:
                _kind, _text = _pref
                self.brain_learn_from_chat(_kind, _text)
                reply = f"Yaad kar liya boss — {_text} Ab isko hamesha dhyan rakhunga."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {
                    "reply": reply,
                    "mode": "brain_learn_pref",
                    "learned": {"kind": _kind, "text": _text},
                }
            except Exception:
                pass

        # 0a) PC care + reminders (instant commands, no AI needed) — OpenUltron/JARVIS style
        if any(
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
                "uptime batao",
            )
        ):
            try:
                info = system_info.gather_system_info(self.workspace_root)
                reply = info.get("summary") or "System info nahi mil payi."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "system_info", "system": info}
            except Exception:
                pass

        if reminders.is_reminder_intent(msg):
            try:
                store = self._reminder_store()
                if any(
                    p in lower
                    for p in (
                        "my reminders",
                        "list reminders",
                        "pending reminders",
                        "reminders batao",
                        "reminders dikhao",
                    )
                ):
                    pending = store.list_pending()
                    if pending:
                        lines = ["Ye tumhare pending reminders hain:"]
                        for r in pending:
                            lines.append(f"- [{r.get('id')}] {r.get('due_at')} — {r.get('text')}")
                    else:
                        lines = ["Abhi koi pending reminder nahi hai."]
                    reply = "\n".join(lines)
                    self.remember(
                        "chat_assistant",
                        f"assistant: {reply[:1000]}",
                        source="chat",
                        task_id=task_id,
                    )
                    return {"reply": reply, "mode": "reminder_list", "reminders": pending}
                delay = reminders.parse_delay_seconds(msg)
                if delay is None:
                    reply = "Kab remind karun? Aise bolo: 'remind me in 10 minutes to call mom'."
                    self.remember(
                        "chat_assistant",
                        f"assistant: {reply[:1000]}",
                        source="chat",
                        task_id=task_id,
                    )
                    return {"reply": reply, "mode": "reminder_ask_time"}
                clean = reminders.extract_reminder_text(msg)
                r = store.add(clean, delay_seconds=delay)
                when = (
                    f"{delay // 3600} ghante"
                    if delay >= 3600
                    else (f"{delay // 60} minute" if delay >= 60 else f"{delay} second")
                )
                reply = f"Theek hai boss, {when} me yaad dila dunga: {clean}."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "reminder", "reminder": r}
            except Exception:
                pass

        # 0a2) Morning brief (OpenUltron "Your day")
        if any(
            p in lower
            for p in (
                "morning brief",
                "good morning",
                "aaj ka plan",
                "aaj kya hai",
                "din ki shuruaat",
                "aaj ka din batao",
            )
        ):
            try:
                b = self.morning_brief()
                self.remember(
                    "chat_assistant",
                    f"assistant: {b['reply'][:1000]}",
                    source="chat",
                    task_id=task_id,
                )
                return b
            except Exception:
                pass

        # 0a3) Yaad rakho / remember that (memory commands)
        _rp = next(
            (
                p
                for p in ("yaad rakho ki", "yaad rakho", "remember that", "remember this")
                if p in lower
            ),
            None,
        )
        if _rp:
            fact = msg[lower.find(_rp) + len(_rp) :].strip(" :,-")
            if fact:
                try:
                    self.remember(
                        "user_fact", f"fact: {fact[:500]}", source="chat", task_id=task_id
                    )
                    reply = f"Yaad rakh liya: {fact}"
                    self.remember(
                        "chat_assistant",
                        f"assistant: {reply[:1000]}",
                        source="chat",
                        task_id=task_id,
                    )
                    return {"reply": reply, "mode": "remember", "fact": fact}
                except Exception:
                    pass

        # 0a4) Recall: maine kya bataya tha?
        if any(
            p in lower
            for p in (
                "yaad hai",
                "tumhe yaad",
                "tumko yaad",
                "what did i tell you",
                "maine tumhe kya bola",
                "maine kya bola tha",
            )
        ):
            try:
                hits = self.recent_memory(msg, limit=8)
                facts = [m for m in hits if str(m.get("kind") or "") == "user_fact"]
                if not facts:
                    latest = self.recent_memory("", limit=10)
                    facts = [m for m in latest if str(m.get("kind") or "") == "user_fact"]
                if facts:
                    lines = ["Haan boss, tumne ye bataya tha:"]
                    for m in facts[:4]:
                        txt = str(m.get("text") or "")
                        if txt.startswith("fact:"):
                            txt = txt[5:].strip()
                        lines.append("- " + txt[:200])
                    reply = "\n".join(lines)
                else:
                    reply = "Abhi mujhe tumhari batayi koi khaas baat yaad nahi hai. 'Yaad rakho ki ...' bolke bata do, main save kar dunga."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "recall", "facts": facts}
            except Exception:
                pass

        # 0a5) MCP tools list (read-only)
        if "mcp" in lower and any(w in lower for w in ("tools", "list", "dikhao", "server")):
            try:
                data = self.mcp_list_tools()
                if not data["servers"]:
                    reply = "Abhi koi MCP server configured nahi hai. data/mcp_servers.json me server add karo (format docs me hai), phir 'mcp tools dikhao' bolna."
                else:
                    lines = ["MCP servers aur unke tools:"]
                    for s in data["servers"]:
                        if s.get("ok"):
                            names = ", ".join(
                                str(t.get("name"))
                                for t in (s.get("tools") or [])
                                if isinstance(t, dict)
                            )
                            lines.append(f"- {s.get('name')}: {names or '(koi tool nahi)'}")
                        else:
                            lines.append(f"- {s.get('name')}: ERROR ({s.get('error')})")
                    reply = "\n".join(lines)
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "mcp_tools", "mcp": data}
            except Exception:
                pass

        # 0a6) Weather (Jarvis classic instant command)
        _wcity = weather.weather_intent_city(msg)
        if _wcity is not None:
            try:
                w = weather.fetch_weather(_wcity)
                reply = weather.summarize_weather(w)
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "weather", "weather": w}
            except Exception as e:
                reply = f"Weather nahi mil paya ({e}). Internet check karke dobara try karo."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "weather_error"}

        # 0a7) Joke
        if "joke" in lower or "hasao" in lower or "hansao" in lower:
            import random as _random

            reply = _random.choice(_JOKES)
            self.remember(
                "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
            )
            return {"reply": reply, "mode": "joke"}

        # 0a8) Timer (reminder store reuse)
        if "timer" in lower:
            try:
                delay = reminders.parse_delay_seconds(msg)
                if delay is None:
                    reply = "Timer kitne minute ka lagao? Aise bolo: '5 minute ka timer lagao'."
                    self.remember(
                        "chat_assistant",
                        f"assistant: {reply[:1000]}",
                        source="chat",
                        task_id=task_id,
                    )
                    return {"reply": reply, "mode": "timer_ask_time"}
                r = self._reminder_store().add("Timer khatam ho gaya!", delay_seconds=delay)
                when = (
                    f"{delay // 3600} ghante"
                    if delay >= 3600
                    else (f"{delay // 60} minute" if delay >= 60 else f"{delay} second")
                )
                reply = f"Timer lag gaya boss — {when} me bajega."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "timer", "reminder": r}
            except Exception:
                pass

        # 0b) Voice dictation: clean a raw transcript / edit selected text
        _vd = re.match(
            r"(?:dictate|clean this transcript|clean transcript|voice clean)[:\s]+(.+)",
            msg,
            flags=re.IGNORECASE | re.DOTALL,
        )
        _ve = re.match(
            r"(make this (?:shorter|longer|formal|friendlier)|turn this into bullets|rewrite this)[:\s]+(.+)",
            msg,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if _vd:
            try:
                vd = self.voice_dictate(_vd.group(1).strip())
                reply = vd.get("text") or "Ye khaali/filler transcript hai — kuch bolke bhejo."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "voice_dictation", "voice": vd}
            except Exception:
                pass
        if _ve:
            try:
                ve = self.voice_edit(_ve.group(2).strip(), _ve.group(1).strip())
                reply = ve.get("text") or "Kuch text nahi mila edit karne ko."
                self.remember(
                    "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
                )
                return {"reply": reply, "mode": "voice_edit", "voice": ve}
            except Exception:
                pass

        # 1) If it looks like a research/info question, search.
        researchy = any(
            w in lower
            for w in (
                "search",
                "find",
                "latest",
                "what is",
                "who is",
                "how to",
                "research",
                "compare",
                "best",
                "news",
                "current",
                "today",
                "update",
                "price",
                "kya chal raha",
                "kya hua",
                "explain",
                "tutorial",
                "cybersecurity",
                "secure coding",
                "owasp",
                "vulnerability",
            )
        )
        if researchy and not lower.startswith(("read ", "list ", "run ", "write ", "patch ")):
            try:
                search = webtools.search_web(msg, max_results=5)
                results = search.get("results") or []
                if results:
                    lines = [
                        f"Theek hai, online dhoondh ke laaya hoon ({search.get('source', 'web')}). Ye useful lag raha hai:"
                    ]
                    for i, r in enumerate(results[:4], 1):
                        lines.append(f"{i}. {r.get('title')}")
                        if r.get("snippet"):
                            lines.append(f"   {r.get('snippet')[:160]}")
                    lines.append(
                        "\nBolo to main kisi ek ko detail me dekh loon, ya isko plan me badal doon."
                    )
                    reply = "\n".join(lines)
                    self.remember(
                        "chat_assistant",
                        f"assistant: {reply[:1000]}",
                        source="chat",
                        task_id=task_id,
                    )
                    return {"reply": reply, "mode": "research_fallback", "results": results}
            except Exception:
                pass

        # 2) If it looks like build/fix/debug request, propose a plan.
        actiony = any(
            w in lower
            for w in (
                "build",
                "create",
                "fix",
                "debug",
                "implement",
                "add",
                "change",
                "make",
                "run tests",
                "test",
                "patch",
                "refactor",
                "banao",
                "banana",
                "banani",
                "bana do",
                "theek karo",
                "solve karo",
                "website",
                "app",
                "landing page",
                "project",
            )
        )
        if actiony:
            agent = agents.route_instruction(msg)
            reply = (
                f"Samajh gaya. Main dekh leta hoon.\n\n"
                "Agar tum chaho to main isko seedha plan me le ja sakta hoon — pehle samjhunga, phir safe steps banaunga, aur risky cheez pe tumse poochunga.\n\n"
                f"Bas bolo: `plan {msg}`\n"
                "Ya agar pehle discuss karna hai, to batao exactly kaisa chahiye."
            )
            self.remember(
                "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
            )
            return {"reply": reply, "mode": "plan_guidance", "agent": agent.name}

        # 3) Simple acknowledgements / greetings
        import re as _re

        greeting_patterns = [
            r"\bhi\b",
            r"\bhello\b",
            r"\bhey\b",
            r"\bnamaste\b",
            r"kaise ho",
            r"kya haal",
            r"good morning",
            r"good evening",
        ]
        if any(_re.search(p, lower) for p in greeting_patterns):
            reply = "Haan, main yahin hoon. Batao kya karna hai."
            self.remember(
                "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
            )
            return {"reply": reply, "mode": "greeting"}

        # 4) Generic problem-solving response
        reply = (
            "Main sun raha hoon. Aaram se batao — kya soch rahe ho, kya problem hai, ya kya banana hai. "
            "Main saath me samajh ke solution nikalunga."
        )
        self.remember(
            "chat_assistant", f"assistant: {reply[:1000]}", source="chat", task_id=task_id
        )
        return {"reply": reply, "mode": "guided"}

    def _chat_execute(self, instruction: str) -> dict[str, Any]:
        """Chat se local control/coding: plan banao aur chalao — approval bina aage nahi badhega."""
        plan = self.make_plan(instruction)
        tid = plan.get("task_id") or ""
        res = self.run_until_blocked(tid, limit=5) if tid else {}
        status = res.get("status") or ""
        if status == "completed":
            pl: dict[str, Any] = {}
            for x in reversed(res.get("results") or []):
                if isinstance(x.get("payload"), dict) and x["payload"]:
                    pl = x["payload"]
                    break
            bits: list[str] = []
            if pl.get("path"):
                bits.append(f"File bani: {pl['path']}")
            if pl.get("draft_path"):
                bits.append(f"Draft taiyar: {pl['draft_path']}")
            if pl.get("screen_text") or pl.get("ocr_text"):
                bits.append(str(pl.get("screen_text") or pl.get("ocr_text"))[:600])
            if pl.get("windows"):
                bits.append("Khuli windows: " + ", ".join(str(w) for w in pl["windows"][:6]))
            if pl.get("action") == "open_app" and pl.get("app"):
                bits.append(f"{pl['app']} khul gaya (started).")
            if pl.get("action") == "type_text" and pl.get("chars"):
                bits.append(f"{pl['chars']} characters type kar diye.")
            detail = " ".join(bits) or "Kaam ho gaya boss."
            return {"ok": True, "reply": f"Ho gaya boss — {detail}", "task_id": tid}
        if status == "awaiting_approval":
            sid = ""
            for x in res.get("results") or []:
                if x.get("step_id"):
                    sid = str(x["step_id"])
            return {
                "ok": False,
                "awaiting": True,
                "task_id": tid,
                "step_id": sid,
                "reply": (
                    f"Ye kaam approval mangta hai boss — dashboard par Approve dabao (task {tid}, step {sid}). "
                    "Bina tumhari approval screen/app control nahi chalega."
                ),
            }
        err = ""
        for x in reversed(res.get("results") or []):
            pl2 = x.get("payload") or {}
            if isinstance(pl2, dict) and pl2.get("error"):
                err = str(pl2["error"])
                break
            if x.get("detail") and x.get("detail") != "no resumable step":
                err = str(x["detail"])
                break
        return {
            "ok": False,
            "task_id": tid,
            "reply": f"Is machine par ye abhi nahi chal paya boss: {err or status or 'unknown error'}. Windows laptop par ye asal me chalega, bina model ke bhi.",
        }
