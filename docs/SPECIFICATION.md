# SPECIFICATION.md — Bronze-Tier Personal AI Employee

**Version:** 1.0.0-bronze
**Hackathon:** Personal AI Employee Hackathon: Building Autonomous Digital FTEs

---

## 1. Project Directory Tree

```
hackathon_0/
├── CONSTITUTION.md              # Governing document (immutable at runtime)
├── CLAUDE.md                    # Claude Code project instructions
├── requirements.txt             # Python dependencies
│
├── config/
│   ├── settings.yaml            # System identity, poll intervals, feature flags
│   ├── safety_rules.yaml        # Auto/gated/blocked action classifications
│   └── mcp_servers.json         # MCP server registry with safety levels
│
├── watchers/                    # Perception layer (Python)
│   ├── base_watcher.py          # Abstract base class + Event dataclass
│   ├── clipboard_watcher.py     # Monitors system clipboard (Bronze)
│   └── file_watcher.py          # Monitors local directories (Bronze)
│
├── orchestrator/                # Reasoning layer (Claude Code + Python)
│   ├── __init__.py
│   ├── main.py                  # Entry point — SCAN→THINK→PLAN→WRITE→ACT
│   ├── prompts/
│   │   ├── system.md            # Jarvis system prompt
│   │   ├── task_router.md       # Prompt for event→task routing
│   │   └── decision.md          # Prompt for task→decision proposals
│   └── tools/
│       ├── __init__.py
│       └── vault_tools.py       # Vault I/O: parse, read, write, IDs
│
├── vault/                       # Memory layer (Obsidian-compatible markdown)
│   ├── dashboard.md             # Obsidian home page with Dataview queries
│   ├── inbox/                   # Raw events from watchers
│   ├── tasks/                   # Tracked work items
│   ├── decisions/               # Proposed actions (pending approval)
│   ├── approved/                # Human approval files
│   ├── logs/                    # Daily execution logs
│   └── memory/                  # Long-term knowledge
│       ├── facts.md
│       ├── preferences.md
│       └── contacts.md
│
├── actions/                     # Action layer (MCP servers)
│   ├── mcp_file_ops/
│   │   ├── __init__.py
│   │   └── server.py            # File read/write/list (auto-approved)
│   └── mcp_web/
│       ├── __init__.py
│       └── server.py            # Web search + URL fetch (auto-approved)
│
├── scripts/
│   ├── setup.sh                 # One-command bootstrap
│   ├── start.sh                 # Launch watchers + orchestrator
│   └── demo.sh                  # Full pipeline demo
│
├── tests/
│   ├── __init__.py
│   ├── test_vault_tools.py      # Vault I/O unit tests
│   ├── test_watchers.py         # Watcher event serialization tests
│   └── test_orchestrator.py     # Orchestrator flow tests (no API)
│
└── docs/
    ├── SPECIFICATION.md          # This file
    └── ARCHITECTURE.md           # Deep architecture explanation
```

---

## 2. Architecture Explanation

The system follows a **four-pillar architecture** where each concern is isolated:

### Perception (Watchers)
Python scripts that monitor external sources and convert real-world events into structured markdown files in `vault/inbox/`. They are stateless between poll cycles (except for deduplication hashes). They never call the orchestrator or MCP servers directly.

### Reasoning (Orchestrator)
The orchestrator reads vault state, builds a prioritized context window, and calls the Claude API with tool-use enabled. Claude reasons about events, creates tasks, proposes decisions, and logs its thinking. The orchestrator handles the tool-call loop: Claude returns tool_use blocks, the orchestrator executes them (writing to the vault), and feeds results back until Claude finishes.

### Memory (Vault)
An Obsidian-compatible folder of markdown files with YAML frontmatter. Every piece of system state — events, tasks, decisions, approvals, logs, and long-term memory — is a human-readable markdown file. No databases. No hidden state. The vault is the single source of truth.

### Action (MCP Servers)
Modular servers that execute real-world operations. Each server exposes tools via the MCP protocol (stdio JSON-RPC). Safety levels are enforced: auto-approved actions execute immediately, gated actions require a human approval file, blocked actions are rejected.

---

## 3. Component Responsibilities

