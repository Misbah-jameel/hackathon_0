#!/usr/bin/env bash
# run_system.sh — Launch the AI Employee system.
# Usage: bash run_system.sh [OPTIONS]
#
#   --once              Run orchestrator single pass (default)
#   --demo              Run full demo with API
#   --demo-offline      Run offline demo (no API key needed)
#   --loop              Run in continuous loop mode
#   --provider NAME     LLM provider: gemini (default/free), ollama (free/local), anthropic (paid)

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Parse arguments
MODE="--once"
PROVIDER="gemini"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --provider)
            PROVIDER="$2"
            shift 2
            ;;
        --demo|--demo-offline|--loop|--once)
            MODE="$1"
            shift
            ;;
        *)
            MODE="$1"
            shift
            ;;
    esac
done

# Activate venv
if [ -f "$PROJECT_ROOT/.venv/Scripts/activate" ]; then
    source "$PROJECT_ROOT/.venv/Scripts/activate"
elif [ -f "$PROJECT_ROOT/.venv/bin/activate" ]; then
    source "$PROJECT_ROOT/.venv/bin/activate"
fi

cd "$PROJECT_ROOT"

case "$MODE" in
    --demo)
        echo "=== Running full demo (provider=$PROVIDER) ==="
        bash scripts/demo.sh
        ;;
    --demo-offline)
        echo "=== Running offline demo ==="
        python scripts/demo_offline.py
        ;;
    --loop)
        echo "=== Starting system in loop mode (provider=$PROVIDER) ==="
        python -m orchestrator.main --provider "$PROVIDER" --vault ./vault --config ./config/settings.yaml
        ;;
    --once|*)
        echo "=== Running orchestrator (single pass, provider=$PROVIDER) ==="
        python -m orchestrator.main --provider "$PROVIDER" --once --vault ./vault --config ./config/settings.yaml
        ;;
esac
