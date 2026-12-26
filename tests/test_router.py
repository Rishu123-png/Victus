"""Phase 4 hybrid router: policy, privacy gate, health fallback, stats.

Saare tests offline/deterministic hain — prober fake inject hota hai,
network kabhi nahi chalta.
"""

from victus.gateway import GroqProvider
from victus.router import Route, RouteHealth, Router
from victus.service import VictusService


def _route(name: str, kind: str, model: str = "m1", priority: int = 10, **kw) -> Route:
    prov = "groq" if kind == "cloud" else "openai_compatible"
    base = "https://api.groq.com/openai/v1" if kind == "cloud" else "http://127.0.0.1:11434/v1"
    return Route(
        name=name,
        provider=prov,
        base_url=base,
        model=model,
        kind=kind,
        priority=priority,
        **kw,
    )


def _healthy(_route: Route) -> RouteHealth:
    return RouteHealth(reachable=True, model_present=True)


def _down(_route: Route) -> RouteHealth:
    return RouteHealth(reachable=False, detail="connection refused")


def test_sensitive_blocks_cloud_without_allow() -> None:
    routes = [_route("local/m1", "local"), _route("cloud/m1", "cloud")]
    locked = Router(routes, allow_cloud=False, prober=_healthy)
    kinds = [r.kind for r in locked.candidates("planner", privacy="sensitive")]
    assert kinds == ["local"]

    opened = Router(routes, allow_cloud=True, prober=_healthy)
    kinds = [r.kind for r in opened.candidates("planner", privacy="sensitive")]
    assert set(kinds) == {"local", "cloud"}


def test_complex_prefers_cloud_auto_prefer_local_overrides() -> None:
    routes = [_route("local/m1", "local"), _route("cloud/m1", "cloud")]
    auto = Router(routes, prober=_healthy)
    assert auto.candidates("planner", complexity="complex")[0].kind == "cloud"
    assert auto.candidates("planner", complexity="standard")[0].kind == "local"
    assert auto.candidates("planner", complexity="simple")[0].kind == "local"

    local_first = Router(routes, prefer="local", prober=_healthy)
    assert local_first.candidates("planner", complexity="complex")[0].kind == "local"


def test_decide_fallback_and_stats() -> None:
    routes = [_route("local/m1", "local"), _route("cloud/m1", "cloud")]

    def prober(route: Route) -> RouteHealth:
        return _down(route) if route.kind == "local" else _healthy(route)

    router = Router(routes, prober=prober)
    chosen = router.decide("planner")
    assert chosen[0].kind == "cloud"  # pehla usable hi asal choice hai
    router.record_choice(chosen[0].name, "planner")
    st = router.stats()
    assert st["decisions"] == 1
    assert st["fallbacks"] == 1
    assert st["choices"] == {"planner:cloud/m1": 1}


def test_decide_no_usable_returns_candidates_anyway() -> None:
    routes = [_route("local/m1", "local")]
    router = Router(routes, prober=_down)
    chosen = router.decide("planner")
    assert [r.name for r in chosen] == ["local/m1"]  # build-anyway contract
    snap = router.snapshot()
    assert snap[0]["usable"] is False


def test_purpose_filter() -> None:
    routes = [
        _route("local/chatonly", "local", purposes=("chat",)),
        _route("local/any", "local"),
    ]
    router = Router(routes, prober=_healthy)
    names = [r.name for r in router.candidates("planner")]
    assert names == ["local/any"]


def test_service_models_status_and_routing_config(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    svc.save_brain_config(
        {
            "enabled": True,
            "provider": "openai_compatible",
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "qwen3:8b",
            "routing": {"allow_cloud": True, "prefer": "cloud", "vram_budget_mb": 2048},
        }
    )
    loaded = svc.load_brain_config()
    assert loaded["routing"] == {
        "allow_cloud": True,
        "prefer": "cloud",
        "vram_budget_mb": 2048,
    }
    svc._route_prober = _healthy
    st = svc.models_status()
    assert st["policy"]["allow_cloud"] is True
    assert st["policy"]["prefer"] == "cloud"
    assert any(r["name"] == "local/qwen3:8b" for r in st["routes"])
    assert all(r["usable"] for r in st["routes"] if r["name"] == "local/qwen3:8b")
    assert st["routes_line"].startswith("Router(")


def test_build_gateway_privacy_and_complex(tmp_path, monkeypatch) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    svc._route_prober = _healthy
    svc.save_brain_config(
        {
            "enabled": True,
            "provider": "groq",
            "model": "llama-3.3-70b-versatile",
        }
    )
    monkeypatch.setenv("GROQ_API_KEY", "fake-key-test")

    # complex + normal privacy -> cloud primary (explicit groq config)
    gw, model = svc.build_gateway(complexity="complex", privacy="normal")
    assert gw is not None and model == "llama-3.3-70b-versatile"
    assert isinstance(gw.provider, GroqProvider)

    # sensitive context -> cloud blocked; local catalogue route ya rule fallback
    gw2, _ = svc.build_gateway(privacy="sensitive")
    assert gw2 is None or not isinstance(gw2.provider, GroqProvider)
    assert svc._route_stats["decisions"] >= 2


def test_brain_status_routes_line_without_probe(tmp_path) -> None:
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    svc.save_brain_config(
        {
            "enabled": True,
            "provider": "openai_compatible",
            "base_url": "http://127.0.0.1:11434/v1",
            "model": "qwen3:8b",
        }
    )
    # prober nahi lagaya: brain_status probe=False use karta hai, network nahi
    bs = svc.brain_status()
    assert bs["routes_line"].startswith("Router(")
    assert any(r["name"] == "local/qwen3:8b" for r in bs["routes"])
    assert bs["routing"]["allow_cloud"] is False
