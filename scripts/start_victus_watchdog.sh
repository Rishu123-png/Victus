#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${1:-8787}"
URL="http://127.0.0.1:${PORT}/health"
if curl -fsS "$URL" >/dev/null 2>&1; then
  exit 0
fi
cd "$ROOT"
export PYTHONPATH=src
export VICTUS_DB_PATH="${VICTUS_DB_PATH:-./data/victus.db}"
export VICTUS_WORKSPACE_ROOT="${VICTUS_WORKSPACE_ROOT:-$ROOT}"
nohup python -m victus.cli serve --host 127.0.0.1 --port "$PORT" >/tmp/victus.log 2>&1 &
echo "Victus started"
