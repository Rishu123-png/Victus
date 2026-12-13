#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH=src
export VICTUS_DB_PATH="${VICTUS_DB_PATH:-./data/victus.db}"
export VICTUS_WORKSPACE_ROOT="${VICTUS_WORKSPACE_ROOT:-$ROOT}"
echo "Starting Victus on http://127.0.0.1:8787 ..."
exec python -m victus.cli serve --host 127.0.0.1 --port 8787
