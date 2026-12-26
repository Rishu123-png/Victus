"""Project brain profile (persistent local context for planning/repair)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .executor import now


DEFAULT_PROFILE: dict[str, Any] = {
    "name": "Victus Project",
    "user_name": "Boss",
    "assistant_style": "family",
    "summary": "",
    "stack": [],
    "test_command": "python -m pytest -q",
    "key_paths": [],
    "preferences": [],
    "notes": [],
    "updated_at": None,
}


def profile_path_for_db(db_path: str) -> Path:
    p = Path(db_path)
    return p.with_name("brain_profile.json")


def _detect_workspace(workspace_root: str | None) -> dict[str, Any]:
    root = Path(workspace_root) if workspace_root else Path.cwd()
    stack: list[str] = []
    key_paths: list[str] = []
    test_command = "python -m pytest -q"
    name = root.name
    if (root / "pyproject.toml").exists():
        stack.append("python")
        key_paths.append("pyproject.toml")
    if (root / "package.json").exists():
        stack.append("node")
        key_paths.append("package.json")
        test_command = "npm test"
    if (root / "tests").exists():
        key_paths.append("tests/")
    if (root / "src").exists():
        key_paths.append("src/")
    if (root / "README.md").exists():
        key_paths.append("README.md")
    summary = f"Local workspace project at {root}."
    return {
        "name": name,
        "user_name": "Boss",
        "assistant_style": "family",
        "summary": summary,
        "stack": stack or ["unknown"],
        "test_command": test_command,
        "key_paths": key_paths,
        "preferences": ["local-first", "approval-gated risky actions"],
        "notes": [],
        "updated_at": now(),
    }


def load_profile(db_path: str, workspace_root: str | None = None) -> dict[str, Any]:
    path = profile_path_for_db(db_path)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                merged = dict(DEFAULT_PROFILE)
                merged.update(data)
                return merged
        except Exception:
            pass
    profile = _detect_workspace(workspace_root)
    save_profile(db_path, profile)
    return profile


def save_profile(db_path: str, profile: dict[str, Any]) -> dict[str, Any]:
    path = profile_path_for_db(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    merged = dict(DEFAULT_PROFILE)
    merged.update(profile or {})
    merged["updated_at"] = now()
    path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return merged


def profile_context(profile: dict[str, Any], max_chars: int = 1200) -> str:
    keep = {
        "name": profile.get("name"),
        "user_name": profile.get("user_name"),
        "assistant_style": profile.get("assistant_style"),
        "stack": profile.get("stack", []),
        "test_command": profile.get("test_command"),
        "key_paths": profile.get("key_paths", []),
        "preferences": profile.get("preferences", []),
        "notes": (profile.get("notes") or [])[-5:],
        "summary": profile.get("summary"),
    }
    text = json.dumps(keep, ensure_ascii=False)
    return text[:max_chars]
