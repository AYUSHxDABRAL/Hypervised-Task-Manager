#!/usr/bin/env bash
set -euo pipefail

# Resolve project root
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$ROOT_DIR"

# Create venv if missing
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi

# Activate venv & install deps
source .venv/bin/activate
pip install --upgrade pip
pip install -r backend/requirements.txt

# PORT (optional): default 8000
PORT="${PORT:-8000}"
export PORT

echo "[controller] starting on port $PORT"
python backend/app.py
