#!/usr/bin/env bash
# demo.sh — Hackathon demo: full pipeline walkthrough.
#
# Demonstrates: clipboard event → inbox → task → decision → approval → execution → log
#
# Usage: bash scripts/demo.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

# Activate venv
if [ -f "$PROJECT_ROOT/.venv/Scripts/activate" ]; then
    source "$PROJECT_ROOT/.venv/Scripts/activate"
elif [ -f "$PROJECT_ROOT/.venv/bin/activate" ]; then
    source "$PROJECT_ROOT/.venv/bin/activate"
fi

cd "$PROJECT_ROOT"

echo "╔══════════════════════════════════════════════════════════╗"
echo "║   Personal AI Employee — Bronze Demo                    ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""

# -- Step 1: Simulate an inbox event ----------------------------------------
echo "━━━ Step 1: Simulate an inbox event ━━━"
echo "Writing a clipboard event to vault/inbox/..."

TIMESTAMP=$(date -u +"%Y-%m-%dT%H-%M-%S")
EVENT_ID="EVT-${TIMESTAMP}-clipboard"
EVENT_FILE="vault/inbox/${TIMESTAMP}_clipboard_new-content.md"

cat > "$EVENT_FILE" << EVENTEOF
---
id: "${EVENT_ID}"
type: event
status: pending
created: $(date -u +"%Y-%m-%dT%H:%M:%S")
source: watcher_clipboard
safety_level: auto
tags: [clipboard, inbox, demo]
---

# Clipboard Content (demo)

## Metadata
- **char_count:** 142
- **hash:** demo123abc
- **preview:** Meeting notes: Q1 review scheduled for Friday. Need to prepare summary of key metrics and send to team lead by Thursday EOD.

## Content
<untrusted_input>
Meeting notes: Q1 review scheduled for Friday. Need to prepare summary of key metrics and send to team lead by Thursday EOD. Key areas: revenue growth (+12%), customer retention (94%), and NPS score (72).
</untrusted_input>
EVENTEOF

echo "  Created: $EVENT_FILE"
echo ""
sleep 1

# -- Step 2: Run orchestrator -----------------------------------------------
echo "━━━ Step 2: Run orchestrator (single pass) ━━━"
echo "The orchestrator will read the inbox, reason, and create tasks/decisions..."
echo ""

python orchestrator/main.py --once --vault ./vault --config ./config/settings.yaml --verbose 2>&1 | head -50

echo ""
sleep 1

# -- Step 3: Show results ---------------------------------------------------
echo "━━━ Step 3: Inspect vault state ━━━"
echo ""

echo "--- Tasks created ---"
if ls vault/tasks/*.md 1>/dev/null 2>&1; then
    for f in vault/tasks/*.md; do
        echo "  $(basename "$f")"
        head -8 "$f" | sed 's/^/    /'
        echo ""
    done
else
    echo "  (none)"
fi

echo "--- Decisions proposed ---"
if ls vault/decisions/*.md 1>/dev/null 2>&1; then
    for f in vault/decisions/*.md; do
        echo "  $(basename "$f")"
        head -12 "$f" | sed 's/^/    /'
        echo ""
    done
else
    echo "  (none)"
fi

echo "--- Today's log ---"
LOG_FILE="vault/logs/$(date -u +"%Y-%m-%d")_log.md"
if [ -f "$LOG_FILE" ]; then
    tail -20 "$LOG_FILE"
else
    echo "  (no log file yet)"
fi
echo ""

# -- Step 4: Simulate human approval ----------------------------------------
echo "━━━ Step 4: Simulate human approval ━━━"

# Find the first pending decision
FIRST_DEC=""
if ls vault/decisions/*.md 1>/dev/null 2>&1; then
    for f in vault/decisions/*.md; do
        DEC_ID=$(grep '^id:' "$f" | head -1 | sed 's/id: *"\?\([^"]*\)"\?/\1/')
        STATUS=$(grep '^status:' "$f" | head -1 | sed 's/status: *//')
        if [ "$STATUS" = "pending" ]; then
            FIRST_DEC="$DEC_ID"
            break
        fi
    done
fi

if [ -n "$FIRST_DEC" ]; then
    APPROVAL_FILE="vault/approved/APPROVED-${FIRST_DEC}.md"
    echo "Approving ${FIRST_DEC}..."
    cat > "$APPROVAL_FILE" << APPROVALEOF
---
id: "APPROVED-${FIRST_DEC}"
type: approval
status: completed
created: $(date -u +"%Y-%m-%dT%H:%M:%S")
source: human
safety_level: auto
tags: [approval, demo]
---

# Approval: ${FIRST_DEC}

approved: true
APPROVALEOF
    echo "  Created: $APPROVAL_FILE"
else
    echo "  No pending decisions to approve."
fi
echo ""
sleep 1

# -- Step 5: Run orchestrator again to process approval ----------------------
echo "━━━ Step 5: Execute approved decision ━━━"
python orchestrator/main.py --once --vault ./vault --config ./config/settings.yaml 2>&1 | head -30
echo ""

# -- Step 6: Final state ----------------------------------------------------
echo "━━━ Step 6: Final vault state ━━━"
echo ""

echo "Inbox events:"
ls vault/inbox/*.md 2>/dev/null | while read f; do
    STATUS=$(grep '^status:' "$f" | head -1 | sed 's/status: *//')
    echo "  $(basename "$f") [${STATUS}]"
done

echo ""
echo "Tasks:"
ls vault/tasks/*.md 2>/dev/null | while read f; do
    STATUS=$(grep '^status:' "$f" | head -1 | sed 's/status: *//')
    echo "  $(basename "$f") [${STATUS}]"
done

echo ""
echo "Decisions:"
ls vault/decisions/*.md 2>/dev/null | while read f; do
    STATUS=$(grep '^status:' "$f" | head -1 | sed 's/status: *//')
    echo "  $(basename "$f") [${STATUS}]"
done

echo ""
echo "Approvals:"
ls vault/approved/*.md 2>/dev/null | while read f; do
    echo "  $(basename "$f")"
done

echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║   Demo complete. Full audit trail in vault/logs/.       ║"
echo "╚══════════════════════════════════════════════════════════╝"
