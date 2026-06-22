#!/usr/bin/env bash
set -euo pipefail

# Usage:
#   CONTROLLER=http://<HOST-IP>:8000 NAME=VM1 ./scripts/start_agent_vm.sh
#
# Defaults:
#   CONTROLLER=http://127.0.0.1:8000
#   NAME=$(hostname)

CONTROLLER="${CONTROLLER:-http://127.0.0.1:8000}"
NAME="${NAME:-$(hostname)}"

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

echo "[agent-vm] controller=${CONTROLLER} name=${NAME}"
exec python agents/agent_vm.py --controller "${CONTROLLER}" --name "${NAME}"
