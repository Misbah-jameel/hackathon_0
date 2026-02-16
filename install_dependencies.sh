#!/usr/bin/env bash
# install_dependencies.sh — One-command setup for the AI Employee system.
# Usage: bash install_dependencies.sh

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "=== AI Employee — Installing Dependencies ==="

# Create vault directories
for dir in vault/inbox vault/tasks vault/decisions vault/approved vault/logs vault/memory data; do
    mkdir -p "$PROJECT_ROOT/$dir"
done

# Create venv if needed
if [ ! -d "$PROJECT_ROOT/.venv" ]; then
    echo "[*] Creating Python virtual environment..."
    python -m venv "$PROJECT_ROOT/.venv"
fi

# Activate
if [ -f "$PROJECT_ROOT/.venv/Scripts/activate" ]; then
    source "$PROJECT_ROOT/.venv/Scripts/activate"
else
    source "$PROJECT_ROOT/.venv/bin/activate"
fi

# Install
echo "[*] Installing Python packages..."
python -m pip install --quiet --upgrade pip
pip install --quiet -r "$PROJECT_ROOT/requirements.txt"

echo ""
echo "=== Done ==="
echo "Next: export ANTHROPIC_API_KEY='sk-ant-...' && bash run_system.sh"
