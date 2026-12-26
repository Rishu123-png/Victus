"""Load VICTUS runtime config from TOML (models/budgets/limits)."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class VictusConfig:
    models: list[dict[str, Any]] = field(default_factory=list)
    budgets: dict[str, int] = field(default_factory=dict)
    limits: dict[str, Any] = field(default_factory=dict)
    planner: dict[str, Any] = field(default_factory=dict)

    def budget_for(self, department: str) -> int | None:
        if department in self.budgets:
            return int(self.budgets[department])
        if "default" in self.budgets:
            return int(self.budgets["default"])
        return None


def load_config(path: str | Path) -> VictusConfig:
    p = Path(path)
    data = tomllib.loads(p.read_text(encoding="utf-8"))
    budgets = {str(k): int(v) for k, v in (data.get("budgets") or {}).items()}
    limits = dict(data.get("limits") or {})
    models = [dict(m) for m in (data.get("model") or [])]
    planner = dict(data.get("planner") or {})
    return VictusConfig(models=models, budgets=budgets, limits=limits, planner=planner)


def find_config(start: str | Path | None = None) -> Path | None:
    candidates: list[Path] = []
    if start:
        candidates.append(Path(start))
    candidates.append(Path("config/models.toml"))
    # Frozen (.exe) layout: _MEIPASS/config/models.toml via spec datas.
    candidates.append(Path(__file__).resolve().parents[1] / "config" / "models.toml")
    candidates.append(Path(__file__).resolve().parents[2] / "config" / "models.toml")
    for c in candidates:
        if c.is_file():
            return c
    return None
