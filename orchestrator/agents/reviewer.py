"""ReviewerAgent — validates completed decisions and flags errors."""

from __future__ import annotations

import time
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.vault_tools import (
    VaultState,
    update_frontmatter_status,
    write_log_entry,
)
from agents.base_agent import AgentResult, BaseAgent


_ERROR_INDICATORS: frozenset[str] = frozenset({
    "error:",
    "failed",
    "exception",
    "traceback",
    "mcp failed",
    "mcp error",
})


class ReviewerAgent(BaseAgent):
    """Reviews recently-completed decisions and flags suspicious ones."""

    def run(self, state: VaultState) -> AgentResult:
        start = time.monotonic()
        messages: list[str] = []
        flagged = 0
        tasks_checked = 0

        # 1. Inspect completed decisions for error indicators
        completed_decisions = [d for d in state.decisions if d.status == "completed"]
        for dec in completed_decisions:
            body_lower = dec.body.lower()
            fm_note = str(dec.frontmatter.get("note", "")).lower()
            combined = body_lower + " " + fm_note

            if any(indicator in combined for indicator in _ERROR_INDICATORS):
                update_frontmatter_status(
                    dec.path,
                    "flagged",
                    "Reviewer: needs human check",
                )
                write_log_entry(
                    self.vault_path,
                    f"REVIEWER FLAGGED {dec.id}: error indicator found",
                    level="warning",
                )
                messages.append(f"FLAGGED {dec.id}: error indicator detected")
                flagged += 1
            else:
                messages.append(f"OK {dec.id}: validated")

        # 2. Try to auto-complete tasks whose decisions are all resolved
        from main import Orchestrator
        for task in state.active_tasks:
            task_id = task.id
            if not task_id:
                continue
            result = Orchestrator._maybe_complete_task(self, task_id)
            tasks_checked += 1
            if result:
                messages.append(result)

        elapsed = time.monotonic() - start
        status = "completed" if (completed_decisions or state.active_tasks) else "skipped"

        return AgentResult(
            agent_name="reviewer",
            status=status,
            messages=messages,
            elapsed_seconds=elapsed,
            tasks_processed=tasks_checked,
        )

    # -- Methods expected by Orchestrator._maybe_complete_task ----------------

    def _extract_action_details(self, decision) -> dict:
        from main import Orchestrator
        return Orchestrator._extract_action_details(self, decision)

    def _is_duplicate_decision(self, decision, state: VaultState) -> bool:
        from main import Orchestrator
        return Orchestrator._is_duplicate_decision(self, decision, state)

    def _is_auto_approved(self, decision) -> bool:
        from main import Orchestrator
        return Orchestrator._is_auto_approved(self, decision)