| Component | File(s) | Responsibility |
|---|---|---|
| **BaseWatcher** | `watchers/base_watcher.py` | Abstract polling loop, event serialization to markdown, dry-run support |
| **ClipboardWatcher** | `watchers/clipboard_watcher.py` | Detect new clipboard text via hash deduplication, write to inbox |
| **FileWatcher** | `watchers/file_watcher.py` | Detect new/modified files in watched directories via mtime tracking |
| **VaultTools** | `orchestrator/tools/vault_tools.py` | Parse frontmatter, read full vault state, generate sequential IDs, write tasks/decisions/logs, update statuses |
| **Orchestrator** | `orchestrator/main.py` | SCAN→THINK→PLAN→WRITE→ACT loop, Claude API integration, tool-call execution, approval processing |
| **System Prompt** | `orchestrator/prompts/system.md` | Jarvis identity, behavioral rules, safety level definitions |
| **TaskRouter Prompt** | `orchestrator/prompts/task_router.md` | Rules for converting inbox events into tasks |
| **Decision Prompt** | `orchestrator/prompts/decision.md` | Rules for proposing actions with proper safety classification |
| **FileOps MCP** | `actions/mcp_file_ops/server.py` | Sandboxed file read/write/list within allowed paths |
| **WebSearch MCP** | `actions/mcp_web/server.py` | DuckDuckGo instant answers, URL fetching within allowed domains |
| **Dashboard** | `vault/dashboard.md` | Obsidian Dataview queries showing pending decisions, active tasks, recent events |

---

## 4. Data Flow Diagram

```
                        ┌──────────────────────┐
                        │    HUMAN OPERATOR     │
                        │   (Obsidian Vault)    │
                        └───┬──────────────┬────┘
                  reviews   │              │  creates approval
                  dashboard │              │  files in vault/
                            │              │  approved/
          ┌─────────────────┴──────────────┴─────────────────┐
          │                                                   │
          ▼                                                   ▼
┌───────────────────┐                          ┌──────────────────────┐
│  WATCHERS         │                          │  VAULT               │
│  (Python scripts) │──── write events ───────►│  vault/inbox/        │
│                   │                          │  vault/tasks/        │
│  • clipboard      │                          │  vault/decisions/    │
│  • file           │                          │  vault/approved/     │
└───────────────────┘                          │  vault/logs/         │
                                               │  vault/memory/       │
                                               └──────┬───────────────┘
                                                      │
                                          read state  │  write results
                                                      │
                                               ┌──────┴───────────────┐
                                               │  ORCHESTRATOR        │
                                               │  (Claude Code API)   │
                                               │                      │
                                               │  1. SCAN inbox +     │
                                               │     approvals        │
                                               │  2. THINK via Claude │
                                               │     with tools       │
                                               │  3. PLAN tasks +     │
                                               │     decisions        │
                                               │  4. WRITE to vault   │
                                               │  5. ACT on approved  │
                                               └──────┬───────────────┘
                                                      │
                                          calls tools │ (for approved
                                                      │  gated actions)
                                                      ▼
                                               ┌──────────────────────┐
                                               │  MCP SERVERS         │
                                               │  • file_ops (auto)   │
                                               │  • web_search (auto) │
                                               │  • email (gated) *   │
                                               │  • calendar (gated) *│
                                               └──────────────────────┘
                                                * Silver tier
```

### Data Flow Step-by-Step

```
EXTERNAL EVENT (clipboard copy, file change)
    │
    ▼
WATCHER detects change, creates markdown in vault/inbox/
    │
    ▼
ORCHESTRATOR scans vault/inbox/ for status: pending
    │
    ▼
ORCHESTRATOR sends context to Claude API with tool definitions
    │
    ▼
CLAUDE reasons, calls create_task → writes vault/tasks/TASK-NNN.md
    │
    ▼
CLAUDE calls create_decision → writes vault/decisions/DEC-NNN.md
    │
    ▼
CLAUDE calls mark_event_processed → updates inbox event status
    │
    ▼
IF decision.safety_level == "auto":
    ORCHESTRATOR executes immediately
ELIF decision.safety_level == "gated":
    ORCHESTRATOR waits for vault/approved/APPROVED-DEC-NNN.md
    │
    ▼
HUMAN reviews in Obsidian → creates approval file
    │
    ▼
NEXT ORCHESTRATOR CYCLE detects approval → executes action
    │
    ▼
ORCHESTRATOR updates decision status: completed
    │
    ▼
FULL AUDIT TRAIL written to vault/logs/YYYY-MM-DD_log.md
```

