# TASKS.md — Implementation Task Breakdown

**Project:** Personal AI Employee (Bronze Tier)

---

## Phase 1: Setup

### Task 1.1: Initialize Project Scaffold
- **Description:** Create the full directory tree, Python venv, and config files.
- **Files to create:**
  - `config/settings.yaml`
  - `config/safety_rules.yaml`
  - `config/mcp_servers.json`
  - `CONSTITUTION.md`
  - `CLAUDE.md`
  - `requirements.txt`
  - `.gitignore`
- **Commands:**
  ```bash
  bash setup/init_project.sh
  python -m venv .venv
  source .venv/Scripts/activate   # Windows/MSYS
  pip install -r requirements.txt
  ```
- **Expected output:** All directories exist, venv created, deps installed.
- **Verification:**
  ```bash
  ls vault/inbox vault/tasks vault/decisions vault/approved vault/logs vault/memory
  python -c "import anthropic, yaml, pyperclip; print('OK')"
  ```

### Task 1.2: Initialize Obsidian Vault
- **Description:** Create vault structure with dashboard, memory stubs, and sample files.
- **Files to create:**
  - `vault/dashboard.md`
  - `vault/memory/facts.md`
  - `vault/memory/preferences.md`
  - `vault/memory/contacts.md`
  - `vault/memory/company_handbook.md`
- **Commands:** Created by `init_project.sh`
- **Expected output:** Obsidian can open `vault/` as a vault and render the dashboard.
- **Verification:** Open Obsidian → Open folder as vault → `vault/` → dashboard loads.

### Task 1.3: Configure Safety Rules
- **Description:** Define auto/gated/blocked action classifications.
- **Files to create:**
  - `config/safety_rules.yaml`
- **Expected output:** Three tiers clearly defined with action lists.
- **Verification:**
  ```python
  import yaml
  rules = yaml.safe_load(open("config/safety_rules.yaml"))
  assert "auto_approved_actions" in rules
  assert "send_email" in rules["gated_actions"]
  assert "modify_constitution" in rules["blocked_actions"]
  ```

---

## Phase 2: Core System

### Task 2.1: Build Base Watcher Framework
- **Description:** Create abstract base class for all watchers with Event dataclass.
- **Files to create:**
  - `watchers/base_watcher.py`
- **Expected output:** `BaseWatcher` ABC with `poll()`, `write_event()`, `run()` methods. `Event` dataclass with markdown serialization and `<untrusted_input>` wrapping.
- **Verification:**
  ```bash
  python -m pytest tests/test_watchers.py -v
  ```

### Task 2.2: Build Clipboard Watcher
- **Description:** Monitor system clipboard for new text via hash dedup.
- **Files to create:**
  - `watchers/clipboard_watcher.py`
- **Commands:**
  ```bash
  python watchers/clipboard_watcher.py --dry-run --interval 3
  ```
- **Expected output:** Detects clipboard changes, writes events to `vault/inbox/`.
- **Verification:** Copy text → check `vault/inbox/` for new `.md` file with correct frontmatter.

### Task 2.3: Build File Watcher
- **Description:** Monitor local directories for new/modified files via mtime tracking.
- **Files to create:**
  - `watchers/file_watcher.py`
- **Commands:**
  ```bash
  python watchers/file_watcher.py --dry-run --watch ./data --interval 5
  ```
- **Expected output:** Detects file changes in `./data`, writes events to `vault/inbox/`.
- **Verification:** Drop a file in `data/` → check `vault/inbox/` for event.

### Task 2.4: Build Vault Tools Library
- **Description:** Core vault I/O: parse frontmatter, read state, write tasks/decisions/logs.
- **Files to create:**
  - `orchestrator/tools/vault_tools.py`
  - `orchestrator/tools/__init__.py`
- **Expected output:** Functions: `read_vault_state()`, `write_task()`, `write_decision()`, `write_log_entry()`, `update_frontmatter_status()`, `next_task_id()`, `next_decision_id()`, `slugify()`.
- **Verification:**
  ```bash
  python -m pytest tests/test_vault_tools.py -v
  # 17 tests should pass
  ```

### Task 2.5: Build Orchestrator
- **Description:** Main entry point implementing SCAN→THINK→PLAN→WRITE→ACT loop with Claude API tool-use integration.
- **Files to create:**
  - `orchestrator/main.py`
  - `orchestrator/__init__.py`
- **Commands:**
  ```bash
  python orchestrator/main.py --once --vault ./vault --config ./config/settings.yaml
  ```
- **Expected output:** Reads vault state, calls Claude API with tools, creates tasks/decisions, processes approvals.
- **Verification:**
  1. Place an event in `vault/inbox/`
  2. Run orchestrator with `--once`
  3. Check `vault/tasks/` and `vault/decisions/` for new files
  4. Check `vault/logs/` for audit trail

### Task 2.6: Create Orchestrator Prompts
- **Description:** System prompt and routing/decision templates.
- **Files to create:**
  - `orchestrator/prompts/system.md`
  - `orchestrator/prompts/task_router.md`
  - `orchestrator/prompts/decision.md`
- **Expected output:** Prompts define Jarvis identity, safety rules, workflow, and tool usage.
- **Verification:** Review prompt content aligns with CONSTITUTION.md.

