"""Tests for Platinum-tier multi-agent pipeline.

TestPlannerAgent    (4 tests)
TestExecutorAgent   (4 tests)
TestReviewerAgent   (4 tests)
TestMultiAgentCoordinator (4 tests)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# Make orchestrator importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

from tools.vault_tools import (
    VaultState,
    VaultFile,
    read_vault_state,
    write_task,
    write_decision,
    write_log_entry,
    update_frontmatter_status,
)
from agents.base_agent import AgentResult
from agents.planner import PlannerAgent
from agents.executor import ExecutorAgent
from agents.reviewer import ReviewerAgent
from multi_agent import MultiAgentOrchestrator


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def vault(tmp_path):
    """Minimal vault with all required subdirectories."""
    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (tmp_path / subdir).mkdir()
    return tmp_path


@pytest.fixture
def safety_rules():
    return {
        "auto_approved_actions": ["summarize", "vault_write", "file_read"],
        "blocked_actions": ["delete_external_file"],
        "semantic_duplicate_threshold": 0.6,
    }


@pytest.fixture
def no_op_mcp():
    """MCP registry that always succeeds with a dummy result."""
    registry = MagicMock()
    registry.call.return_value = {"result": "demo_success"}
    return registry


def _write_inbox_event(vault: Path, event_id: str, content: str, status: str = "pending") -> Path:
    filepath = vault / "inbox" / f"{event_id}_event.md"
    filepath.write_text(
        f"---\nid: \"{event_id}\"\ntype: inbox_event\nstatus: {status}\n"
        f"created: 2026-02-17T10:00:00Z\nsource: test\nsafety_level: auto\ntags: []\n---\n\n"
        f"{content}\n",
        encoding="utf-8",
    )
    return filepath


def _write_decision_file(
    vault: Path,
    dec_id: str,
    action_type: str,
    safety_level: str = "gated",
    status: str = "pending",
    related_task: str = "",
    extra_body: str = "",
) -> Path:
    filepath = vault / "decisions" / f"{dec_id}_test.md"
    filepath.write_text(
        f"---\nid: \"{dec_id}\"\ntype: decision\nstatus: {status}\n"
        f"created: 2026-02-17T10:00:00Z\nsource: test\n"
        f"safety_level: {safety_level}\nrelated_task: \"{related_task}\"\n"
        f"action_type: {action_type}\ntags: []\n---\n\n"
        f"# {dec_id}\n\n## Summary\nTest decision.\n\n"
        f"## Proposed Action\n- **Type:** {action_type}\n{extra_body}\n",
        encoding="utf-8",
    )
    return filepath


def _write_approval(vault: Path, dec_id: str) -> Path:
    filepath = vault / "approved" / f"APPROVED-{dec_id}.md"
    filepath.write_text("---\napproved: true\n---\n", encoding="utf-8")
    return filepath


def _write_task_file(vault: Path, task_id: str, status: str = "pending") -> Path:
    filepath = vault / "tasks" / f"{task_id}_test.md"
    filepath.write_text(
        f"---\nid: \"{task_id}\"\ntype: task\nstatus: {status}\n"
        f"created: 2026-02-17T10:00:00Z\nsource: test\nsafety_level: auto\n"
        f"source_event: \"\"\ntags: []\n---\n\n# {task_id}\n\n## Description\nTest task.\n",
        encoding="utf-8",
    )
    return filepath


# ---------------------------------------------------------------------------
# TestPlannerAgent
# ---------------------------------------------------------------------------

class TestPlannerAgent:

    def test_pending_inbox_creates_task_and_decision(self, vault, safety_rules, no_op_mcp):
        """A pending inbox event should produce one task and one decision."""
        _write_inbox_event(vault, "EVT-001", "Please summarize the Q1 report.")
        state = read_vault_state(vault)

        agent = PlannerAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        assert result.agent_name == "planner"
        assert result.status == "completed"
        assert result.tasks_processed == 1
        tasks = list((vault / "tasks").glob("*.md"))
        decisions = list((vault / "decisions").glob("*.md"))
        assert len(tasks) == 1
        assert len(decisions) == 1

    def test_no_events_returns_skipped(self, vault, safety_rules, no_op_mcp):
        """No pending events → status='skipped', 0 tasks."""
        state = read_vault_state(vault)
        agent = PlannerAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        assert result.status == "skipped"
        assert result.tasks_processed == 0

    def test_urgent_keyword_yields_high_priority(self, vault, safety_rules, no_op_mcp):
        """Event body containing 'urgent' → decision tagged with 'high' priority."""
        _write_inbox_event(vault, "EVT-002", "URGENT: invoice needs payment today.")
        state = read_vault_state(vault)

        agent = PlannerAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        assert result.status == "completed"
        # The decision file should have "high" in its tags or body
        dec_files = list((vault / "decisions").glob("*.md"))
        assert len(dec_files) == 1
        content = dec_files[0].read_text(encoding="utf-8")
        assert "high" in content

    def test_already_processed_event_is_skipped(self, vault, safety_rules, no_op_mcp):
        """An event already linked to a task should not create a duplicate task."""
        # Pre-create a task that references EVT-003
        _write_inbox_event(vault, "EVT-003", "Follow up on project status.")
        _write_task_file(vault, "TASK-001")
        # Patch the task to reference EVT-003
        task_path = vault / "tasks" / "TASK-001_test.md"
        content = task_path.read_text(encoding="utf-8")
        task_path.write_text(
            content.replace('source_event: ""', 'source_event: "EVT-003"'),
            encoding="utf-8",
        )
        state = read_vault_state(vault)

        agent = PlannerAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        # Should skip the event because TASK-001 already has source_event=EVT-003
        assert result.tasks_processed == 0
        tasks = list((vault / "tasks").glob("*.md"))
        assert len(tasks) == 1  # No new task created


# ---------------------------------------------------------------------------
# TestExecutorAgent
# ---------------------------------------------------------------------------

class TestExecutorAgent:

    def test_auto_decision_executed(self, vault, safety_rules, no_op_mcp):
        """An auto-approved summarize decision should be executed."""
        _write_decision_file(vault, "DEC-001", "summarize", safety_level="auto")
        state = read_vault_state(vault)

        agent = ExecutorAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        assert result.agent_name == "executor"
        assert result.status == "completed"
        assert any("DEC-001" in m for m in result.messages)

    def test_gated_decision_with_approval_executed(self, vault, safety_rules, no_op_mcp):
        """A gated decision with an approval file should be executed via MCP."""
        _write_decision_file(vault, "DEC-002", "send_email", safety_level="gated")
        _write_approval(vault, "DEC-002")
        state = read_vault_state(vault)

        agent = ExecutorAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        assert result.status == "completed"
        assert any("DEC-002" in m for m in result.messages)

    def test_blocked_action_not_executed(self, vault, safety_rules, no_op_mcp):
        """An action in blocked_actions should be skipped with BLOCKED message."""
        _write_decision_file(vault, "DEC-003", "delete_external_file", safety_level="gated")
        # Explicitly approve the decision so it passes the approval gate
        # but is then caught by blocked_actions check
        _write_approval(vault, "DEC-003")
        state = read_vault_state(vault)

        agent = ExecutorAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        assert any("BLOCKED" in m for m in result.messages)

    def test_returns_agent_result_dataclass(self, vault, safety_rules, no_op_mcp):
        """run() must return an AgentResult instance."""
        state = read_vault_state(vault)
        agent = ExecutorAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        assert isinstance(result, AgentResult)
        assert result.agent_name == "executor"
        assert result.elapsed_seconds >= 0.0


# ---------------------------------------------------------------------------
# TestReviewerAgent
# ---------------------------------------------------------------------------

class TestReviewerAgent:

    def test_clean_completed_decision_not_flagged(self, vault, safety_rules, no_op_mcp):
        """A completed decision with no error indicators should stay completed."""
        _write_decision_file(vault, "DEC-001", "summarize", status="completed")
        state = read_vault_state(vault)

        agent = ReviewerAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        assert result.status == "completed"
        assert any("OK DEC-001" in m for m in result.messages)
        # Re-read file — status should still be completed, not flagged
        content = (vault / "decisions" / "DEC-001_test.md").read_text(encoding="utf-8")
        assert "flagged" not in content

    def test_error_indicator_in_body_causes_flag(self, vault, safety_rules, no_op_mcp):
        """A completed decision whose body contains 'error:' should be flagged."""
        filepath = vault / "decisions" / "DEC-002_test.md"
        filepath.write_text(
            "---\nid: \"DEC-002\"\ntype: decision\nstatus: completed\n"
            "created: 2026-02-17T10:00:00Z\nsource: test\n"
            "safety_level: gated\nrelated_task: \"\"\n"
            "action_type: send_email\ntags: []\n---\n\n"
            "# DEC-002\n\n## Summary\nSend email.\n\n"
            "## Result\nerror: MCP connection refused\n",
            encoding="utf-8",
        )
        state = read_vault_state(vault)

        agent = ReviewerAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        assert any("FLAGGED DEC-002" in m for m in result.messages)
        content = filepath.read_text(encoding="utf-8")
        assert "flagged" in content

    def test_all_decisions_resolved_completes_task(self, vault, safety_rules, no_op_mcp):
        """When all decisions for a task are completed, the task should be auto-completed."""
        _write_task_file(vault, "TASK-001")
        # Write a completed decision linked to TASK-001
        filepath = vault / "decisions" / "DEC-001_test.md"
        filepath.write_text(
            "---\nid: \"DEC-001\"\ntype: decision\nstatus: completed\n"
            "created: 2026-02-17T10:00:00Z\nsource: test\n"
            "safety_level: auto\nrelated_task: \"TASK-001\"\n"
            "action_type: summarize\ntags: []\n---\n\n"
            "# DEC-001\n\n## Summary\nSummarize.\n",
            encoding="utf-8",
        )
        state = read_vault_state(vault)

        agent = ReviewerAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        task_content = (vault / "tasks" / "TASK-001_test.md").read_text(encoding="utf-8")
        assert "completed" in task_content

    def test_no_decisions_returns_skipped(self, vault, safety_rules, no_op_mcp):
        """No completed decisions and no active tasks → status='skipped'."""
        state = read_vault_state(vault)
        agent = ReviewerAgent(vault, safety_rules, no_op_mcp)
        result = agent.run(state)

        assert result.status == "skipped"


# ---------------------------------------------------------------------------
# TestMultiAgentCoordinator
# ---------------------------------------------------------------------------

class TestMultiAgentCoordinator:

    def test_full_pipeline_cycle(self, vault, safety_rules, no_op_mcp):
        """Full Planner→Executor→Reviewer cycle should complete without error."""
        _write_inbox_event(vault, "EVT-001", "Summarize the weekly report.")
        ma = MultiAgentOrchestrator(vault, safety_rules, no_op_mcp)
        result = ma.run_cycle()

        assert result["status"] == "completed"
        assert "planner" in result["agents"]
        assert "executor" in result["agents"]
        assert "reviewer" in result["agents"]

    def test_idle_cycle_all_agents_run(self, vault, safety_rules, no_op_mcp):
        """Even with nothing to do, all three agents are invoked."""
        ma = MultiAgentOrchestrator(vault, safety_rules, no_op_mcp)
        result = ma.run_cycle()

        assert result["status"] == "completed"
        assert len(result["agents"]) == 3

    def test_all_three_agent_results_returned(self, vault, safety_rules, no_op_mcp):
        """result['agents'] contains AgentResult for planner, executor, reviewer."""
        _write_inbox_event(vault, "EVT-001", "Analyze Q1.")
        ma = MultiAgentOrchestrator(vault, safety_rules, no_op_mcp)
        result = ma.run_cycle()

        for name in ("planner", "executor", "reviewer"):
            ar = result["agents"][name]
            assert isinstance(ar, AgentResult)
            assert ar.agent_name == name

    def test_elapsed_seconds_tracked(self, vault, safety_rules, no_op_mcp):
        """Cycle elapsed_seconds must be a positive float."""
        ma = MultiAgentOrchestrator(vault, safety_rules, no_op_mcp)
        result = ma.run_cycle()

        assert isinstance(result["elapsed_seconds"], float)
        assert result["elapsed_seconds"] >= 0.0
