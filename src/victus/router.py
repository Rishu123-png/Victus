"""Hybrid model router (Phase 4): registry + privacy-aware routing + health.

Central rule (ADR-0001): intelligence proposes, the kernel permits. Ye router
sirf *kaunsa model* route kare ye decide karta hai; har model ka output phir
bhi gateway schema-validation aur kernel policy se guzarta hai. Cloud route
kabhi automatic nahi — sensitive context (profile/memory) local-only rehta
hai jab tak user explicitly ``allow_cloud`` na set kare. Koi route healthy
na ho to caller rule-planner par gracefully fallback karta hai — Victus
bina model ke bhi chalta hai (model kabhi zaroori nahi).
"""

from __future__ import annotations

import ipaddress
import json
import os
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse


@dataclass(frozen=True)
class Route:
    """One model endpoint the router may choose."""

    name: str  # e.g. "local/qwen3:8b" / "cloud/llama-3.3-70b-versatile"
    provider: str  # groq | openai_compatible | ollama
    base_url: str
    model: str
    kind: str  # "local" | "cloud"
    purposes: tuple[str, ...] = ()  # empty = all purposes
    priority: int = 100  # lower = preferred within its kind tier
    api_key_env: str = ""
    timeout_s: float = 60.0
    context: int = 32768

    def allows_purpose(self, purpose: str) -> bool:
        return not self.purposes or purpose in self.purposes


@dataclass
class RouteHealth:
    reachable: bool = False
    model_present: bool | None = None  # None = unknown (endpoint ne list nahi di)
    size_mb: float | None = None  # local Ollama model size, jab available ho
    configured: bool = True  # cloud route ke liye API key env maujud hai ya nahi
    detail: str = ""
    checked_at: float = 0.0


Prober = Callable[[Route], RouteHealth]


def host_is_local(base_url: str) -> bool:
    """Loopback/LAN/private host = local route; public naam = cloud."""
    host = (urlparse(base_url).hostname or "").lower()
    if host in {"localhost"} or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def route_configured(route: Route) -> bool:
    """Cloud route ke liye key env maujud hona chahiye (bina network call)."""
    if route.api_key_env:
        return bool(os.environ.get(route.api_key_env, "").strip())
    return True


def _model_name_matches(have: str, want: str) -> bool:
    have_l, want_l = have.lower(), want.lower()
    return have_l == want_l or have_l.startswith(want_l + ":")


def _http_get_json(url: str, headers: dict[str, str], timeout: float) -> Any:
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def default_prober(route: Route) -> RouteHealth:
    """Real health probe: local Ollama /api/tags, cloud /models. Short timeouts."""
    if not route_configured(route):
        return RouteHealth(
            reachable=False,
            configured=False,
            detail=f"env {route.api_key_env} set nahi hai",
        )
    parsed = urlparse(route.base_url)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else route.base_url.rstrip("/")
    try:
        if route.kind == "local":
            data = _http_get_json(origin + "/api/tags", {"Accept": "application/json"}, 2.0)
            models = [m for m in (data.get("models") or []) if isinstance(m, dict)]
            match = next(
                (m for m in models if _model_name_matches(str(m.get("name", "")), route.model)),
                None,
            )
            size_mb = round(float(match.get("size", 0)) / 1048576, 1) if match else None
            return RouteHealth(
                reachable=True,
                model_present=match is not None,
                size_mb=size_mb,
                detail="ollama reachable"
                if match
                else f"{route.model} pull nahi hai (ollama pull {route.model})",
            )
        headers = {"Accept": "application/json"}
        key = os.environ.get(route.api_key_env, "").strip() if route.api_key_env else ""
        if key:
            headers["Authorization"] = f"Bearer {key}"
        data = _http_get_json(route.base_url.rstrip("/") + "/models", headers, 3.0)
        ids = [str(m.get("id", "")) for m in (data.get("data") or []) if isinstance(m, dict)]
        present = any(_model_name_matches(i, route.model) for i in ids)
        return RouteHealth(
            reachable=True,
            model_present=present if ids else None,
            detail="models endpoint reachable",
        )
    except Exception as e:
        return RouteHealth(reachable=False, configured=True, detail=str(e)[:120])


def is_usable(health: RouteHealth) -> bool:
    return health.reachable and health.configured and health.model_present is not False


