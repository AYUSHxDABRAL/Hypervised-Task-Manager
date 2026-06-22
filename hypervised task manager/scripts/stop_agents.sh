#!/usr/bin/env bash
set -euo pipefail

# Tries to stop agent_vm.py and agent_host.py processes gracefully.
# Works on Linux/macOS. For Windows, use the PowerShell scripts below.

PIDS=$(ps aux | grep -E "python .*agents/(agent_vm|agent_host)\.py" | grep -v grep | awk '{print $2}') || true
if [ -z "${PIDS:-}" ]; then
  echo "No agent processes found."
  exit 0
fi

echo "Stopping agent PIDs: $PIDS"
kill $PIDS || true
sleep 1

# Force kill leftovers
PIDS=$(ps aux | grep -E "python .*agents/(agent_vm|agent_host)\.py" | grep -v grep | awk '{print $2}') || true
if [ -n "${PIDS:-}" ]; then
  echo "Force killing: $PIDS"
  kill -9 $PIDS || true
fi

echo "Done."
