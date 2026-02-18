"""MultiAgentOrchestrator — coordinates Planner → Executor → Reviewer pipeline."""

from __future__ import annotations

import time
import uuid
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tools.vault_tools import read_vault_state, write_log_entry
from agents.base_agent import AgentResult
from agents.planner import PlannerAgent
from agents.executor import ExecutorAgent
from agents.reviewer import ReviewerAgent


class MultiAgentOrchestrator:
    """
    Platinum-tier orchestrator implementing the three-agent pipeline:

        PlannerAgent → ExecutorAgent → ReviewerAgent

    Each agent receives a fresh vault state. Health monitoring and scheduling
    hooks are called after the pipeline completes.
    """

    def __init__(
        self,
        vault_path: Path,
        safety_rules: dict,
        mcp_registry,
        health_monitor=None,
        scheduler=None,
    ) -> None:
        self.vault_path = vault_path
        self.safety_rules = safety_rules
        self.mcp_registry = mcp_registry
        self.health_monitor = health_monitor
        self.scheduler = scheduler

        agent_args = (vault_path, safety_rules, mcp_registry)
        self.planner = PlannerAgent(*agent_args)
        self.executor = ExecutorAgent(*agent_args)
        self.reviewer = ReviewerAgent(*agent_args)

    def run_cycle(self) -> dict:
        """Run one full Planner → Executor → Reviewer cycle."""
        cycle_id = str(uuid.uuid4())[:8]
        cycle_start = time.monotonic()
        write_log_entry(self.vault_path, f"=== MultiAgent cycle {cycle_id} started ===")

        agent_results: list[AgentResult] = []

        # --- Planner ---
        state = read_vault_state(self.vault_path)
        planner_result = self.planner.run(state)
        agent_results.append(planner_result)
        write_log_entry(
            self.vault_path,
            f"[Planner] {planner_result.status} — {len(planner_result.messages)} message(s)",
        )

        # --- Executor (fresh state after planner writes) ---
        state = read_vault_state(self.vault_path)
        executor_result = self.executor.run(state)
        agent_results.append(executor_result)
        write_log_entry(
            self.vault_path,
            f"[Executor] {executor_result.status} — {executor_result.decisions_executed} executed",
        )

        # --- Reviewer (fresh state again) ---
        state = read_vault_state(self.vault_path)
        reviewer_result = self.reviewer.run(state)
        agent_results.append(reviewer_result)
        write_log_entry(
            self.vault_path,
            f"[Reviewer] {reviewer_result.status} — {reviewer_result.tasks_processed} tasks checked",
        )

        elapsed = time.monotonic() - cycle_start

        # --- Health monitor ---
        if self.health_monitor is not None:
            final_state = read_vault_state(self.vault_path)
            blocked_count = sum(
                1 for d in final_state.decisions if d.status == "blocked"
            )
            error_count = sum(
                1 for r in agent_results if r.status == "error"
            )
            cycle_data = {
                "elapsed_seconds": elapsed,
                "decisions_executed": executor_result.decisions_executed,
                "decisions_blocked": blocked_count,
                "status": "error" if error_count > 0 else "completed",
            }
            self.health_monitor.record_cycle(cycle_id, cycle_data)
            for ar in agent_results:
                self.health_monitor.record_agent_run(cycle_id, ar)

        # --- Scheduler ---
        scheduler_messages: list[str] = []
        if self.scheduler is not None:
            scheduler_messages = self.scheduler.check_and_trigger()

        write_log_entry(
            self.vault_path,
            f"=== MultiAgent cycle {cycle_id} complete ({elapsed:.2f}s) ===",
        )

        return {
            "cycle_id": cycle_id,
            "elapsed_seconds": elapsed,
            "agents": {ar.agent_name: ar for ar in agent_results},
            "scheduler_messages": scheduler_messages,
            "status": "completed",
        }
