#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   CONTROLLER=http://127.0.0.1:8000 NAME=HOST-1 ./scripts/start_agent_host.sh
#
# Defaults:
#   CONTROLLER=http://127.0.0.1:8000
#   NAME=HOST-<hostname>

CONTROLLER="${CONTROLLER:-http://127.0.0.1:8000}"
DEFAULT_NAME="HOST-$(hostname)"
NAME="${NAME:-$DEFAULT_NAME}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT_DIR"

# Agent deps
if [ ! -d ".venv-agent" ]; then
  python3 -m venv .venv-agent
fi

source .venv-agent/bin/activate
pip install --upgrade pip
pip install -r agents/requirements.txt

echo "[agent-host] controller=${CONTROLLER} name=${NAME}"
exec python agents/agent_host.py --controller "${CONTROLLER}" --name "${NAME}"
