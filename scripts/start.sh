#!/usr/bin/env bash
# start.sh — Launch watchers and orchestrator.
# Usage: bash scripts/start.sh [--once]
#   --once  Run orchestrator in single-pass mode (default for Bronze demo)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
ONCE_FLAG="${1:-}"

# Activate venv
if [ -f "$PROJECT_ROOT/.venv/Scripts/activate" ]; then
    source "$PROJECT_ROOT/.venv/Scripts/activate"
elif [ -f "$PROJECT_ROOT/.venv/bin/activate" ]; then
    source "$PROJECT_ROOT/.venv/bin/activate"
fi

cd "$PROJECT_ROOT"

echo "=== AI Employee — Starting ==="

# -- Launch clipboard watcher in background ----------------------------------
echo "[*] Starting clipboard watcher (interval=5s)..."
python watchers/clipboard_watcher.py --vault ./vault --interval 5 &
CLIP_PID=$!
echo "    PID: $CLIP_PID"

# -- Launch file watcher in background ---------------------------------------
echo "[*] Starting file watcher (interval=10s)..."
python watchers/file_watcher.py --vault ./vault --interval 10 --watch ./data &
FILE_PID=$!
echo "    PID: $FILE_PID"

# -- Trap to clean up background processes -----------------------------------
cleanup() {
    echo ""
    echo "[*] Shutting down watchers..."
    kill "$CLIP_PID" 2>/dev/null || true
    kill "$FILE_PID" 2>/dev/null || true
    echo "Done."
}
trap cleanup EXIT INT TERM

# -- Launch orchestrator -----------------------------------------------------
echo ""
if [ "$ONCE_FLAG" = "--once" ]; then
    echo "[*] Running orchestrator (single pass)..."
    python orchestrator/main.py --once --vault ./vault --config ./config/settings.yaml
else
    echo "[*] Running orchestrator (loop mode, interval=30s)..."
    echo "    Press Ctrl+C to stop."
    python orchestrator/main.py --vault ./vault --config ./config/settings.yaml --interval 30
fi