class Router:
    """Deterministic routing policy over a route registry.

    Policy (roadmap §2): simple/local-first by default; complex tasks may
    prefer cloud (auto) but *sensitive* context stays local unless the user
    explicitly allowed cloud. ``prefer`` config overrides the complexity
    heuristic. Health results are cached briefly so probing stays cheap.
    """

    def __init__(
        self,
        routes: list[Route],
        *,
        allow_cloud: bool = False,
        prefer: str = "auto",
        vram_budget_mb: int = 4096,
        prober: Prober | None = None,
        probe_ttl_s: float = 30.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.routes = list(routes)
        self.allow_cloud = bool(allow_cloud)
        self.prefer = prefer if prefer in {"auto", "local", "cloud"} else "auto"
        self.vram_budget_mb = int(vram_budget_mb)
        self._prober: Prober = prober or default_prober
        self._ttl = float(probe_ttl_s)
        self._clock: Callable[[], float] = clock or time.time
        self._cache: dict[str, RouteHealth] = {}
        self._stats: dict[str, Any] = {
            "decisions": 0,
            "fallbacks": 0,
            "no_route": 0,
            "choices": {},
        }

    def candidates(
        self, purpose: str, *, complexity: str = "standard", privacy: str = "normal"
    ) -> list[Route]:
        """Policy-ordered routes (health abhi check nahi hua)."""
        pool = [r for r in self.routes if r.allows_purpose(purpose)]
        if privacy == "sensitive" and not self.allow_cloud:
            pool = [r for r in pool if r.kind != "cloud"]

        def kind_rank(r: Route) -> int:
            if self.prefer == "local":
                return 0 if r.kind == "local" else 1
            if self.prefer == "cloud":
                return 0 if r.kind == "cloud" else 1
            # auto: complex kaam cloud pehle, baaki sab local pehle (private+fast)
            if complexity == "complex":
                return 0 if r.kind == "cloud" else 1
            return 0 if r.kind == "local" else 1

        return sorted(pool, key=lambda r: (kind_rank(r), r.priority, r.name))

    def health(self, route: Route, *, force: bool = False) -> RouteHealth:
        now = self._clock()
        cached = self._cache.get(route.name)
        if cached is not None and not force and (now - cached.checked_at) < self._ttl:
            return cached
        try:
            result = self._prober(route)
        except Exception as e:
            result = RouteHealth(detail=str(e)[:120])
        result.checked_at = now
        self._cache[route.name] = result
        return result

    def decide(
        self, purpose: str, *, complexity: str = "standard", privacy: str = "normal"
    ) -> list[Route]:
        """Usable routes pehle (policy order barqarar), unhealthy baad me.

        Caller pehli usable route use karta hai; koi usable na ho to pehli
        candidate phir bhi return hoti hai (purana build-anyway behavior —
        asal call fail hone par planner rule-fallback leta hai).
        """
        self._stats["decisions"] = int(self._stats["decisions"]) + 1
        ordered = self.candidates(purpose, complexity=complexity, privacy=privacy)
        usable: list[Route] = []
        rest: list[Route] = []
        for route in ordered:
            (usable if is_usable(self.health(route)) else rest).append(route)
        if not ordered:
            self._stats["no_route"] = int(self._stats["no_route"]) + 1
        elif usable and ordered[0] not in usable:
            self._stats["fallbacks"] = int(self._stats["fallbacks"]) + 1
        return usable + rest

    def record_choice(self, route_name: str, purpose: str) -> None:
        choices: dict[str, Any] = self._stats["choices"]
        key = f"{purpose}:{route_name}"
        choices[key] = int(choices.get(key, 0)) + 1

    def stats(self) -> dict[str, Any]:
        return {
            "decisions": int(self._stats["decisions"]),
            "fallbacks": int(self._stats["fallbacks"]),
            "no_route": int(self._stats["no_route"]),
            "choices": dict(self._stats["choices"]),
        }

    def snapshot(self, *, probe: bool = True) -> list[dict[str, Any]]:
        """Status view for /brain, CLI aur dashboard. probe=False = bina network."""
        out: list[dict[str, Any]] = []
        for route in self.routes:
            if probe:
                h = self.health(route)
                reachable, present, size_mb, detail = (
                    h.reachable,
                    h.model_present,
                    h.size_mb,
                    h.detail,
                )
                configured = h.configured
            else:
                cached = self._cache.get(route.name)
                reachable = cached.reachable if cached else False
                present = cached.model_present if cached else None
                size_mb = cached.size_mb if cached else None
                detail = cached.detail if cached else "not probed"
                configured = route_configured(route)
            usable = bool(reachable and configured and present is not False)
            out.append(
                {
                    "name": route.name,
                    "provider": route.provider,
                    "base_url": route.base_url,
                    "model": route.model,
                    "kind": route.kind,
                    "purposes": list(route.purposes),
                    "priority": route.priority,
                    "configured": configured,
                    "reachable": reachable,
                    "model_present": present,
                    "size_mb": size_mb,
                    "usable": usable,
                    "vram_risk": bool(size_mb and size_mb > self.vram_budget_mb),
                    "detail": detail,
                }
            )
        return out


def routes_line(snapshot: list[dict[str, Any]], *, prefer: str, allow_cloud: bool) -> str:
    """Ek-line human summary dashboard/CLI ke liye."""
    if not snapshot:
        return "Router: koi model route configured nahi (rule/local brain)"
    parts: list[str] = []
    for r in snapshot:
        mark = "ready" if r["usable"] else ("key-missing" if not r["configured"] else "down")
        parts.append(f"{r['name']} [{mark}]")
    cloud = "cloud-allowed" if allow_cloud else "cloud-blocked-sensitive"
    return f"Router({prefer}, {cloud}): " + " · ".join(parts)
