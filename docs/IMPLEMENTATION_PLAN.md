# IMPLEMENTATION_PLAN.md — Execution Roadmap

**Project:** Personal AI Employee (Bronze Tier)
**Format:** 2-Day Hackathon Sprint

---

## 1. Two-Day Sprint Plan

### Day 1: Foundation + Core (8 hours)

| Hour | Milestone | Tasks | Deliverable |
|------|-----------|-------|-------------|
| 0:00–0:30 | **Project Bootstrap** | Run `init_project.sh`, create venv, install deps | Working dev environment |
| 0:30–1:00 | **Constitution Review** | Read CONSTITUTION.md, understand rules | Shared team understanding |
| 1:00–2:00 | **Vault Setup** | Create dashboard.md, memory stubs, config files | Obsidian vault opens clean |
| 2:00–3:00 | **Base Watcher** | Build `base_watcher.py` with Event dataclass | Abstract base + tests |
| 3:00–4:00 | **Clipboard Watcher** | Build `clipboard_watcher.py` with hash dedup | Clipboard → inbox working |
| 4:00–5:00 | **File Watcher** | Build `file_watcher.py` with mtime tracking | File drop → inbox working |
| 5:00–6:30 | **Vault Tools** | Build `vault_tools.py` — parse, read, write, IDs | Full vault I/O library |
| 6:30–8:00 | **Orchestrator Core** | Build `main.py` — scan/think/plan/write/act loop | Single-pass orchestrator |

**Day 1 Gate:** Clipboard watcher writes event → orchestrator reads it → creates task file.

### Day 2: Integration + Demo (8 hours)

| Hour | Milestone | Tasks | Deliverable |
|------|-----------|-------|-------------|
| 0:00–1:00 | **Orchestrator Prompts** | Create system.md, task_router.md, decision.md | Claude reasoning templates |
| 1:00–2:00 | **Approval System** | Wire approval detection + execution in orchestrator | Gated action flow working |
| 2:00–3:00 | **MCP Servers** | Build file_ops + web_search MCP servers | Action layer functional |
| 3:00–4:00 | **Integration Testing** | End-to-end: event → task → decision → approve → execute | Full pipeline verified |
| 4:00–5:00 | **Scripts** | setup.sh, start.sh, demo.sh, demo_offline.py | One-command launch |
| 5:00–6:00 | **Tests** | Write unit + integration tests, verify 29/29 pass | Test suite green |
| 6:00–7:00 | **Documentation** | README, SPECIFICATION, ARCHITECTURE, TASKS | Docs complete |
| 7:00–8:00 | **Demo Rehearsal** | Run full demo 3x, fix any issues, package | Demo-ready |

**Day 2 Gate:** Full demo runs cleanly in under 2 minutes.

---

## 2. Dependencies Between Tasks

```
init_project.sh
    │
    ├──► config files ──► safety_rules.yaml
    │                          │
    ├──► vault structure ──► dashboard.md
    │                          │
    └──► requirements.txt ──► venv
              │
              ▼
         base_watcher.py
          │          │
          ▼          ▼
  clipboard_watcher  file_watcher
          │
          ▼
     vault_tools.py
          │
          ├──► orchestrator/main.py
          │         │
          │         ├──► prompts (system, router, decision)
          │         │
          │         └──► approval system
          │
          ├──► MCP servers (file_ops, web_search)
          │
          └──► tests
                │
                ▼
          scripts + docs + demo
```

**Critical path:** init → base_watcher → vault_tools → orchestrator → approval → demo

---

## 3. Risk Mitigation

| Risk | Probability | Impact | Mitigation |
|------|-------------|--------|------------|
| API key issues (no credits, invalid) | High | Blocks live demo | Build `demo_offline.py` that works without API |
| Clipboard access fails on platform | Medium | Blocks clipboard watcher | File watcher is backup; demo uses file drop instead |
| Claude returns unexpected tool calls | Medium | Orchestrator crashes | Wrap all tool handling in try/except, log errors |
| Obsidian Dataview plugin missing | Low | Dashboard queries don't render | Dashboard still readable as plain markdown |
| Long Claude response times | Medium | Demo feels slow | Use `--once` mode, pre-warm with small context |
| Frontmatter parsing edge cases | Low | State corruption | Comprehensive tests, yaml.safe_load |

**Key mitigation:** The offline demo (`demo_offline.py`) bypasses all API dependencies and proves the full pipeline works. This is the fallback for any API-related issues.

---

## 4. Demo Readiness Checklist

### Pre-Demo Setup
- [ ] Python 3.12+ installed
- [ ] `bash install_dependencies.sh` runs clean
- [ ] `ANTHROPIC_API_KEY` exported (or offline demo ready)
- [ ] Obsidian installed with vault pointed at `vault/`
- [ ] Dataview plugin installed in Obsidian
- [ ] Terminal and Obsidian visible side-by-side
- [ ] `vault/inbox/`, `vault/tasks/`, `vault/decisions/` are empty

