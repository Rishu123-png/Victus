"""Controlled command execution (no raw shell)."""

from __future__ import annotations

import os
import shlex
import subprocess
from typing import Any

from .workspace import resolve_workspace_root

ALLOWED_PROGRAMS = {
    "python",
    "python3",
    "pytest",
    "ruff",
    "mypy",
    "git",
    "ls",
    "pwd",
    "echo",
    "cat",
}

ALLOWED_GIT_SUBCOMMANDS = {"status", "diff", "log", "show", "branch", "rev-parse", "ls-files"}
ALLOWED_PYTHON_MODULES = {"pytest", "ruff", "mypy", "victus", "pip"}


def parse_command(command: str) -> list[str]:
    argv = shlex.split(command)
    if not argv:
        raise ValueError("empty command")
    return argv


def validate_command(argv: list[str]) -> None:
    prog = os.path.basename(argv[0])
    if prog not in ALLOWED_PROGRAMS:
        raise ValueError(f"program not allowed: {prog}")
    if prog == "git" and (len(argv) < 2 or argv[1] not in ALLOWED_GIT_SUBCOMMANDS):
        raise ValueError(f"git subcommand not allowed: {argv[1] if len(argv) > 1 else ''}")
    # only allow `python -m <allowed module> ...`
    if prog in {"python", "python3"} and (
        len(argv) < 3 or argv[1] != "-m" or argv[2] not in ALLOWED_PYTHON_MODULES
    ):
        raise ValueError("python is only allowed as: python -m <pytest|ruff|mypy|victus|pip> ...")
    # block obvious shell metacharacter payloads in args (defense in depth)
    forbidden = {"&&", "||", ";", "|", ">", "<", "$(", "`"}
    for a in argv:
        if any(tok in a for tok in forbidden):
            raise ValueError("shell operators are not allowed")


def run_command(
    root: str, command: str, *, timeout_s: int = 30, max_output: int = 20000
) -> dict[str, Any]:
    base = resolve_workspace_root(root)
    argv = parse_command(command)
    validate_command(argv)
    proc = subprocess.run(
        argv,
        cwd=str(base),
        capture_output=True,
        text=True,
        timeout=timeout_s,
        shell=False,
        env={**os.environ, "PYTHONPATH": str(base / "src")},
        check=False,
    )
    stdout = (proc.stdout or "")[:max_output]
    stderr = (proc.stderr or "")[:max_output]
    return {
        "ok": proc.returncode == 0,
        "command": command,
        "argv": argv,
        "cwd": str(base),
        "exit_code": proc.returncode,
        "stdout": stdout,
        "stderr": stderr,
    }
