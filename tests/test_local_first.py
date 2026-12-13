from __future__ import annotations

from victus.gateway import OpenAICompatibleProvider
from victus.service import VictusService


def test_openai_compatible_provider_endpoint() -> None:
    p = OpenAICompatibleProvider(base_url="http://127.0.0.1:11434/v1/")
    assert p.endpoint == "http://127.0.0.1:11434/v1/chat/completions"
    assert p.api_key == ""


def test_service_build_gateway_disabled_by_default(tmp_path, monkeypatch) -> None:
    # No env overrides, config has planner.enabled=false
    monkeypatch.delenv("VICTUS_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("VICTUS_LLM_MODEL", raising=False)
    monkeypatch.delenv("VICTUS_LLM_API_KEY", raising=False)
    monkeypatch.delenv("VICTUS_LLM_ENABLED", raising=False)
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    gw, model = svc.build_gateway()
    assert gw is None
    # model may be configured name but gateway not enabled
    assert model == "qwen3:8b"


def test_service_build_gateway_env_override_enables(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("VICTUS_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("VICTUS_LLM_MODEL", "qwen3:8b")
    monkeypatch.delenv("VICTUS_LLM_API_KEY", raising=False)
    svc = VictusService(str(tmp_path / "t.db"), workspace_root=str(tmp_path))
    gw, model = svc.build_gateway()
    assert gw is not None
    assert model == "qwen3:8b"
    assert gw.provider.provider_name == "openai_compatible"