### Demo Flow Verification
- [ ] Clipboard watcher writes event to inbox
- [ ] Orchestrator creates TASK file with correct frontmatter
- [ ] Orchestrator creates DEC file (auto + gated)
- [ ] Auto-approved decision executes immediately
- [ ] Gated decision stays pending
- [ ] Human approval file triggers execution
- [ ] All status transitions logged in `vault/logs/`
- [ ] Obsidian dashboard shows live state via Dataview
- [ ] Full demo completes in under 2 minutes

### Backup Plan
- [ ] `python scripts/demo_offline.py` works without API
- [ ] File watcher works as alternative to clipboard watcher
- [ ] README has complete setup instructions

---

## 5. Bronze Completion Criteria

Per CONSTITUTION.md Section 9.1:

| Criterion | Status | Evidence |
|-----------|--------|----------|
| Clipboard watcher detects copied text and writes to `vault/inbox/` | DONE | `clipboard_watcher.py` + tests |
| Orchestrator reads inbox, creates a task in `vault/tasks/` | DONE | `orchestrator/main.py` creates TASK-NNN files |
| Orchestrator proposes a decision in `vault/decisions/` | DONE | Creates DEC-NNN files with reasoning |
| Human approves via Obsidian (creates approval file) | DONE | `APPROVED-DEC-NNN.md` mechanism |
| System detects approval and executes action | DONE | `_execute_approved_decisions()` method |
| Full trail visible in `vault/logs/` | DONE | Timestamped log entries for every action |

**Bronze is COMPLETE.**

---

## 6. Silver Upgrade Roadmap

### Silver Phase 1: Email Watcher
- Add `watchers/email_watcher.py` using IMAP/Gmail API
- Register in `config/settings.yaml` (enabled: true)
- Test with real email account
- Add email-specific event parsing

### Silver Phase 2: Calendar Watcher
- Add `watchers/calendar_watcher.py` using Google Calendar API
- Poll for upcoming events and new invitations
- Create calendar-aware tasks

### Silver Phase 3: Email MCP Server
- Implement `actions/mcp_email/server.py`
- SMTP/Gmail API integration
- Always gated — requires approval
- Full send logging

### Silver Phase 4: Calendar MCP Server
- Implement `actions/mcp_calendar/server.py`
- Create/update calendar events
- Always gated

### Silver Phase 5: Continuous Orchestrator
- Switch from `--once` to continuous loop
- Implement sleep intervals per `config/settings.yaml`
- Add health check endpoint
- Graceful shutdown handling

### Silver Phase 6: Learning Memory
- Extract preferences from corrections
- Update `vault/memory/preferences.md` automatically
- Contact extraction from email interactions
- Fact accumulation from processed tasks

### Silver Phase 7: Obsidian UX
- Dataview dashboards with charts
- Templater integration for quick approvals
- Hotkey for one-click approval
- Button plugin for common actions

---

## 7. Testing Strategy

### Unit Tests (Phase 2)
| Module | Tests | Coverage |
|--------|-------|----------|
| `vault_tools.py` | 17 tests | Parse, read, write, IDs, status updates |
| `base_watcher.py` | 5 tests | Event creation, markdown, dry-run |
| Orchestrator flow | 7 tests | State priority, approval detection, E2E flow |

### Integration Tests (Phase 3)
| Scenario | Method |
|----------|--------|
| Event → Task → Decision flow | `test_orchestrator.py::TestEndToEndFlow` |
| Approval detection | `test_orchestrator.py::TestApprovalDetection` |
| Full offline demo | `python scripts/demo_offline.py` (exit code 0) |

### Safety Tests (Phase 3)
| Scenario | Expected Result |
|----------|-----------------|
| Gated action without approval | Decision stays pending |
| Blocked action proposed | Rejected, logged as warning |
| Untrusted input contains instructions | Ignored by orchestrator |
| Modify constitution attempted | Blocked by safety rules |

### Demo Test (Phase 4)
| Step | Verification |
|------|-------------|
| Bash `scripts/demo.sh` | Completes without error |
| Python `scripts/demo_offline.py` | Exit code 0, all vault files created |
| `pytest tests/ -v` | 29/29 passing |

---

## 8. Sprint Burndown

```
Tasks Remaining
18 |████████████████████
16 |██████████████████
14 |████████████████      Day 1: Setup + Core
12 |██████████████
10 |████████████
 8 |██████████           ─── Day 1 Complete ───
 6 |████████
 4 |██████                Day 2: Integration + Demo
 2 |████
 0 |██                   ─── Day 2 Complete ───
   └──────────────────
    0  2  4  6  8 10 12 14 16
              Hours
```

**Current status: All 18 tasks complete. Sprint finished.**