---

## 5. Step-by-Step System Behavior

### Cycle 1: Event Detection

1. **Clipboard watcher** polls every 5 seconds
2. User copies text: "Meeting notes: Q1 review Friday..."
3. Watcher computes SHA-256 hash, detects new content
4. Watcher writes `vault/inbox/2026-02-16T10-30-00_clipboard_new-content.md`
5. File contains YAML frontmatter (`status: pending`) + content in `<untrusted_input>` tags

### Cycle 2: Orchestrator Reasoning

6. **Orchestrator** scans vault — finds 1 pending inbox event
7. Builds context message with event body
8. Calls Claude API with system prompt + context + tool definitions
9. Claude calls `log_thought("Received clipboard with meeting notes about Q1 review")`
10. Claude calls `create_task(title="Prepare Q1 review summary", ...)`
    - Orchestrator writes `vault/tasks/TASK-001_prepare-q1-review-summary.md`
11. Claude calls `create_decision(title="Summarize Q1 metrics", safety_level="auto", ...)`
    - Orchestrator writes `vault/decisions/DEC-001_summarize-q1-metrics.md`
12. Claude calls `mark_event_processed(event_id="EVT-...")`
    - Orchestrator updates inbox event `status: processed`
13. All actions logged to `vault/logs/2026-02-16_log.md`

### Cycle 3: Gated Action (if applicable)

14. If a decision has `safety_level: gated`, it stays `status: pending`
15. Human opens Obsidian, sees pending decision on dashboard
16. Human reviews reasoning, proposed action, and risk assessment
17. Human creates `vault/approved/APPROVED-DEC-002.md`
18. Next orchestrator cycle detects the approval
19. Orchestrator executes the action via MCP server
20. Decision status updated to `completed`

---

## 6. Demo Scenario

### Scenario: "Clipboard to Summary Pipeline"

**Setup (30 seconds):**
- Open Obsidian pointed at `vault/` directory
- Run `bash scripts/setup.sh` (first time only)
- Show empty dashboard in Obsidian

**Trigger (10 seconds):**
- Copy this text to clipboard:
  > "Meeting notes: Q1 review scheduled for Friday. Revenue growth +12%, customer retention 94%, NPS 72. Need to prepare summary for team lead by Thursday EOD."

**Perception (10 seconds):**
- Show `vault/inbox/` — new event file appears
- Open the event in Obsidian — show YAML frontmatter + untrusted_input wrapping

**Reasoning (20 seconds):**
- Run `python orchestrator/main.py --once --verbose`
- Show console output: scanning → thinking → tool calls
- Show `vault/tasks/TASK-001_...md` appearing in Obsidian
- Show `vault/decisions/DEC-001_...md` appearing in Obsidian

**Decision Review (15 seconds):**
- Open the decision file — show:
  - Summary of proposed action
  - Reasoning section
  - Risk assessment
  - Approval instructions

**Approval (10 seconds):**
- Create `vault/approved/APPROVED-DEC-001.md` in Obsidian
- (Or run: `echo "approved: true" > vault/approved/APPROVED-DEC-001.md`)

**Execution (15 seconds):**
- Run `python orchestrator/main.py --once` again
- Show decision status change to `completed` in Obsidian
- Show execution log entry in `vault/logs/`

**Dashboard (10 seconds):**
- Show Obsidian dashboard with Dataview:
  - No pending decisions (all processed)
  - Task status updated
  - Full log trail visible

**Total demo time: ~2 minutes**

### Automated Demo

Run `bash scripts/demo.sh` to execute all steps automatically with console output showing the full pipeline.

---

## 7. Key Design Decisions

| Decision | Choice | Rationale |
|---|---|---|
| State storage | Markdown files | Human-readable, Obsidian-compatible, git-friendly, no DB required |
| Orchestrator model | Anthropic API with tool-use | Structured output via tool calls, no prompt-parsing needed |
| Safety mechanism | File-based approval gate | Works in Obsidian, no custom UI needed, auditable |
| Watcher architecture | Polling (not webhooks) | Simpler, no network setup, works locally |
| MCP servers | Stdio JSON-RPC | Standard protocol, easy to test, language-agnostic |
| Bronze scope | Clipboard + file watchers only | Proves the full pipeline without requiring API keys for email/calendar |
