"""Brain config/gateway section of VictusService (Phase 3 split)."""

from __future__ import annotations

import json
import os
from typing import Any

from . import (
    agents,
)
from .config import find_config, load_config
from .gateway import (
    Budget,
    Gateway,
    GroqProvider,
    ModelProfile,
    OpenAICompatibleProvider,
    Provider,
)
from .router import Route, Router, host_is_local, is_usable, routes_line
from .runtime import is_killed
from .service_base import ServiceBase
from .service_pc import _load_mcp_configs


def _probe_ollama_tags(url: str) -> dict[str, Any]:
    import urllib.request

    with urllib.request.urlopen(url, timeout=2.5) as resp:
        data: dict[str, Any] = json.loads(resp.read().decode("utf-8", errors="replace"))
        return data


def _keyring_store(provider: str, secret: str) -> bool:
    """API key ko OS credential store me daalo (Windows Credential Manager
    via keyring). Keyring na ho ya fail ho to False — caller memory-only
    fallback par rehta hai. Key kabhi file/event/response me nahi jati."""
    try:
        import keyring

        keyring.set_password(f"victus:{provider}:default", "api_key", secret)
        return True
    except Exception:
        return False


def _keyring_load(provider: str) -> str:
    try:
        import keyring

        return str(keyring.get_password(f"victus:{provider}:default", "api_key") or "")
    except Exception:
        return ""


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
            "routing",
            "timeout_s",
        }
        for k, v in (patch or {}).items():
            if k in allowed:
                cur[k] = v
        # Never persist API keys to (tracked/plain) disk files (audit H3):
        # settings se aayi key process memory me turant live hoti hai, aur
        # OS credential store (keyring) me bhi save hoti hai taaki restart
        # ke baad bhi "direct connect" rahe. Legacy plaintext keys already
        # on disk are scrubbed on every save.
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
        if patch and str(patch.get("api_key") or "").strip():
            _provider_name = str(cur.get("provider") or "openai_compatible")
            _secret = str(patch["api_key"]).strip()
            if _keyring_store(_provider_name, _secret):
                _cache: dict[str, str] = getattr(self, "_keyring_cache", None) or {}
                _cache[_provider_name] = _secret
                self._keyring_cache = _cache
        if "routing" in cur:
            _r = cur["routing"] if isinstance(cur["routing"], dict) else {}
            _clean: dict[str, Any] = {}
            if "allow_cloud" in _r:
                _clean["allow_cloud"] = bool(_r["allow_cloud"])
            if _r.get("prefer") in {"auto", "local", "cloud"}:
                _clean["prefer"] = str(_r["prefer"])
            if "vram_budget_mb" in _r:
                try:
                    _clean["vram_budget_mb"] = max(256, min(65536, int(_r["vram_budget_mb"])))
                except Exception:
                    pass
            cur["routing"] = _clean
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
        _router = self._router("planner")
        _snap = _router.snapshot(probe=False)
        _settings = self._routing_settings()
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
                else "credential_store"
                if self._stored_api_key(provider_name)
                else "legacy_file"
                if str(runtime.get("api_key") or "")
                else "none"
            ),
            "routes": _snap,
            "routes_line": routes_line(
                _snap,
                prefer=str(_settings["prefer"]),
                allow_cloud=bool(_settings["allow_cloud"]),
            ),
            "routing": _settings,
            "route_stats": getattr(self, "_route_stats", None)
            or {"decisions": 0, "fallbacks": 0, "no_route": 0, "choices": {}},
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

    def _stored_api_key(self, provider: str) -> str:
        """OS credential store se provider ki saved key (per-provider cached).
        Keyring unavailable ho to "" — env/memory chain iske bina chalti hai."""
        _raw = getattr(self, "_keyring_cache", None)
        cache: dict[str, str] = _raw if isinstance(_raw, dict) else {}
        self._keyring_cache = cache
        if provider in cache:
            return str(cache[provider] or "")
        val = _keyring_load(provider)
        cache[provider] = val
        return val

    def _brain_effective(self, purpose: str) -> dict[str, Any]:
        """Effective brain settings (env > runtime > toml) — build_gateway ka purana resolution."""
        cfg = self._load_config()
        runtime = self.load_brain_config()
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
            or self._stored_api_key(provider_name)
            or str(runtime.get("api_key") or "")
        )
        timeout_s = float(runtime.get("timeout_s") or planner_cfg.get("timeout_s", 60))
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
        return {
            "cfg": cfg,
            "runtime": runtime,
            "enabled": enabled,
            "provider": provider_name,
            "base_url": base_url,
            "model": model_id,
            "api_key": api_key,
            "api_key_env": api_key_env,
            "timeout_s": timeout_s,
        }

    def _routing_settings(self) -> dict[str, Any]:
        """Router policy: runtime routing dict + env overrides (env jeetta hai)."""
        runtime = self.load_brain_config()
        _routing_raw = runtime.get("routing")
        routing: dict[str, Any] = _routing_raw if isinstance(_routing_raw, dict) else {}
        allow_cloud = bool(routing.get("allow_cloud", False))
        env_cloud = os.environ.get("VICTUS_ROUTER_ALLOW_CLOUD", "").strip().lower()
        if env_cloud in {"1", "true", "yes", "on"}:
            allow_cloud = True
        elif env_cloud in {"0", "false", "no", "off"}:
            allow_cloud = False
        prefer = (
            str(os.environ.get("VICTUS_ROUTER_PREFER", "") or routing.get("prefer", "auto"))
            .strip()
            .lower()
        )
        if prefer not in {"auto", "local", "cloud"}:
            prefer = "auto"
        try:
            vram = int(routing.get("vram_budget_mb", 4096))
        except Exception:
            vram = 4096
        env_vram = os.environ.get("VICTUS_ROUTER_VRAM_BUDGET_MB", "").strip()
        if env_vram:
            try:
                vram = int(env_vram)
            except ValueError:
                pass
        return {
            "allow_cloud": allow_cloud,
            "prefer": prefer,
            "vram_budget_mb": max(256, min(65536, vram)),
        }

    def _model_routes(self, purpose: str, eff: dict[str, Any]) -> list[Route]:
        """Registry: primary resolved route + enabled catalogue models, deduped."""
        provider_name = str(eff["provider"])
        base_url = str(eff["base_url"])
        model_id = str(eff["model"])
        timeout_s = float(eff["timeout_s"])
        primary_kind = (
            "cloud" if provider_name == "groq" or not host_is_local(base_url) else "local"
        )
        routes: list[Route] = [
            Route(
                name=f"{primary_kind}/{model_id or 'default'}",
                provider=provider_name,
                base_url=base_url,
                model=model_id,
                kind=primary_kind,
                purposes=(),
                priority=10,
                api_key_env=str(
                    eff["api_key_env"] or ("GROQ_API_KEY" if provider_name == "groq" else "")
                ),
                timeout_s=timeout_s,
            )
        ]
        cfg = eff["cfg"]
        purpose_map = {
            "planning": "planner",
            "coding": "planner",
            "routing": "chat",
            "chat": "chat",
            "conversation": "chat",
        }
        local_base = base_url if primary_kind == "local" else "http://127.0.0.1:11434/v1"
        _catalogue: list[dict[str, Any]] = list(cfg.models) if cfg else []
        for m in _catalogue:
            if not m.get("enabled", True):
                continue
            mid = str(m.get("id", "")).strip()
            if not mid:
                continue
            purposes = tuple(
                sorted(
                    {
                        purpose_map[str(u).lower()]
                        for u in (m.get("use_for") or [])
                        if str(u).lower() in purpose_map
                    }
                )
            )
            mprov = str(m.get("provider", "")).lower()
            mbase = str(m.get("base_url", "") or "")
            if mprov == "groq" or (mbase and not host_is_local(mbase)):
                prov = mprov or "groq"
                routes.append(
                    Route(
                        name=f"cloud/{mid}",
                        provider=prov,
                        base_url=mbase or "https://api.groq.com/openai/v1",
                        model=mid,
                        kind="cloud",
                        purposes=purposes,
                        priority=60,
                        api_key_env=str(
                            m.get("api_key_env") or ("GROQ_API_KEY" if prov == "groq" else "")
                        ),
                        timeout_s=timeout_s,
                        context=int(m.get("context", 32768)),
                    )
                )
            else:
                routes.append(
                    Route(
                        name=f"local/{mid}",
                        provider="openai_compatible",
                        base_url=local_base,
                        model=mid,
                        kind="local",
                        purposes=purposes,
                        priority=50,
                        timeout_s=timeout_s,
                        context=int(m.get("context", 32768)),
                    )
                )
        best: dict[tuple[str, str, str], Route] = {}
        for r in routes:
            key = (r.provider, r.base_url.rstrip("/"), r.model)
            if key not in best or r.priority < best[key].priority:
                best[key] = r
        return sorted(best.values(), key=lambda r: (r.priority, r.name))

    def _router(self, purpose: str = "planner", eff: dict[str, Any] | None = None) -> Router:
        """Cached Router per purpose (config fingerprint badle to rebuild)."""
        if eff is None:
            eff = self._brain_effective(purpose)
        settings = self._routing_settings()
        cfg = eff["cfg"]
        fingerprint = (
            purpose,
            str(eff["provider"]),
            str(eff["base_url"]),
            str(eff["model"]),
            str(eff["timeout_s"]),
            bool(settings["allow_cloud"]),
            str(settings["prefer"]),
            int(settings["vram_budget_mb"]),
            tuple(
                (str(m.get("id", "")), bool(m.get("enabled", True)))
                for m in (cfg.models if cfg else [])
            ),
            id(getattr(self, "_route_prober", None)),
        )
        cache = getattr(self, "_router_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self._router_cache = cache
        hit = cache.get(purpose)
        if hit is not None and hit[0] == fingerprint:
            hit_router: Router = hit[1]
            return hit_router
        router = Router(
            self._model_routes(purpose, eff),
            allow_cloud=bool(settings["allow_cloud"]),
            prefer=str(settings["prefer"]),
            vram_budget_mb=int(settings["vram_budget_mb"]),
            prober=getattr(self, "_route_prober", None),
        )
        cache[purpose] = (fingerprint, router)
        return router

    def _provider_for_route(self, route: Route, eff: dict[str, Any]) -> Provider:
        timeout_s = float(route.timeout_s or eff["timeout_s"] or 60)
        if route.provider == "groq":
            key = (str(eff["api_key"] or "") or os.environ.get("GROQ_API_KEY", "")).strip()
            return GroqProvider(key, timeout=timeout_s)
        key = os.environ.get(route.api_key_env, "").strip() if route.api_key_env else ""
        if not key and route.model == str(eff["model"]):
            key = str(eff["api_key"] or "")
        return OpenAICompatibleProvider(
            base_url=route.base_url,
            api_key=key,
            timeout=timeout_s,
            provider_name=route.provider,
        )

    def _bump_route_stats(
        self, purpose: str, route_name: str, *, fell_back: bool, no_route: bool
    ) -> None:
        stats = getattr(self, "_route_stats", None)
        if not isinstance(stats, dict):
            stats = {"decisions": 0, "fallbacks": 0, "no_route": 0, "choices": {}}
            self._route_stats = stats
        stats["decisions"] = int(stats.get("decisions", 0)) + 1
        if fell_back:
            stats["fallbacks"] = int(stats.get("fallbacks", 0)) + 1
        if no_route:
            stats["no_route"] = int(stats.get("no_route", 0)) + 1
        if route_name:
            choices: dict[str, Any] = stats.setdefault("choices", {})
            key = f"{purpose}:{route_name}"
            choices[key] = int(choices.get(key, 0)) + 1

    def models_status(self) -> dict[str, Any]:
        """Router snapshot with fresh health probes (CLI/endpoint ke liye)."""
        settings = self._routing_settings()
        router = self._router("planner")
        snap = router.snapshot(probe=True)
        stats = getattr(self, "_route_stats", None)
        if not isinstance(stats, dict):
            stats = {"decisions": 0, "fallbacks": 0, "no_route": 0, "choices": {}}
        return {
            "routes": snap,
            "routes_line": routes_line(
                snap,
                prefer=str(settings["prefer"]),
                allow_cloud=bool(settings["allow_cloud"]),
            ),
            "policy": settings,
            "stats": stats,
        }

    def build_gateway(
        self, purpose: str = "planner", *, complexity: str = "standard", privacy: str = "normal"
    ) -> tuple[Gateway | None, str | None]:
        """Hybrid router se route chuno, phir validated Gateway banao.

        Koi healthy route na mile to pehli candidate phir bhi banti hai
        (purana behavior) — asal call fail hone par planner rule-fallback
        leta hai. Brain disabled ho to hamesha (None, model). Kernel policy
        har step par alag se lagti hai; ye sirf model chunav hai.
        """
        eff = self._brain_effective(purpose)
        model_id = str(eff["model"] or "")
        if not eff["enabled"]:
            return None, model_id or None
        cfg = eff["cfg"]
        router = self._router(purpose, eff)
        ordered = router.decide(purpose, complexity=complexity, privacy=privacy)
        if not ordered:
            self._bump_route_stats(purpose, "", fell_back=False, no_route=True)
            return None, model_id or None
        chosen = next((r for r in ordered if is_usable(router.health(r))), ordered[0])
        router.record_choice(chosen.name, purpose)
        self._bump_route_stats(
            purpose, chosen.name, fell_back=chosen is not ordered[0], no_route=False
        )
        try:
            provider = self._provider_for_route(chosen, eff)
        except Exception:
            return None, chosen.model or None
        model_id = chosen.model
        provider_name = chosen.provider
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
