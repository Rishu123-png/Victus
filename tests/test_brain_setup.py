"""Ollama brain-setup: detect, install plan, config write, CLI paths."""

import json

from victus import brain_setup
from victus import cli as cli_mod


def test_detect_with_fake_probe() -> None:
    det = brain_setup.detect_ollama(probe=lambda url: {"models": [{"name": "qwen3:8b"}]})
    assert det["reachable"] is True
    assert det["models"] == ["qwen3:8b"]
    assert det["url"].endswith("/api/tags") and "//api" not in det["url"]


def test_detect_unreachable() -> None:
    def boom(url):
        raise ConnectionError("refused")

    det = brain_setup.detect_ollama(probe=boom)
    assert det["reachable"] is False
    assert "refused" in det["error"]


def test_install_plan_strings() -> None:
    w = brain_setup.install_plan("windows", model="qwen3:8b")
    assert any("winget" in c for c in w["install_commands"])
    assert w["pull_command"] == "ollama pull qwen3:8b"
    l = brain_setup.install_plan("linux")
    assert any("ollama.com/install.sh" in c for c in l["install_commands"])


def test_write_brain_config_preserves_existing(tmp_path) -> None:
    p = tmp_path / "brain_config.json"
    p.write_text('{"api_key": "secret-x"}', encoding="utf-8")
    cfg = brain_setup.write_brain_config(str(p), model="qwen3:8b")
    assert cfg["api_key"] == "secret-x"
    assert cfg["model"] == "qwen3:8b" and cfg["enabled"] is True
    saved = json.loads(p.read_text(encoding="utf-8"))
    assert saved["base_url"].endswith("11434/v1")


def test_cli_brain_setup_ready_path(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("VICTUS_DB_PATH", str(tmp_path / "victus.db"))
    monkeypatch.setattr(
        brain_setup,
        "detect_ollama",
        lambda *a, **k: {
            "reachable": True,
            "url": "http://127.0.0.1:11434/api/tags",
            "models": ["qwen3:8b"],
            "error": None,
        },
    )
    assert cli_mod.main(["brain-setup"]) == 0
    cfg = json.loads((tmp_path / "brain_config.json").read_text(encoding="utf-8"))
    assert cfg["model"] == "qwen3:8b" and cfg["enabled"] is True


def test_cli_brain_setup_missing_path(monkeypatch) -> None:
    monkeypatch.setattr(
        brain_setup,
        "detect_ollama",
        lambda *a, **k: {
            "reachable": False,
            "url": "http://127.0.0.1:11434/api/tags",
            "models": [],
            "error": "refused",
        },
    )
    assert cli_mod.main(["brain-setup"]) == 1
