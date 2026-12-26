"""Brain (Ollama) setup helpers: detect + install plan + config write.

Victus ka brain software pehle se andar hai — is module ka kaam hai
machine par Ollama model server detect karna, install steps dena,
model pull karna aur brain_config.json likhna. `victus brain-setup`
command aur installer scripts (install.ps1 / install.sh) isi par chalte hain.
"""

from __future__ import annotations

import json
import os
import platform
import urllib.request
from collections.abc import Callable
from typing import Any

DEFAULT_BASE_URL = "http://127.0.0.1:11434/v1"
DEFAULT_MODEL = "qwen3:8b"


def _probe_tags(url: str, timeout: float = 2.5) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        data: dict[str, Any] = json.loads(resp.read().decode("utf-8", errors="replace"))
        return data


def detect_ollama(
    base_url: str = DEFAULT_BASE_URL,
    *,
    probe: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Ollama server asal me reachable hai ya nahi + installed models."""
    origin = base_url[:-3] if base_url.endswith("/v1") else base_url.rstrip("/")
    url = origin + "/api/tags"
    fn = probe or _probe_tags
    try:
        data = fn(url) or {}
        models = [
            str(m.get("name"))
            for m in (data.get("models") or [])
            if isinstance(m, dict) and m.get("name")
        ]
        return {"reachable": True, "url": url, "models": models, "error": None}
    except Exception as e:
        return {"reachable": False, "url": url, "models": [], "error": str(e)}


def install_plan(os_name: str | None = None, model: str = DEFAULT_MODEL) -> dict[str, Any]:
    """Har OS par Ollama install + model pull ke exact commands."""
    osn = (os_name or platform.system()).lower()
    if "windows" in osn:
        return {
            "platform": "windows",
            "install_commands": [
                "winget install -e --id Ollama.Ollama",
                "# ya https://ollama.com/download se OllamaSetup.exe install karo",
            ],
            "pull_command": f"ollama pull {model}",
            "start_command": "Install ke baad Ollama tray app auto-start hota hai; warna: ollama serve",
            "notes": "Windows par pehli baar model pull me kuch GB download hoga — ek baar ka kaam hai.",
        }
    if "darwin" in osn:
        return {
            "platform": "macos",
            "install_commands": [
                "brew install ollama",
                "# ya https://ollama.com/download se macOS app install karo",
            ],
            "pull_command": f"ollama pull {model}",
            "start_command": "ollama serve",
            "notes": "Homebrew nahi hai to official .dmg app install karo.",
        }
    return {
        "platform": "linux",
        "install_commands": ["curl -fsSL https://ollama.com/install.sh | sh"],
        "pull_command": f"ollama pull {model}",
        "start_command": "Ollama install script systemd service bana deta hai; warna: ollama serve",
        "notes": "Linux installer `ollama serve` ko service ke roop me chala deta hai.",
    }


def brain_config(model: str = DEFAULT_MODEL, base_url: str = DEFAULT_BASE_URL) -> dict[str, Any]:
    return {
        "enabled": True,
        "provider": "ollama",
        "base_url": base_url,
        "model": model,
        "timeout_s": 120,
    }


def write_brain_config(
    path: str, model: str = DEFAULT_MODEL, base_url: str = DEFAULT_BASE_URL
) -> dict[str, Any]:
    """brain_config.json likho (existing keys jaise api_key preserve)."""
    cfg = brain_config(model, base_url)
    cur: dict[str, Any] = {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            cur = data
    except Exception:
        cur = {}
    cur.update(cfg)
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cur, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return cur


def pull_model(
    model: str = DEFAULT_MODEL,
    base_url: str = DEFAULT_BASE_URL,
    *,
    timeout: float = 3600,
) -> dict[str, Any]:
    """Ollama server ko bolke model download karwao (server chalta hona chahiye)."""
    origin = base_url[:-3] if base_url.endswith("/v1") else base_url.rstrip("/")
    payload = json.dumps({"name": model, "stream": False}).encode("utf-8")
    req = urllib.request.Request(
        origin + "/api/pull",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data: dict[str, Any] = json.loads(resp.read().decode("utf-8", errors="replace"))
        return data
