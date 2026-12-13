"""Small runtime controls shared by CLI, doctor and executor."""

from __future__ import annotations

import os

from .executor import now


def kill_flag_path(db_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), "KILL")


def is_killed(db_path: str) -> bool:
    return os.path.exists(kill_flag_path(db_path))


def engage_kill(db_path: str) -> str:
    path = kill_flag_path(db_path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"engaged at {now()}\n")
    return path


def release_kill(db_path: str) -> bool:
    path = kill_flag_path(db_path)
    if os.path.exists(path):
        os.remove(path)
        return True
    return False
