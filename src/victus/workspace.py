"""Workspace-scoped tools for the Victus brain (safe, auditable)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def resolve_workspace_root(root: str | None = None) -> Path:
    base = Path(root or os.getcwd()).resolve()
    return base


def _resolve_path(root: Path, rel: str) -> Path:
    # Treat absolute paths as relative-to-root unless they are inside root.
    p = Path(rel)
    if p.is_absolute():
        candidate = p.resolve()
    else:
        candidate = (root / p).resolve()
    root_resolved = root.resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise ValueError(f"path escapes workspace root: {rel}")
    return candidate


def list_files(root: str, subpath: str = ".", limit: int = 200) -> dict[str, Any]:
    base = resolve_workspace_root(root)
    target = _resolve_path(base, subpath)
    if not target.exists():
        raise FileNotFoundError(str(target))
    if target.is_file():
        return {"path": str(target), "type": "file"}
    items: list[dict[str, Any]] = []
    for p in sorted(target.rglob("*")):
        if len(items) >= limit:
            break
        # skip common junk
        if any(
            part
            in {
                ".git",
                "__pycache__",
                ".pytest_cache",
                ".mypy_cache",
                ".ruff_cache",
                "node_modules",
            }
            for part in p.parts
        ):
            continue
        rel = p.relative_to(base).as_posix()
        items.append({"path": rel, "type": "dir" if p.is_dir() else "file"})
    return {"root": str(base), "count": len(items), "items": items}


def read_file(root: str, path: str, max_bytes: int = 200_000) -> dict[str, Any]:
    base = resolve_workspace_root(root)
    target = _resolve_path(base, path)
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(path)
    data = target.read_bytes()
    truncated = len(data) > max_bytes
    if truncated:
        data = data[:max_bytes]
    text = data.decode("utf-8", errors="replace")
    return {
        "path": target.relative_to(base).as_posix(),
        "content": text,
        "truncated": truncated,
        "bytes": len(data),
    }


def search_text(root: str, query: str, subpath: str = ".", limit: int = 50) -> dict[str, Any]:
    base = resolve_workspace_root(root)
    target = _resolve_path(base, subpath)
    results: list[dict[str, Any]] = []
    if not query:
        return {"query": query, "results": []}
    for p in sorted(target.rglob("*")):
        if len(results) >= limit:
            break
        if not p.is_file():
            continue
        if any(
            part
            in {
                ".git",
                "__pycache__",
                ".pytest_cache",
                ".mypy_cache",
                ".ruff_cache",
                "node_modules",
            }
            for part in p.parts
        ):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if query.lower() in line.lower():
                results.append(
                    {"path": p.relative_to(base).as_posix(), "line": i, "text": line[:400]}
                )
                if len(results) >= limit:
                    break
    return {"query": query, "count": len(results), "results": results}


def write_file(root: str, path: str, content: str, *, overwrite: bool = True) -> dict[str, Any]:
    base = resolve_workspace_root(root)
    target = _resolve_path(base, path)
    if target.exists() and not overwrite:
        raise FileExistsError(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {
        "path": target.relative_to(base).as_posix(),
        "bytes": len(content.encode("utf-8")),
        "written": True,
    }


def apply_patch(root: str, path: str, old: str, new: str) -> dict[str, Any]:
    """Safe exact replacement (coding-agent edit primitive).

    Requires `old` to match exactly once. Returns a small before/after preview.
    """
    base = resolve_workspace_root(root)
    target = _resolve_path(base, path)
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(path)
    original = target.read_text(encoding="utf-8", errors="replace")
    count = original.count(old)
    if count != 1:
        raise ValueError(f"old text must match exactly once; found {count} matches")
    updated = original.replace(old, new, 1)
    target.write_text(updated, encoding="utf-8")
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    return {
        "path": target.relative_to(base).as_posix(),
        "written": True,
        "replacements": 1,
        "old_preview": "\n".join(old_lines[:60]),
        "new_preview": "\n".join(new_lines[:60]),
        "bytes": len(updated.encode("utf-8")),
    }
