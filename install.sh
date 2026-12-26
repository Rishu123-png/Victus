#!/usr/bin/env bash
# Victus one-command install (Linux/macOS): venv + deps + Ollama + model + brain config.
# Usage: ./install.sh   (model badalna hai to: VICTUS_MODEL=qwen2.5:7b ./install.sh)
set -euo pipefail
cd "$(dirname "$0")"
MODEL="${VICTUS_MODEL:-qwen3:8b}"

echo "== Victus install (Linux/macOS) =="

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 nahi mila — pehle Python 3.11+ install karo (Debian/Ubuntu: sudo apt install python3 python3-venv; macOS: brew install python)"
  exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
  || { echo "Python 3.11+ chahiye (mila: $(python3 --version))"; exit 1; }

if [ ! -d .venv ]; then python3 -m venv .venv; fi
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e .

if command -v ollama >/dev/null 2>&1; then
  echo "Ollama pehle se installed hai: $(ollama --version 2>/dev/null || echo ok)"
else
  echo "Ollama install kar raha hoon (official script, ~1-2 GB)..."
  curl -fsSL https://ollama.com/install.sh | sh
fi

# Model pull — server chalta hona chahiye (Linux installer service bana deta hai).
if command -v ollama >/dev/null 2>&1; then
  if ollama list 2>/dev/null | grep -q "${MODEL%%:*}"; then
    echo "Model $MODEL pehle se installed hai."
  else
    echo "Model pull kar raha hoon: $MODEL (pehli baar GBs lagega, time lagega)..."
    ollama pull "$MODEL" || echo "NOTE: pull fail hua — server up karke manual chalao: ollama pull $MODEL"
  fi
fi

mkdir -p data
if [ ! -f data/brain_config.json ]; then
  cat > data/brain_config.json <<EOF
{"enabled": true, "provider": "ollama", "base_url": "http://127.0.0.1:11434/v1", "model": "$MODEL", "timeout_s": 120}
EOF
  echo "Brain config likh diya (model=$MODEL): data/brain_config.json"
else
  echo "Brain config pehle se hai (data/brain_config.json) — skip."
fi

cat <<EOF

== Ho gaya! ==
Victus start karo:
  PYTHONPATH=src .venv/bin/python -m victus.cli serve --host 127.0.0.1 --port 8787
Phir browser kholo: http://127.0.0.1:8787
Dashboard me Brain Test dabao — OK aaya to brain ON hai.
Model/config badalna hai to: victus brain-setup --model <naam>  (ya dashboard Settings)
EOF
