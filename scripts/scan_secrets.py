#!/usr/bin/env python3
"""Secret scanner for VICTUS.

Replaces a shell one-liner whose behaviour differed between bash and
PowerShell (`git grep` exits 1 when it finds nothing, which PowerShell 7
treats as a command failure, so the step died on a *clean* repository).

This is intentionally simple and dependency-free: a list of regexes over tracked
text files. It is a seatbelt, not a security product — GitGuardian runs
separately in CI for history scanning.
"""

from __future__ import annotations

import re
import subprocess
import sys

# (name, pattern). Add patterns here, never inline in CI config.
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("groq_key", re.compile(r"gsk_[A-Za-z0-9]{20,}")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
)

# Files that legitimately contain the *literal patterns* above as patterns.
ALLOWLIST_SUFFIXES = (".gitignore",)
ALLOWLIST_PATHS = {
    ".env.example",
    "scripts/scan_secrets.py",
    "docs/threat-model.md",
    ".github/workflows/ci.yml",
}

BINARY_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf",
                   ".zip", ".mp3", ".mp4", ".woff", ".woff2", ".db", ".pyc")


def tracked_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files"], capture_output=True, text=True, check=True
    ).stdout
    return [f for f in out.splitlines() if f]


def main() -> int:
    findings: list[tuple[str, int, str]] = []
    for path in tracked_files():
        if path in ALLOWLIST_PATHS or path.endswith(ALLOWLIST_SUFFIXES):
            continue
        if path.endswith(BINARY_SUFFIXES):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for lineno, line in enumerate(fh, 1):
                    for name, pattern in PATTERNS:
                        if pattern.search(line):
                            findings.append((path, lineno, name))
        except (OSError, UnicodeError):
            continue

    if not findings:
        print(f"no secrets found in {len(tracked_files())} tracked files")
        return 0

    print("POSSIBLE SECRETS FOUND", file=sys.stderr)
    for path, lineno, name in findings:
        print(f"  {path}:{lineno}  {name}", file=sys.stderr)
    print("\nRemove the value and rotate the credential before pushing.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
