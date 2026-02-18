"""ExecutorAgent — delegates to Orchestrator._execute_approved_decisions."""

from __future__ import annotations

import time
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.vault_tools import VaultState
from agents.base_agent import AgentResult, BaseAgent


class ExecutorAgent(BaseAgent):
    """Executes approved and auto-approved decisions via the Orchestrator logic."""

    # Mirror of Orchestrator.ACTION_MCP_MAP — needed so unbound-method calls work
    ACTION_MCP_MAP: dict[str, tuple[str, str]] = {
        "send_email": ("email", "send_email"),
        "create_calendar_event": ("calendar", "create_calendar_event"),
        "list_calendar_events": ("calendar", "list_upcoming_events"),
    }

    def run(self, state: VaultState) -> AgentResult:
        start = time.monotonic()

        # Use Orchestrator._execute_approved_decisions unbound
        from main import Orchestrator
        results: list[str] = Orchestrator._execute_approved_decisions(self, state)

        elapsed = time.monotonic() - start
        executed = sum(
            1 for r in results
            if "Executed" in r or "MCP" in r.upper()
        )
        status = "completed" if results else "skipped"

        return AgentResult(
            agent_name="executor",
            status=status,
            messages=results,
            elapsed_seconds=elapsed,
            decisions_executed=executed,
        )

    # -- Methods expected by Orchestrator._execute_approved_decisions ----------

    def _extract_action_details(self, decision) -> dict:
        from main import Orchestrator
        return Orchestrator._extract_action_details(self, decision)

    def _get_memory_context(self, action_type: str, action_details: dict, state: VaultState) -> str:
        from main import Orchestrator
        return Orchestrator._get_memory_context(self, action_type, action_details, state)

    def _check_repeated_failures(self, state: VaultState) -> None:
        from main import Orchestrator
        return Orchestrator._check_repeated_failures(self, state)

    def _is_duplicate_decision(self, decision, state: VaultState) -> bool:
        from main import Orchestrator
        return Orchestrator._is_duplicate_decision(self, decision, state)

    def _is_auto_approved(self, decision) -> bool:
        from main import Orchestrator
        return Orchestrator._is_auto_approved(self, decision)

    def _maybe_complete_task(self, task_id: str):
        from main import Orchestrator
        return Orchestrator._maybe_complete_task(self, task_id)

    def _extract_and_save_memory(self, decision, action_type: str, action_details: dict) -> None:
        from main import Orchestrator
        return Orchestrator._extract_and_save_memory(self, decision, action_type, action_details)
