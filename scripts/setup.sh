#!/usr/bin/env bash
# setup.sh — One-command project bootstrap for the AI Employee system.
# Usage: bash scripts/setup.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

echo "=== AI Employee — Bronze Setup ==="
echo "Project root: $PROJECT_ROOT"

# -- 1. Create vault directories --------------------------------------------
echo ""
echo "[1/4] Creating vault directories..."
VAULT_DIRS=(
    "vault/inbox"
    "vault/tasks"
    "vault/decisions"
    "vault/approved"
    "vault/logs"
    "vault/memory"
)
for dir in "${VAULT_DIRS[@]}"; do
    mkdir -p "$PROJECT_ROOT/$dir"
    echo "  + $dir/"
done

# -- 2. Create data directory for file watcher --------------------------------
echo ""
echo "[2/4] Creating data directory..."
mkdir -p "$PROJECT_ROOT/data"
echo "  + data/"

# -- 3. Python virtual environment -------------------------------------------
echo ""
echo "[3/4] Setting up Python environment..."
if [ ! -d "$PROJECT_ROOT/.venv" ]; then
    python -m venv "$PROJECT_ROOT/.venv"
    echo "  Created .venv"
else
    echo "  .venv already exists"
fi

# Activate and install deps
if [ -f "$PROJECT_ROOT/.venv/Scripts/activate" ]; then
    # Windows / MSYS
    source "$PROJECT_ROOT/.venv/Scripts/activate"
else
    source "$PROJECT_ROOT/.venv/bin/activate"
fi

pip install --quiet --upgrade pip
pip install --quiet -r "$PROJECT_ROOT/requirements.txt"
echo "  Installed Python dependencies"

# -- 4. Verify API key -------------------------------------------------------
echo ""
echo "[4/4] Checking environment..."
if [ -z "${ANTHROPIC_API_KEY:-}" ]; then
    echo "  WARNING: ANTHROPIC_API_KEY not set."
    echo "  Export it before running the orchestrator:"
    echo "    export ANTHROPIC_API_KEY='sk-ant-...'"
else
    echo "  ANTHROPIC_API_KEY is set"
fi

echo ""
echo "=== Setup complete ==="
echo ""
echo "Quick start:"
echo "  1. export ANTHROPIC_API_KEY='your-key'"
echo "  2. bash scripts/start.sh          # launch watchers + orchestrator"
echo "  3. bash scripts/demo.sh           # run the demo scenario"
