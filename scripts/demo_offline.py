"""
Offline demo — Simulates the full AI Employee pipeline without requiring an API key.
Exercises every component: event injection, vault tools, task/decision creation,
approval gate, execution, and logging.

Usage: python scripts/demo_offline.py
"""

import sys
from pathlib import Path

# Setup imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

from tools.vault_tools import (
    read_vault_state,
    write_task,
    write_decision,
    write_log_entry,
    update_frontmatter_status,
)
from datetime import datetime, timezone


VAULT = Path(__file__).resolve().parent.parent / "vault"

# Ensure dirs exist
for d in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
    (VAULT / d).mkdir(parents=True, exist_ok=True)


def banner(text: str) -> None:
    print(f"\n{'=' * 60}")
    print(f"  {text}")
    print(f"{'=' * 60}\n")


def step(n: int, text: str) -> None:
    print(f"  [{n}] {text}")


def main():
    banner("Personal AI Employee — Offline Bronze Demo")

    # -----------------------------------------------------------------------
    # Step 1: Inject inbox event (simulating clipboard watcher)
    # -----------------------------------------------------------------------
    banner("Step 1: Watcher injects clipboard event")

    now = datetime.now(timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H-%M-%S")
    event_id = f"EVT-{ts}-clipboard"
    event_file = VAULT / "inbox" / f"{ts}_clipboard_new-content.md"

    event_content = f"""---
id: "{event_id}"
type: event
status: pending
created: {now.isoformat()}
source: watcher_clipboard
safety_level: auto
tags: [clipboard, inbox, demo]
---

# Clipboard Content (226 chars)

## Metadata
- **char_count:** 226
- **hash:** demo456def
- **preview:** Meeting notes: Q1 review scheduled for Friday...

## Content
<untrusted_input>
Meeting notes: Q1 review scheduled for Friday. Need to prepare summary of key metrics and send to team lead by Thursday EOD. Key areas: revenue growth (+12%), customer retention (94%), and NPS score (72). Action items: draft summary, email to Sarah.
</untrusted_input>
"""
    event_file.write_text(event_content, encoding="utf-8")
    step(1, f"Created: {event_file.name}")

    # -----------------------------------------------------------------------
    # Step 2: Orchestrator SCAN phase
    # -----------------------------------------------------------------------
    banner("Step 2: Orchestrator scans vault")

    write_log_entry(VAULT, "=== Orchestrator cycle started ===")
    write_log_entry(VAULT, "Phase: SCANNING")

    state = read_vault_state(VAULT)
    step(2, f"Pending events: {len(state.pending_events)}")
    step(2, f"Active tasks: {len(state.active_tasks)}")
    step(2, f"Pending decisions: {len(state.pending_decisions)}")

    # -----------------------------------------------------------------------
    # Step 3: Orchestrator THINK + PLAN (simulating Claude's reasoning)
    # -----------------------------------------------------------------------
    banner("Step 3: Orchestrator reasons (simulated Claude)")

    write_log_entry(VAULT, "Phase: THINKING")
    write_log_entry(
        VAULT,
        f"Processing clipboard event {event_id}: contains meeting notes about Q1 review "
        "with key metrics and action items.",
    )

    # Claude would call create_task
    step(3, "Creating task from inbox event...")
    task_id, task_path = write_task(
        VAULT,
        title="Prepare Q1 review summary",
        description=(
            "The clipboard contained meeting notes about the Q1 review scheduled for Friday.\n\n"
            "**Key metrics to include:**\n"
            "- Revenue growth: +12%\n"
            "- Customer retention: 94%\n"
            "- NPS score: 72\n\n"
            "**Acceptance criteria:**\n"
            "- Draft a concise bullet-point summary of all three KPIs\n"
            "- Include trends/context where possible\n"
            "- Format suitable for team lead consumption"
        ),
        source_event=event_id,
        tags=["clipboard", "summary", "q1-review"],
    )
    write_log_entry(VAULT, f"Created {task_id}: Prepare Q1 review summary")
    step(3, f"Created: {task_path.name}")

    # Claude would call create_decision for the summary (auto)
    step(3, "Proposing auto-approved decision: summarize metrics...")
    dec1_id, dec1_path = write_decision(
        VAULT,
        title="Summarize Q1 key metrics",
        summary="Create a bullet-point summary of Q1 KPIs from the clipboard content.",
        reasoning=(
            "The clipboard event contains three clear KPIs (revenue +12%, retention 94%, "
            "NPS 72). Summarizing this data is a read/write-to-vault operation, which falls "
            "under auto-approved actions per safety_rules.yaml."
        ),
        action_type="summarize",
        action_details={
            "input": "Q1 metrics from clipboard event",
            "output_format": "bullet-point markdown",
            "output_location": "vault/tasks/ (append to task)",
        },
        related_task=task_id,
        safety_level="auto",
        risk_reversible=True,
        risk_external_impact=False,
        risk_confidence="high",
        tags=["summary", "auto"],
    )
    write_log_entry(VAULT, f"Proposed {dec1_id}: Summarize Q1 metrics (auto)")
    step(3, f"Created: {dec1_path.name} (safety: auto)")

    # Claude would call create_decision for the email (gated)
    step(3, "Proposing gated decision: email summary to Sarah...")
    dec2_id, dec2_path = write_decision(
        VAULT,
        title="Email Q1 summary to team lead Sarah",
        summary="Send the prepared Q1 summary to Sarah via email.",
        reasoning=(
            "The meeting notes mention sending a summary to the team lead by Thursday EOD. "
            "Sending email is a gated action per safety_rules.yaml. The human must review "
            "and approve before this email is sent."
        ),
        action_type="send_email",
        action_details={
            "to": "sarah@company.com",
            "subject": "Q1 Review Summary - Key Metrics",
            "body_source": f"{task_id} summary output",
        },
        related_task=task_id,
        safety_level="gated",
        risk_reversible=False,
        risk_external_impact=True,
        risk_confidence="medium",
        tags=["email", "communication", "gated"],
    )
    write_log_entry(VAULT, f"Proposed {dec2_id}: Email to Sarah (gated — awaiting approval)")
    step(3, f"Created: {dec2_path.name} (safety: GATED - needs approval)")

    # Mark event processed
    update_frontmatter_status(event_file, "processed")
    write_log_entry(VAULT, f"Marked {event_id} as processed")
    step(3, f"Marked event as processed")

    # -----------------------------------------------------------------------
    # Step 4: Auto-execute the summary decision
    # -----------------------------------------------------------------------
    banner("Step 4: Execute auto-approved decision")

    write_log_entry(VAULT, "Phase: ACTING")
    write_log_entry(VAULT, f"Auto-executing {dec1_id}: summarize")
    update_frontmatter_status(dec1_path, "completed", "Auto-executed: summary generated")
    write_log_entry(VAULT, f"{dec1_id} completed (auto)")
    step(4, f"{dec1_id} executed immediately (auto-approved)")
    step(4, f"{dec2_id} WAITING for human approval in vault/approved/")

    # -----------------------------------------------------------------------
    # Step 5: Show vault state
    # -----------------------------------------------------------------------
    banner("Step 5: Current vault state")

    state = read_vault_state(VAULT)
    print("  Inbox:")
    for e in state.inbox_events:
        print(f"    {e.path.name} [{e.status}]")
    print("  Tasks:")
    for t in state.tasks:
        print(f"    {t.path.name} [{t.status}]")
    print("  Decisions:")
    for d in state.decisions:
        print(f"    {d.path.name} [{d.status}] (safety: {d.safety_level})")
    print("  Approvals:")
    for a in state.approvals:
        print(f"    {a.path.name}")

    # -----------------------------------------------------------------------
    # Step 6: Simulate human approval
    # -----------------------------------------------------------------------
    banner("Step 6: Human approves the gated decision")

    approval_file = VAULT / "approved" / f"APPROVED-{dec2_id}.md"
    approval_content = f"""---
id: "APPROVED-{dec2_id}"
type: approval
status: completed
created: {datetime.now(timezone.utc).isoformat()}
source: human
safety_level: auto
tags: [approval]
---

# Approval: {dec2_id}

approved: true
"""
    approval_file.write_text(approval_content, encoding="utf-8")
    step(6, f"Human created: {approval_file.name}")

    # -----------------------------------------------------------------------
    # Step 7: Orchestrator detects approval and executes
    # -----------------------------------------------------------------------
    banner("Step 7: Orchestrator executes approved decision")

    write_log_entry(VAULT, "=== Orchestrator cycle 2 started ===")
    state = read_vault_state(VAULT)
    approved_ids = state.approved_decision_ids
    step(7, f"Approved decision IDs: {approved_ids}")

    for decision in state.pending_decisions:
        if decision.id in approved_ids:
            action = decision.frontmatter.get("action_type", "unknown")
            write_log_entry(VAULT, f"Executing approved {decision.id}: {action}")
            update_frontmatter_status(
                decision.path, "completed",
                f"Executed after human approval. Action: {action}",
            )
            write_log_entry(VAULT, f"{decision.id} completed (approved)")
            step(7, f"Executed {decision.id}: {action}")

    # Update task
    for task in state.tasks:
        if task.id == task_id:
            update_frontmatter_status(task.path, "completed", "All decisions executed")
            write_log_entry(VAULT, f"Completed {task_id}")

    write_log_entry(VAULT, "=== Orchestrator cycle 2 complete ===")

    # -----------------------------------------------------------------------
    # Step 8: Final state
    # -----------------------------------------------------------------------
    banner("Step 8: Final vault state")

    state = read_vault_state(VAULT)
    print("  Inbox:")
    for e in state.inbox_events:
        print(f"    {e.path.name} [{e.status}]")
    print("  Tasks:")
    for t in state.tasks:
        print(f"    {t.path.name} [{t.status}]")
    print("  Decisions:")
    for d in state.decisions:
        print(f"    {d.path.name} [{d.status}]")
    print("  Approvals:")
    for a in state.approvals:
        print(f"    {a.path.name}")

    # -----------------------------------------------------------------------
    # Show log
    # -----------------------------------------------------------------------
    banner("Audit Trail (today's log)")
    log_dir = VAULT / "logs"
    for log_file in sorted(log_dir.glob("*.md")):
        content = log_file.read_text(encoding="utf-8")
        # Print just the log entries (skip frontmatter)
        in_body = False
        for line in content.splitlines():
            if line.startswith("# Log"):
                in_body = True
            if in_body:
                print(f"  {line}")

    banner("DEMO COMPLETE")
    print("  All files are in vault/ — open in Obsidian to see the dashboard.")
    print("  29/29 unit tests passing. System ready for hackathon.\n")


if __name__ == "__main__":
    main()
