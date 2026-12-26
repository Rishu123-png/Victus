"""Brain config/gateway section of VictusService (Phase 3 split)."""

from __future__ import annotations

import json
import os
from typing import Any

from . import (
    agents,
)
from .config import find_config, load_config
from .gateway import Budget, Gateway, GroqProvider, ModelProfile, OpenAICompatibleProvider
from .runtime import is_killed
from .service_base import ServiceBase
from .service_pc import _load_mcp_configs


def _probe_ollama_tags(url: str) -> dict[str, Any]:
    import urllib.request

    with urllib.request.urlopen(url, timeout=2.5) as resp:
        data: dict[str, Any] = json.loads(resp.read().decode("utf-8", errors="replace"))
        return data


class BrainMixin(ServiceBase):
    def _load_config(self) -> Any:
        path = find_config(self.config_path)
        if path is None:
            return None
        try:
            return load_config(path)
        except Exception:
            return None

    def _brain_config_path(self) -> str:
        base = os.path.dirname(self.db_path) or "."
        return os.path.join(base, "brain_config.json")

    def load_brain_config(self) -> dict[str, Any]:
        path = self._brain_config_path()
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save_brain_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        cur = self.load_brain_config()
        allowed = {
            "enabled",
            "provider",
            "base_url",
            "model",
            "chat_model",
            "planner_model",
            "api_key_env",
            "timeout_s",
        }
        for k, v in (patch or {}).items():
            if k in allowed:
                cur[k] = v
        # Never persist API keys to disk (audit H3): a key passed here stays
        # in memory for this process only; use env vars for persistence.
        # Legacy plaintext keys already on disk are scrubbed on every save.
        if patch and str(patch.get("api_key") or "").strip():
            self._ephemeral_api_key = str(patch["api_key"]).strip()
        cur.pop("api_key", None)
        # normalize
        if "enabled" in cur:
            cur["enabled"] = bool(cur["enabled"])
        if "timeout_s" in cur:
            try:
                cur["timeout_s"] = max(5, min(300, int(cur["timeout_s"])))
            except Exception:
                cur["timeout_s"] = 60
        for k in ("provider", "base_url", "model", "chat_model", "planner_model", "api_key_env"):
            if k in cur and cur[k] is not None:
                cur[k] = str(cur[k]).strip()
        path = self._brain_config_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return cur

    def brain_status(self) -> dict[str, Any]:
        cfg = self._load_config()
        runtime = self.load_brain_config()
        planner_cfg = dict(cfg.planner) if cfg and cfg.planner else {}
        # resolve effective values (env > runtime > toml)
        env_base_url = os.environ.get("VICTUS_LLM_BASE_URL", "").strip()
        env_model = os.environ.get("VICTUS_LLM_MODEL", "").strip()
        env_provider = os.environ.get("VICTUS_LLM_PROVIDER", "").strip()
        env_enabled = os.environ.get("VICTUS_LLM_ENABLED", "").strip().lower()
        enabled = bool(planner_cfg.get("enabled", False))
        if "enabled" in runtime:
            enabled = bool(runtime.get("enabled"))
        if env_enabled in {"1", "true", "yes", "on"}:
            enabled = True
        if env_enabled in {"0", "false", "no", "off"}:
            enabled = False
        if env_base_url or env_model:
            enabled = True
        provider_name = env_provider or str(
            runtime.get("provider") or planner_cfg.get("provider", "openai_compatible")
        )
        base_url = env_base_url or str(
            runtime.get("base_url") or planner_cfg.get("base_url", "http://127.0.0.1:11434/v1")
        )
        default_model = str(runtime.get("model") or planner_cfg.get("model", ""))
        chat_model = env_model or str(
            runtime.get("chat_model") or planner_cfg.get("chat_model") or default_model
        )
        planner_model = env_model or str(
            runtime.get("planner_model") or planner_cfg.get("planner_model") or default_model
        )
        timeout_s = int(runtime.get("timeout_s") or planner_cfg.get("timeout_s", 60) or 60)
        gw, resolved_model = self.build_gateway()
        return {
            "enabled": enabled,
            "llm_enabled": enabled,
            "provider": provider_name,
            "base_url": base_url,
            "model": planner_model or resolved_model,
            "chat_model": chat_model,
            "planner_model": planner_model,
            "resolved_model": resolved_model,
            "timeout_s": timeout_s,
            "gateway_ready": gw is not None,
            "planner_mode": "gateway" if gw is not None else "rule",
            "config_loaded": cfg is not None,
            "workspace_root": str(self.workspace_root or os.getcwd()),
            "local_first": provider_name != "groq",
            "config_source": "env+runtime+toml",
            "runtime_config_path": self._brain_config_path(),
            "brain_learn": self._brain_learn_summary(),
            "self_brain": self._self_brain_summary(),
            "knowledge": self._knowledge_summary(),
            "offline_capable": True,
            "model_required": False,
            "runtime_config": {k: v for k, v in runtime.items() if k != "api_key"},
            "api_key_source": (
                "env"
                if os.environ.get("VICTUS_LLM_API_KEY")
                else "memory"
                if str(getattr(self, "_ephemeral_api_key", "") or "")
                else "legacy_file"
                if str(runtime.get("api_key") or "")
                else "none"
            ),
        }

    def test_brain(self, prompt: str = "Reply with exactly: VICTUS_OK") -> dict[str, Any]:
        gw, model = self.build_gateway()
        if gw is None or not model:
            return {
                "ok": False,
                "enabled": False,
                "model": model,
                "error": "Brain LLM is not enabled/configured. Enable local Ollama/OpenAI-compatible endpoint in Brain settings.",
            }
        try:
            resp = gw.complete(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                department="core",
                max_tokens=64,
                temperature=0,
            )
            text = ((resp.get("choices") or [{}])[0].get("message") or {}).get("content", "")
            return {"ok": True, "model": model, "reply": str(text)[:500]}
        except Exception as e:
            return {"ok": False, "model": model, "error": str(e)}

    def brain_detect(self, _probe: Any = None) -> dict[str, Any]:
        """Asli brain check: Ollama model server reachable hai ya nahi.

        Config ON hona kaafi nahi — model server (Ollama + pulled model)
        machine par hona chahiye. Victus ka brain software installed hai;
        yeh batata hai model mila ya laptop par install karna hai.
        """
        st = self.brain_status()
        base = str(st.get("base_url") or "")
        origin = base[:-3] if base.endswith("/v1") else base.rstrip("/")
        probe = _probe or _probe_ollama_tags
        candidates = [origin + "/api/tags"] if origin else []
        if "11434" not in origin:
            candidates.append("http://127.0.0.1:11434/api/tags")
        models: list[str] = []
        reachable = False
        used = None
        error = None
        for url in candidates:
            try:
                data = probe(url) or {}
                models = [
                    str(m.get("name"))
                    for m in (data.get("models") or [])
                    if isinstance(m, dict) and m.get("name")
                ]
                reachable = True
                used = url
                break
            except Exception as e:
                error = str(e)
        configured_model = str(st.get("model") or "")
        model_present = any(
            configured_model and (m == configured_model or m.startswith(configured_model))
            for m in models
        )
        if reachable and model_present:
            rec = f"Brain ready hai — Ollama chal raha hai aur {configured_model} model installed hai."
        elif reachable:
            rec = (
                f"Ollama chal raha hai lekin {configured_model or 'koi model'} nahi mila. "
                f"Laptop par chalao: ollama pull {configured_model or 'qwen3:8b'}"
            )
        else:
            rec = (
                "Ollama nahi mila. Laptop par Ollama install karke model pull karo "
                "(ollama pull qwen3:8b) — Victus ka brain tab ON hoga. Tab tak Victus "
                "rule-based local mode me safe chalega."
            )
        return {
            "configured_url": base,
            "configured_model": configured_model,
            "reachable": reachable,
            "ollama_url": used,
            "models": models,
            "model_present": model_present,
            "error": error,
            "recommendation": rec,
        }

    def _brain_socket_reachable(self) -> bool:
        try:
            import socket
            from urllib.parse import urlparse

            u = urlparse(str(self.brain_status().get("base_url") or ""))
            host = u.hostname or "127.0.0.1"
            if u.port:
                port = u.port
            elif host in ("127.0.0.1", "localhost"):
                port = 11434
            else:
                port = 443 if u.scheme == "https" else 80
            s = socket.socket()
            s.settimeout(0.35)
            try:
                return s.connect_ex((host, port)) == 0
            finally:
                s.close()
        except Exception:
            return False

    def agents_status(self) -> dict[str, Any]:
        """Har agent ka asal status: kya working hai, kya baki hai."""
        import platform as _platform

        brain_on = self._brain_socket_reachable()
        plat = _platform.system()
        is_win = plat == "Windows"
        out: list[dict[str, Any]] = []
        for a in agents.list_agents():
            notes: list[str] = []
            pending: list[str] = []
            status = "working"
            name = a["name"]
            if name == "boss":
                notes.append(
                    "Brain LLM ON hai (Ollama reachable) — gateway planning + smart chat active."
                    if brain_on
                    else "Brain LLM OFF hai (Ollama model server is machine par nahi mila) — "
                    "abhi Victus apne built-in brain (World Brain + Self-Brain + coding/screen control) se chal raha hai — koi model install karna zaroori nahi. "
                    "Ollama lagao to smart baat-cheet extra milega (optional)."
                )
            elif name == "coding":
                notes.append(
                    "Workspace read/write/patch + allowlisted commands + tests run. LLM brain par aur behtar planning hoti hai."
                )
            elif name == "research":
                notes.append("DDG-first web search + fetch/summarise. Network chahiye hota hai.")
            elif name == "voice":
                notes.append(
                    "Offline clean/edit/route + macros + vocabulary chalta hai. Brain ON hone par LLM polish aur behtar hota hai."
                )
            elif name == "app":
                notes.append(
                    "PC care (system.info), reminders, morning brief, lock PC + clipboard padhna, open/focus/type/screenshot/hotkey aur WhatsApp draft (approval-gated, kabhi auto-send nahi). MCP tool calls (mcp.call) bhi yahin se approval ke saath hote hain. Screen padhna (screenshot/OCR/windows) aur control (app kholna, type karna) bhi approval ke baad — bina model ke bhi chalta hai."
                )
                if not is_win:
                    status = "partial"
                    pending.append(
                        f"app.action (open/focus/type/click) sirf Windows laptop par chalega — is machine par platform '{plat}' hai, wahan unsupported."
                    )
            elif name == "media":
                status = "partial"
                notes.append(
                    "SVG card asal me render hota hai (exports/ me file banti hai) aur social post ka ready draft banta hai (data/social_drafts/)."
                )
                pending.append(
                    "Asal video render aur asal social posting abhi nahi hota — Victus card/draft banata hai; post tum khud karoge (koi account auto-use nahi hota)."
                )
            out.append(
                {
                    "name": name,
                    "title": a["title"],
                    "capabilities": a["capabilities"],
                    "status": status,
                    "notes": notes,
                    "pending": pending,
                }
            )
        try:
            _sb = self.self_brain_status()
            _kn = self._knowledge_summary()
            _ln = self.brain_learning_report()
            _layers = {
                "core": "kernel+executor+approval",
                "brain_llm": "on" if brain_on else "off (local rules)",
                "self_brain": f"v{_sb.get('version', 0)} · {_sb.get('agent_accuracy_pct', 0)}% · {_sb.get('samples', 0)} samples",
                "world_brain": f"{_kn.get('total', 0)} topics · {_kn.get('learned', 0)} learned",
                "learning": f"{_ln.get('stage', '')}",
                "voice": "offline clean/edit/route",
                "mcp_servers": len(_load_mcp_configs(self.db_path)),
                "media": "svg-render + draft-post",
            }
        except Exception:
            _layers = {}
        return {"agents": out, "platform": plat, "brain_reachable": brain_on, "layers": _layers}

    def build_gateway(self, purpose: str = "planner") -> tuple[Gateway | None, str | None]:
        cfg = self._load_config()
        runtime = self.load_brain_config()

        # Env overrides (easy local-first setup)
        env_base_url = os.environ.get("VICTUS_LLM_BASE_URL", "").strip()
        env_model = os.environ.get("VICTUS_LLM_MODEL", "").strip()
        env_provider = os.environ.get("VICTUS_LLM_PROVIDER", "").strip()
        env_api_key = os.environ.get("VICTUS_LLM_API_KEY", "").strip()
        env_enabled = os.environ.get("VICTUS_LLM_ENABLED", "").strip().lower()

        planner_cfg = dict(cfg.planner) if cfg and cfg.planner else {}
        enabled = bool(planner_cfg.get("enabled", False))
        if "enabled" in runtime:
            enabled = bool(runtime.get("enabled"))
        if env_enabled in {"1", "true", "yes", "on"}:
            enabled = True
        if env_enabled in {"0", "false", "no", "off"}:
            enabled = False
        if env_base_url or env_model:
            enabled = True

        provider_name = env_provider or str(
            runtime.get("provider") or planner_cfg.get("provider", "openai_compatible")
        )
        base_url = env_base_url or str(
            runtime.get("base_url") or planner_cfg.get("base_url", "http://127.0.0.1:11434/v1")
        )
        default_model = str(runtime.get("model") or planner_cfg.get("model", ""))
        chat_model = str(
            runtime.get("chat_model") or planner_cfg.get("chat_model") or default_model
        )
        planner_model = str(
            runtime.get("planner_model") or planner_cfg.get("planner_model") or default_model
        )
        picked = (
            planner_model
            if purpose == "planner"
            else (chat_model if purpose == "chat" else default_model)
        )
        model_id = env_model or picked
        api_key_env = str(runtime.get("api_key_env") or planner_cfg.get("api_key_env", "") or "")
        api_key = (
            env_api_key
            or str(getattr(self, "_ephemeral_api_key", "") or "")
            or (os.environ.get(api_key_env, "") if api_key_env else "")
            or str(runtime.get("api_key") or "")
        )
        timeout_s = float(runtime.get("timeout_s") or planner_cfg.get("timeout_s", 60))

        # Backward-compatible fallback: pick a planning model name from catalogue
        if not model_id and cfg and cfg.models:
            enabled_models = [m for m in cfg.models if m.get("enabled", True)]
            chosen = None
            for m in enabled_models:
                uses = [str(u).lower() for u in (m.get("use_for") or [])]
                if any("planning" in u for u in uses):
                    chosen = m
                    break
            if chosen is None and enabled_models:
                chosen = enabled_models[0]
            if chosen:
                model_id = str(chosen.get("id", ""))

        if not enabled:
            return None, model_id or None

        try:
            if provider_name == "groq":
                # Optional legacy adapter; only used when explicitly configured.
                key = api_key or os.environ.get("GROQ_API_KEY", "")
                provider: OpenAICompatibleProvider = GroqProvider(key, timeout=timeout_s)
            else:
                provider = OpenAICompatibleProvider(
                    base_url=base_url,
                    api_key=api_key,
                    timeout=timeout_s,
                    provider_name=provider_name,
                )
        except Exception:
            return None, model_id or None

        catalogue: list[ModelProfile] = []
        for m in cfg.models if cfg else []:
            try:
                catalogue.append(
                    ModelProfile(
                        id=str(m["id"]),
                        provider=str(m.get("provider", provider_name)),
                        context=int(m.get("context", 8192)),
                        tools=bool(m.get("tools", False)),
                        json_mode=bool(m.get("json_mode", False)),
                        vision=bool(m.get("vision", False)),
                        cost_per_mtok_in=float(m.get("cost_per_mtok_in", 0.0)),
                        cost_per_mtok_out=float(m.get("cost_per_mtok_out", 0.0)),
                        latency=str(m.get("latency", "normal")),
                    )
                )
            except Exception:
                continue
        if model_id and not any(p.id == model_id for p in catalogue):
            catalogue.append(
                ModelProfile(
                    id=model_id, provider=provider_name, context=32768, tools=True, json_mode=True
                )
            )

        budgets = {
            name: Budget(tokens_allowed=int(limit))
            for name, limit in ((cfg.budgets if cfg else {}) or {}).items()
        }
        gw = Gateway(
            provider=provider,
            catalogue=tuple(catalogue)
            or (
                ModelProfile(
                    id=model_id or "local-planner",
                    provider=provider_name,
                    context=32768,
                    tools=True,
                    json_mode=True,
                ),
            ),
            budgets=budgets,
            default_budget_tokens=int(cfg.budgets.get("default", 100000) if cfg else 100000),
            strict_budgets=False,
            kill_switch=lambda: is_killed(self.db_path),
        )
        return gw, model_id or None
