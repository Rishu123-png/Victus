from __future__ import annotations

import pytest

from victus.commands import parse_command, run_command, validate_command


def test_parse_and_validate_git_status() -> None:
    argv = parse_command("git status")
    validate_command(argv)
    assert argv == ["git", "status"]


def test_blocks_python_c() -> None:
    with pytest.raises(ValueError):
        validate_command(["python", "-c", "print(1)"])


def test_blocks_unknown_program() -> None:
    with pytest.raises(ValueError):
        validate_command(["bash", "-lc", "echo hi"])


def test_blocks_shell_operators() -> None:
    with pytest.raises(ValueError):
        validate_command(["echo", "hi; rm -rf /"])


def test_run_command_captures_output(tmp_path) -> None:
    out = run_command(str(tmp_path), "echo hello")
    assert out["ok"] is True
    assert "hello" in out["stdout"]
