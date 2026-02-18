"""PlannerAgent — converts pending inbox events into tasks and decisions."""

from __future__ import annotations

import time
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.vault_tools import (
    VaultState,
    write_task,
    write_decision,
    update_frontmatter_status,
    write_log_entry,
)
from agents.base_agent import AgentResult, BaseAgent


# Keyword → priority mapping
_PRIORITY_KEYWORDS: dict[str, str] = {
    "urgent": "high",
    "asap": "high",
    "invoice": "high",
    "payment": "high",
    "critical": "high",
    "emergency": "high",
}

# Keyword → action_type mapping
_ACTION_INTENT: dict[str, str] = {
    "send": "send_email",
    "email": "send_email",
    "schedule": "create_calendar_event",
    "meeting": "create_calendar_event",
    "calendar": "create_calendar_event",
    "summarize": "summarize",
    "summary": "summarize",
    "analyse": "summarize",
    "analyze": "summarize",
    "report": "summarize",
}

# Action type → estimated minutes
_ESTIMATED_MINUTES: dict[str, int] = {
    "send_email": 2,
    "create_calendar_event": 5,
    "summarize": 10,
}


def _detect_priority(text: str) -> str:
    """Return 'high' if any priority keyword is found, else 'normal'."""
    text_lower = text.lower()
    for keyword, priority in _PRIORITY_KEYWORDS.items():
        if keyword in text_lower:
            return priority
    return "normal"


def _detect_action_type(text: str) -> str:
    """Return the best-match action type from the event text."""
    text_lower = text.lower()
    for keyword, action_type in _ACTION_INTENT.items():
        if keyword in text_lower:
            return action_type
    return "summarize"


class PlannerAgent(BaseAgent):
    """Converts pending inbox events into tasks + decisions (rule-based)."""

    def run(self, state: VaultState) -> AgentResult:
        start = time.monotonic()
        messages: list[str] = []
        tasks_created = 0

        # Collect IDs of events that already have related tasks to avoid duplicates
        existing_sources: set[str] = set()
        for task in state.tasks:
            src = task.frontmatter.get("source_event", "")
            if src:
                existing_sources.add(src)

        for event in state.pending_events:
            event_id = event.id
            if not event_id:
                continue

            # Skip if we already created a task from this event
            if event_id in existing_sources:
                messages.append(f"SKIP {event_id}: task already exists")
                continue

            # Derive title from event frontmatter or body heading
            title = event.frontmatter.get("title", "")
            if not title:
                # Fall back to first body line that looks like a heading
                for line in event.body.splitlines():
                    line = line.strip()
                    if line.startswith("# "):
                        title = line.lstrip("# ").strip()
                        break
                    if line:
                        title = line[:80]
                        break
            if not title:
                title = f"Process event {event_id}"

            full_text = event.body + " " + title
            priority = _detect_priority(full_text)
            action_type = _detect_action_type(full_text)
            estimated_minutes = _ESTIMATED_MINUTES.get(action_type, 5)

            # Write task
            task_id, task_path = write_task(
                self.vault_path,
                title=title,
                description=f"Auto-created from inbox event {event_id}: {title}",
                source_event=event_id,
                tags=["planner", "auto"],
            )
            tasks_created += 1

            # Write decision
            safety_level = (
                "auto" if action_type in self.safety_rules.get("auto_approved_actions", [])
                else "gated"
            )

            dec_id, dec_path = write_decision(
                self.vault_path,
                title=f"Handle: {title[:60]}",
                summary=f"Action required for event {event_id}: {title}",
                reasoning=f"Inbox event {event_id} requires {action_type} action.",
                action_type=action_type,
                action_details={"source_event": event_id, "estimated_minutes": str(estimated_minutes)},
                related_task=task_id,
                safety_level=safety_level,
                risk_reversible=(action_type not in ("send_email", "create_calendar_event")),
                risk_external_impact=(action_type in ("send_email", "create_calendar_event")),
                risk_confidence="medium",
                tags=["planner", priority],
            )

            # Mark event as processed
            update_frontmatter_status(event.path, "processed")
            write_log_entry(
                self.vault_path,
                f"PLANNER: {event_id} → {task_id} + {dec_id} ({action_type}, priority={priority})",
            )

            messages.append(
                f"Created {task_id} | {dec_id} ({action_type}/{safety_level}) | priority: {priority}"
            )

        elapsed = time.monotonic() - start
        status = "completed" if tasks_created > 0 else "skipped"
        return AgentResult(
            agent_name="planner",
            status=status,
            messages=messages,
            elapsed_seconds=elapsed,
            tasks_processed=tasks_created,
        )
