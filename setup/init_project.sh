#!/usr/bin/env bash
# init_project.sh — Creates the full AI Employee project scaffold from scratch.
#
# Usage:
#   bash setup/init_project.sh [TARGET_DIR]
#
# If TARGET_DIR is omitted, creates the scaffold in the current directory.
# This script is idempotent — safe to run multiple times.

set -euo pipefail

TARGET="${1:-.}"

echo "╔══════════════════════════════════════════════════════════╗"
echo "║  Personal AI Employee — Project Scaffold Generator      ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""
echo "Target directory: $(cd "$TARGET" 2>/dev/null && pwd || echo "$TARGET")"
echo ""

# -- Create root directories ------------------------------------------------
echo "[1/5] Creating directory structure..."

DIRS=(
    # Config
    "config"

    # Watchers (perception)
    "watchers"

    # Orchestrator (reasoning)
    "orchestrator"
    "orchestrator/prompts"
    "orchestrator/tools"

    # Vault (memory / Obsidian)
    "vault"
    "vault/inbox"
    "vault/tasks"
    "vault/decisions"
    "vault/approved"
    "vault/logs"
    "vault/memory"

    # Actions (MCP servers)
    "actions"
    "actions/mcp_file_ops"
    "actions/mcp_web"
    "actions/mcp_email"
    "actions/mcp_calendar"

    # Supporting
    "scripts"
    "setup"
    "tests"
    "docs"
    "data"
)

for dir in "${DIRS[@]}"; do
    mkdir -p "$TARGET/$dir"
    echo "  + $dir/"
done

# -- Create placeholder __init__.py files -----------------------------------
echo ""
echo "[2/5] Creating Python package files..."

INIT_FILES=(
    "orchestrator/__init__.py"
    "orchestrator/tools/__init__.py"
    "actions/mcp_file_ops/__init__.py"
    "actions/mcp_web/__init__.py"
    "actions/mcp_email/__init__.py"
    "actions/mcp_calendar/__init__.py"
    "tests/__init__.py"
)

for f in "${INIT_FILES[@]}"; do
    if [ ! -f "$TARGET/$f" ]; then
        touch "$TARGET/$f"
        echo "  + $f"
    else
        echo "  ~ $f (exists)"
    fi
done

# -- Create stub vault memory files -----------------------------------------
echo ""
echo "[3/5] Creating vault memory stubs..."

create_memory_file() {
    local filepath="$1"
    local id="$2"
    local title="$3"

    if [ ! -f "$filepath" ]; then
        cat > "$filepath" << MEMEOF
---
id: "$id"
type: memory
status: in_progress
created: $(date -u +"%Y-%m-%dT%H:%M:%S")
source: human
safety_level: auto
tags: [memory, ${id#memory-}]
---

# $title

<!-- Append new entries with timestamps. Do not delete entries. -->
MEMEOF
        echo "  + $(basename "$filepath")"
    else
        echo "  ~ $(basename "$filepath") (exists)"
    fi
}

create_memory_file "$TARGET/vault/memory/facts.md" "memory-facts" "Known Facts"
create_memory_file "$TARGET/vault/memory/preferences.md" "memory-preferences" "Operator Preferences"
create_memory_file "$TARGET/vault/memory/contacts.md" "memory-contacts" "Contacts"

# -- Create dashboard if missing --------------------------------------------
echo ""
echo "[4/5] Creating vault dashboard..."

if [ ! -f "$TARGET/vault/dashboard.md" ]; then
    cat > "$TARGET/vault/dashboard.md" << 'DASHEOF'
---
id: "dashboard"
type: memory
status: completed
created: 2026-02-12T00:00:00
source: human
safety_level: auto
tags: [dashboard, home]
---

# AI Employee Dashboard

## Pending Decisions
```dataview
TABLE status, action_type, created
FROM "decisions"
WHERE status = "pending"
SORT created DESC
```

## Active Tasks
```dataview
TABLE status, source, tags
FROM "tasks"
WHERE status != "completed" AND status != "rejected"
SORT created DESC
```

## Recent Inbox Events
```dataview
TABLE source, status, created
FROM "inbox"
SORT created DESC
LIMIT 10
```

## Today's Log
![[{{date:YYYY-MM-DD}}_log]]

---
*System: Jarvis v1.0.0-bronze | Tier: Bronze*
DASHEOF
    echo "  + dashboard.md"
else
    echo "  ~ dashboard.md (exists)"
fi

# -- Create .gitignore -------------------------------------------------------
echo ""
echo "[5/5] Creating .gitignore..."

if [ ! -f "$TARGET/.gitignore" ]; then
    cat > "$TARGET/.gitignore" << 'GITEOF'
# Python
__pycache__/
*.py[cod]
*.egg-info/
.venv/
venv/
dist/
build/

# Environment
.env
.env.local
*.secret

# OS
.DS_Store
Thumbs.db

# IDE
.vscode/
.idea/
*.swp
*.swo

# Obsidian (optional — keep if you want vault in git)
# .obsidian/

# Data directory (may contain large files)
data/*
!data/.gitkeep
GITEOF
    echo "  + .gitignore"
else
    echo "  ~ .gitignore (exists)"
fi

# Keep data dir in git with .gitkeep
touch "$TARGET/data/.gitkeep"

# -- Summary -----------------------------------------------------------------
echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║  Scaffold complete!                                     ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo ""
echo "Directory structure:"
echo ""

# Print tree if available, otherwise use find
if command -v tree &>/dev/null; then
    tree "$TARGET" -L 3 --dirsfirst -I "__pycache__|.venv|.git|node_modules"
else
    find "$TARGET" -maxdepth 3 -type d | sort | sed "s|$TARGET|.|" | while read -r dir; do
        depth=$(echo "$dir" | tr -cd '/' | wc -c)
        indent=$(printf '%*s' $((depth * 2)) '')
        echo "${indent}$(basename "$dir")/"
    done
fi

echo ""
echo "Next steps:"
echo "  1. Copy your source files into the scaffold"
echo "  2. Run: bash scripts/setup.sh"
echo "  3. Export ANTHROPIC_API_KEY"
echo "  4. Run: bash scripts/demo.sh"
