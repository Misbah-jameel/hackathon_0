#!/usr/bin/env bash
# start.sh — Launch watchers and orchestrator.
# Usage: bash scripts/start.sh [--once] [--bronze]
#   --once    Run orchestrator in single-pass mode
#   --bronze  Only launch Bronze-tier watchers (skip email/calendar)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
ONCE_FLAG=""
TIER="silver"
PIDS=()

for arg in "$@"; do
    case "$arg" in
        --once) ONCE_FLAG="--once" ;;
        --bronze) TIER="bronze" ;;
    esac
done

# Activate venv
if [ -f "$PROJECT_ROOT/.venv/Scripts/activate" ]; then
    source "$PROJECT_ROOT/.venv/Scripts/activate"
elif [ -f "$PROJECT_ROOT/.venv/bin/activate" ]; then
    source "$PROJECT_ROOT/.venv/bin/activate"
fi

cd "$PROJECT_ROOT"

echo "=== AI Employee — Starting (tier=$TIER) ==="

# -- Trap to clean up background processes -----------------------------------
cleanup() {
    echo ""
    echo "[*] Shutting down watchers..."
    for pid in "${PIDS[@]}"; do
        kill "$pid" 2>/dev/null || true
    done
    echo "Done."
}
trap cleanup EXIT INT TERM

# -- Launch Bronze watchers --------------------------------------------------
echo "[*] Starting clipboard watcher (interval=5s)..."
python watchers/clipboard_watcher.py --vault ./vault --interval 5 &
PIDS+=($!)
echo "    PID: ${PIDS[-1]}"

echo "[*] Starting file watcher (interval=10s)..."
python watchers/file_watcher.py --vault ./vault --interval 10 --watch ./data &
PIDS+=($!)
echo "    PID: ${PIDS[-1]}"

# -- Launch Silver watchers (if tier=silver) ---------------------------------
if [ "$TIER" = "silver" ]; then
    echo "[*] Starting email watcher (interval=60s)..."
    python watchers/email_watcher.py --vault ./vault --interval 60 &
    PIDS+=($!)
    echo "    PID: ${PIDS[-1]}"

    echo "[*] Starting calendar watcher (interval=300s)..."
    python watchers/calendar_watcher.py --vault ./vault --interval 300 &
    PIDS+=($!)
    echo "    PID: ${PIDS[-1]}"
fi

# -- Launch orchestrator -----------------------------------------------------
echo ""
if [ -n "$ONCE_FLAG" ]; then
    echo "[*] Running orchestrator (single pass)..."
    python orchestrator/main.py --once --vault ./vault --config ./config/settings.yaml
else
    echo "[*] Running orchestrator (loop mode, interval=30s)..."
    echo "    Press Ctrl+C to stop."
    python orchestrator/main.py --vault ./vault --config ./config/settings.yaml --interval 30
fi