---

## Phase 3: Automation

### Task 3.1: Build Approval Gate System
- **Description:** Human creates `vault/approved/APPROVED-DEC-NNN.md` → orchestrator detects and executes.
- **Files involved:**
  - `orchestrator/main.py` (`_execute_approved_decisions` method)
  - `orchestrator/tools/vault_tools.py` (`approved_decision_ids` property)
- **Expected output:** Orchestrator detects approval files, matches to pending decisions, executes and logs.
- **Verification:**
  1. Create a decision file manually
  2. Create matching approval file
  3. Run orchestrator `--once`
  4. Decision status should change to `completed`

### Task 3.2: Build MCP File Operations Server
- **Description:** Stdio JSON-RPC server for sandboxed file read/write/list.
- **Files to create:**
  - `actions/mcp_file_ops/server.py`
  - `actions/mcp_file_ops/__init__.py`
- **Expected output:** MCP server responding to `initialize`, `tools/list`, `tools/call`.
- **Verification:**
  ```bash
  echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python actions/mcp_file_ops/server.py
  ```

### Task 3.3: Build MCP Web Search Server
- **Description:** Stdio JSON-RPC server for web search and URL fetching.
- **Files to create:**
  - `actions/mcp_web/server.py`
  - `actions/mcp_web/__init__.py`
- **Expected output:** DuckDuckGo instant answer queries and domain-restricted URL fetching.
- **Verification:**
  ```bash
  echo '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"web_search","arguments":{"query":"python"}}}' | python actions/mcp_web/server.py
  ```

### Task 3.4: Build Launch Scripts
- **Description:** Shell scripts for setup, starting the system, and running demos.
- **Files to create:**
  - `scripts/setup.sh`
  - `scripts/start.sh`
  - `scripts/demo.sh`
  - `scripts/demo_offline.py`
  - `install_dependencies.sh`
  - `run_system.sh`
- **Expected output:** `bash install_dependencies.sh && bash run_system.sh` launches the system.
- **Verification:** Run each script and confirm no errors.

---

## Phase 4: Demo & Docs

### Task 4.1: Build Offline Demo Script
- **Description:** Python script that simulates the full pipeline without API key.
- **Files to create:**
  - `scripts/demo_offline.py`
- **Commands:**
  ```bash
  python scripts/demo_offline.py
  ```
- **Expected output:** 8-step demo showing event→task→decision→approval→execution→log.
- **Verification:** All vault files created with correct frontmatter and status transitions.

### Task 4.2: Write README
- **Description:** Project README with setup instructions, architecture overview, and demo walkthrough.
- **Files to create:**
  - `README.md`
- **Verification:** Follow README instructions on a clean machine — system should work.

### Task 4.3: Write Specification & Architecture Docs
- **Description:** Detailed system specification and architecture deep-dive.
- **Files to create:**
  - `docs/SPECIFICATION.md`
  - `docs/ARCHITECTURE.md`
- **Verification:** Docs match actual implementation.

### Task 4.4: Write Tests
- **Description:** Unit tests for vault tools, watchers, and orchestrator flow.
- **Files to create:**
  - `tests/test_vault_tools.py`
  - `tests/test_watchers.py`
  - `tests/test_orchestrator.py`
  - `tests/__init__.py`
- **Commands:**
  ```bash
  python -m pytest tests/ -v
  ```
- **Expected output:** 29/29 tests passing.
- **Verification:** `pytest` exit code 0.

### Task 4.5: Create Sample Vault Content
- **Description:** Sample files for demo: company handbook, needs-action event.
- **Files to create:**
  - `vault/memory/company_handbook.md`
  - `vault/inbox/` (sample event via demo script)
- **Verification:** Files render correctly in Obsidian.

### Task 4.6: Hackathon Packaging
- **Description:** Ensure project can be cloned and run with two commands.
- **Verification:**
  ```bash
  git clone <repo>
  cd hackathon_0
  bash install_dependencies.sh
  bash run_system.sh
  ```

---

## Task Dependency Graph

```
Phase 1: Setup
  1.1 ──► 1.2 ──► 1.3

Phase 2: Core System
  1.3 ──► 2.1 ──► 2.2
               ──► 2.3
          2.1 ──► 2.4 ──► 2.5 ──► 2.6

Phase 3: Automation
  2.5 ──► 3.1
  2.4 ──► 3.2
       ──► 3.3
  2.5 ──► 3.4

Phase 4: Demo & Docs
  3.1 ──► 4.1
  ALL ──► 4.2
       ──► 4.3
  2.4 ──► 4.4
       ──► 4.5
  ALL ──► 4.6
```

---

## Completion Tracker

| Phase | Tasks | Status |
|-------|-------|--------|
| Phase 1: Setup | 1.1, 1.2, 1.3 | COMPLETE |
| Phase 2: Core | 2.1, 2.2, 2.3, 2.4, 2.5, 2.6 | COMPLETE |
| Phase 3: Automation | 3.1, 3.2, 3.3, 3.4 | COMPLETE |
| Phase 4: Demo & Docs | 4.1, 4.2, 4.3, 4.4, 4.5, 4.6 | COMPLETE |

**All 18 tasks complete. 29/29 tests passing. System demo-ready.**
