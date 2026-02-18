"""Tests for the Platinum-tier HealthMonitor.

TestHealthMonitorRecording  (4 tests)
TestHealthThresholds        (4 tests)
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

from health_monitor import HealthMonitor, HealthStatus
from agents.base_agent import AgentResult


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def vault(tmp_path):
    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (tmp_path / subdir).mkdir()
    return tmp_path


@pytest.fixture
def monitor(vault):
    hm = HealthMonitor(vault)
    yield hm
    hm.close()


def _make_agent_result(name: str, status: str = "completed") -> AgentResult:
    return AgentResult(
        agent_name=name,
        status=status,
        messages=[],
        elapsed_seconds=0.05,
        tasks_processed=1,
        decisions_executed=1,
    )


# ---------------------------------------------------------------------------
# TestHealthMonitorRecording
# ---------------------------------------------------------------------------

class TestHealthMonitorRecording:

    def test_record_cycle_stores_row(self, monitor):
        """record_cycle() should persist a row readable via get_status()."""
        monitor.record_cycle("CYC-001", {
            "elapsed_seconds": 0.5,
            "decisions_executed": 2,
            "decisions_blocked": 0,
            "status": "completed",
        })
        hs = monitor.get_status()
        assert hs.cycles_completed == 1

    def test_get_status_healthy(self, monitor):
        """Zero errors and zero blocked → status='healthy'."""
        monitor.record_cycle("CYC-001", {
            "elapsed_seconds": 0.3,
            "decisions_executed": 1,
            "decisions_blocked": 0,
            "status": "completed",
        })
        hs = monitor.get_status()
        assert hs.status == "healthy"
        assert isinstance(hs, HealthStatus)

    def test_get_status_degraded_on_high_error_rate(self, monitor):
        """One completed + one error cycle → error_rate=50% → critical or degraded."""
        monitor.record_cycle("CYC-001", {"elapsed_seconds": 0.1, "decisions_executed": 1,
                                          "decisions_blocked": 0, "status": "completed"})
        monitor.record_cycle("CYC-002", {"elapsed_seconds": 0.1, "decisions_executed": 0,
                                          "decisions_blocked": 0, "status": "error"})
        hs = monitor.get_status()
        # 1 error / 2 total = 50% → critical
        assert hs.status in ("degraded", "critical")
        assert hs.error_rate_pct >= 20.0

    def test_record_agent_run_stores_row(self, monitor):
        """record_agent_run() should not raise and agent name should be trackable."""
        ar = _make_agent_result("planner")
        monitor.record_cycle("CYC-001", {"elapsed_seconds": 0.1, "decisions_executed": 0,
                                          "decisions_blocked": 0, "status": "completed"})
        monitor.record_agent_run("CYC-001", ar)

        conn = monitor._get_conn()
        row = conn.execute(
            "SELECT * FROM agent_runs WHERE agent_name = 'planner'"
        ).fetchone()
        assert row is not None
        assert row["cycle_id"] == "CYC-001"


# ---------------------------------------------------------------------------
# TestHealthThresholds
# ---------------------------------------------------------------------------

class TestHealthThresholds:

    def test_no_alerts_when_healthy(self, monitor):
        """No cycles → no threshold alerts."""
        alerts = monitor.check_thresholds()
        assert isinstance(alerts, list)
        assert len(alerts) == 0

    def test_alert_on_high_blocked_count(self, monitor):
        """If total blocked decisions >= 5, at least one alert is returned."""
        # Record 5 cycles each with 1 blocked decision (total=5)
        for i in range(5):
            monitor.record_cycle(f"CYC-{i:03d}", {
                "elapsed_seconds": 0.1,
                "decisions_executed": 0,
                "decisions_blocked": 1,
                "status": "completed",
            })
        alerts = monitor.check_thresholds()
        assert len(alerts) >= 1
        assert any("blocked" in a.lower() for a in alerts)

    def test_write_health_report_creates_log_entry(self, monitor, vault):
        """write_health_report() should create/append to today's log file."""
        monitor.record_cycle("CYC-001", {"elapsed_seconds": 0.2, "decisions_executed": 1,
                                          "decisions_blocked": 0, "status": "completed"})
        monitor.write_health_report()

        log_files = list((vault / "logs").glob("*.md"))
        assert len(log_files) == 1
        content = log_files[0].read_text(encoding="utf-8")
        assert "HEALTH REPORT" in content

    def test_multiple_cycles_tracked(self, monitor):
        """Recording 3 cycles → cycles_completed == 3."""
        for i in range(3):
            monitor.record_cycle(f"CYC-{i:03d}", {
                "elapsed_seconds": 0.1 * i,
                "decisions_executed": i,
                "decisions_blocked": 0,
                "status": "completed",
            })
        hs = monitor.get_status()
        assert hs.cycles_completed == 3
