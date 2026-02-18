"""End-to-end tests for the Platinum pipeline.

TestPlatinumEndToEnd (4 tests)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

from tools.vault_tools import read_vault_state
from multi_agent import MultiAgentOrchestrator
from health_monitor import HealthMonitor
from scheduler import Scheduler


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def vault(tmp_path):
    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (tmp_path / subdir).mkdir()
    return tmp_path


@pytest.fixture
def safety_rules():
    return {
        "auto_approved_actions": ["summarize", "vault_write", "file_read"],
        "blocked_actions": [],
        "semantic_duplicate_threshold": 0.6,
    }


@pytest.fixture
def no_op_mcp():
    registry = MagicMock()
    registry.call.return_value = {"result": "demo_ok"}
    return registry


def _write_inbox_event(vault: Path, event_id: str, content: str) -> None:
    filepath = vault / "inbox" / f"{event_id}_event.md"
    filepath.write_text(
        f"---\nid: \"{event_id}\"\ntype: inbox_event\nstatus: pending\n"
        f"created: 2026-02-17T10:00:00Z\nsource: test\nsafety_level: auto\ntags: []\n---\n\n"
        f"{content}\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# TestPlatinumEndToEnd
# ---------------------------------------------------------------------------

class TestPlatinumEndToEnd:

    def test_demo_cycle_completes_under_5_seconds(self, vault, safety_rules, no_op_mcp):
        """Full multi-agent cycle must complete in < 5 seconds."""
        _write_inbox_event(vault, "EVT-001", "Analyze Q1 performance.")
        hm = HealthMonitor(vault)
        sched = Scheduler(vault)
        ma = MultiAgentOrchestrator(vault, safety_rules, no_op_mcp,
                                    health_monitor=hm, scheduler=sched)

        start = time.monotonic()
        result = ma.run_cycle()
        elapsed = time.monotonic() - start

        hm.close()
        assert elapsed < 5.0
        assert result["status"] == "completed"

    def test_planner_creates_task_from_inbox(self, vault, safety_rules, no_op_mcp):
        """After a cycle, vault/tasks/ should contain at least one task."""
        _write_inbox_event(vault, "EVT-001", "Summarize the monthly report.")
        ma = MultiAgentOrchestrator(vault, safety_rules, no_op_mcp)
        ma.run_cycle()

        tasks = list((vault / "tasks").glob("*.md"))
        assert len(tasks) >= 1

    def test_health_monitor_records_cycle(self, vault, safety_rules, no_op_mcp):
        """HealthMonitor should record one cycle after run_cycle()."""
        hm = HealthMonitor(vault)
        ma = MultiAgentOrchestrator(vault, safety_rules, no_op_mcp, health_monitor=hm)
        ma.run_cycle()

        hs = hm.get_status()
        hm.close()
        assert hs.cycles_completed == 1
        assert hs.status in ("healthy", "degraded", "critical")

    def test_scheduler_returns_empty_when_no_tasks_due(self, vault, safety_rules, no_op_mcp):
        """With no scheduled tasks, scheduler_messages should be empty."""
        sched = Scheduler(vault)
        ma = MultiAgentOrchestrator(vault, safety_rules, no_op_mcp, scheduler=sched)
        result = ma.run_cycle()

        assert result["scheduler_messages"] == []
