# Personal AI Employee — Bronze Tier

A local-first AI Employee system that uses an LLM as a reasoning engine, an Obsidian vault as memory/dashboard, Python watchers for perception, and MCP servers for actions.

Built for the **Personal AI Employee Hackathon: Building Autonomous Digital FTEs**.

## Architecture

```
WATCHERS (Python)  ──►  VAULT (Obsidian)  ◄──►  ORCHESTRATOR (LLM API)
  clipboard              inbox/                    reads state
  file                   tasks/                    creates tasks
                         decisions/                proposes decisions
                         approved/     ◄── HUMAN   reviews + approves
                         logs/                     full audit trail
                         memory/
```

## Quick Start

```bash
# 1. Install dependencies
bash install_dependencies.sh

# 2. Set API key — pick ONE provider:
#    OPTION A: Google Gemini (FREE — recommended)
export GOOGLE_API_KEY="..."    # Get free at: https://aistudio.google.com/apikey

#    OPTION B: Ollama (FREE + LOCAL — no API key needed)
#    Just install from https://ollama.com and run: ollama serve

#    OPTION C: Anthropic (PAID)
export ANTHROPIC_API_KEY="sk-ant-..."

# 3. Run the system (default: gemini)
bash run_system.sh                        # uses gemini
bash run_system.sh --provider ollama      # uses local ollama
bash run_system.sh --provider anthropic   # uses anthropic
```

### LLM Provider Comparison

| Provider | Cost | Setup | Model |
|----------|------|-------|-------|
| **Gemini** (default) | Free | Set `GOOGLE_API_KEY` | gemini-2.5-flash |
| **Ollama** | Free | Install Ollama locally | llama3.1 |
| **Anthropic** | Paid | Set `ANTHROPIC_API_KEY` | claude-sonnet-4-5 |

## Project Structure

```
hackathon_0/
├── CONSTITUTION.md          # Governing document
├── config/                  # Settings, safety rules, MCP registry
├── watchers/                # Clipboard + file watchers (Python)
├── orchestrator/            # Claude-powered reasoning engine
│   ├── main.py              # SCAN→THINK→PLAN→WRITE→ACT loop
│   ├── prompts/             # System prompt + templates
│   └── tools/               # Vault I/O library
├── vault/                   # Obsidian-compatible markdown state
│   ├── dashboard.md         # Dataview-powered control panel
│   ├── inbox/               # Events from watchers
│   ├── tasks/               # Tracked work items
│   ├── decisions/           # Proposed actions
│   ├── approved/            # Human approval files
│   ├── logs/                # Audit trail
│   └── memory/              # Long-term knowledge
├── actions/                 # MCP servers (file ops, web search)
├── scripts/                 # Setup, launch, demo scripts
├── tests/                   # 29 unit + integration tests
└── docs/                    # Specification, architecture, plans
```

## Demo

### With API Key

```bash
bash scripts/demo.sh
```

### Without API Key (Offline)

```bash
python scripts/demo_offline.py
```

The offline demo simulates the full pipeline:
1. Clipboard event injected into inbox
2. Orchestrator creates task + decisions
3. Auto-approved decision executes immediately
4. Gated decision waits for human approval
5. Approval file created → decision executed
6. Full audit trail in logs

### What You'll See

```
Step 1: Watcher injects clipboard event
Step 2: Orchestrator scans vault
Step 3: Orchestrator creates TASK-001, DEC-001 (auto), DEC-002 (gated)
Step 4: DEC-001 executed immediately
Step 5: DEC-002 waiting for approval
Step 6: Human approves DEC-002
Step 7: DEC-002 executed
Step 8: All files completed, full log trail
```

## How It Works

### Safety Levels

| Level | Action | Behavior |
|-------|--------|----------|
| **Auto** | file_read, web_search, summarize | Execute immediately |
| **Gated** | send_email, create_event | Wait for human approval |
| **Blocked** | delete_file, system_command | Never execute |

### Approval Flow

1. Orchestrator writes `vault/decisions/DEC-001_send-email.md` (status: pending)
2. Human reviews in Obsidian
3. Human creates `vault/approved/APPROVED-DEC-001.md`
4. Next orchestrator cycle detects approval and executes
5. Decision status updated to `completed`

## Running Tests

```bash
python -m pytest tests/ -v
```

Expected: 29/29 passing.

## Configuration

Edit `config/settings.yaml`:

```yaml
system:
  name: "Jarvis"          # AI employee name
  operator_title: "Boss"   # How it addresses you
  tier: bronze

orchestrator:
  poll_interval_seconds: 30
  auto_task_creation: false
```

## Obsidian Setup

1. Open Obsidian
2. Open folder as vault → select `vault/`
3. Install the **Dataview** community plugin
4. Open `dashboard.md` — see live system state

## Docs

- [CONSTITUTION.md](CONSTITUTION.md) — Governing document
- [docs/SPECIFICATION.md](docs/SPECIFICATION.md) — Full system specification
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Architecture deep-dive
- [docs/TASKS.md](docs/TASKS.md) — Implementation task breakdown
- [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) — Sprint plan

## Bronze → Silver Upgrade

Silver adds: email watcher, calendar watcher, email send (gated), calendar create (gated), continuous orchestrator loop, learning memory.

See [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) Section 6 for the full roadmap.
