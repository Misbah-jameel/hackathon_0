# DEMO_SCRIPT.md — Hackathon Demo Walkthrough

## Setup (Before Demo)

1. Open two windows side-by-side: **Terminal** and **Obsidian**
2. Obsidian vault pointed at `vault/`
3. Dashboard open in Obsidian
4. Clean vault: no files in inbox/tasks/decisions/approved

## Demo Script (~2 minutes)

### Act 1: "Meet Jarvis" (15 seconds)

**Show:**
- Obsidian dashboard (empty — system is idle)
- Terminal: explain the architecture

**Say:**
> "This is Jarvis, a Personal AI Employee. It watches for events, reasons about them using Claude, and proposes actions — but it can never act externally without human approval."

### Act 2: "Something Happens" (20 seconds)

**Action:** Run the offline demo or copy text to clipboard

```bash
python scripts/demo_offline.py
```

**Show:**
- Event file appearing in `vault/inbox/`
- Open the event in Obsidian — show YAML frontmatter and untrusted_input wrapping

**Say:**
> "A clipboard event was detected. The watcher wrote it as a markdown file with structured metadata. Notice the content is wrapped in untrusted_input tags — that's our prompt injection defense."

### Act 3: "Jarvis Thinks" (30 seconds)

**Show:**
- Terminal output: orchestrator scanning, reasoning
- TASK-001 appearing in `vault/tasks/`
- DEC-001 and DEC-002 appearing in `vault/decisions/`
- Obsidian dashboard updating

**Say:**
> "The orchestrator read the event, called Claude, and made three decisions:
> 1. Created a task to prepare a Q1 summary
> 2. Auto-approved a summarization decision — safe, local-only
> 3. Proposed sending an email — but this is GATED. It can't send without my approval."

### Act 4: "The Safety Gate" (20 seconds)

**Show:**
- Open DEC-002 in Obsidian
- Point out: Summary, Reasoning, Risk Assessment, "To Approve" instructions

**Say:**
> "Every gated decision has reasoning, risk assessment, and clear approval instructions. The system literally cannot proceed without a human creating an approval file."

### Act 5: "Human Approves" (15 seconds)

**Action:** Show the approval file being created

**Show:**
- `vault/approved/APPROVED-DEC-002.md` appearing

**Say:**
> "I've reviewed and approved. In production, this would be a single click in Obsidian."

### Act 6: "Execution + Audit Trail" (20 seconds)

**Show:**
- Decision status changing to `completed`
- Log file in `vault/logs/` with full audit trail
- Dashboard showing all items processed

**Say:**
> "Jarvis detected the approval, executed the action, and logged everything. Full audit trail — every decision, every approval, every execution is a markdown file you can read."

### Closing (10 seconds)

**Show:** Final dashboard state

**Say:**
> "Local-first, file-based, human-in-the-loop. Every piece of state is a markdown file — no databases, no hidden state. And it runs with two commands: install and run."

## Key Points to Emphasize

1. **File-as-state** — Everything is a readable markdown file
2. **Safety gates** — Gated actions cannot bypass human approval
3. **Prompt injection defense** — External content is untrusted
4. **Full audit trail** — Every action is logged
5. **Works offline** — Core pipeline runs without API key
6. **Two-command setup** — `bash install_dependencies.sh && bash run_system.sh`
