"""HealthMonitor — SQLite-backed cycle metrics and agent run tracking.

Database: vault/.analytics.db (shared with MemoryStore).
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tools.vault_tools import write_log_entry


@dataclass
class HealthStatus:
    """Snapshot of system health derived from recent cycle metrics."""

    status: str               # "healthy" | "degraded" | "critical"
    uptime_seconds: float
    cycles_completed: int
    last_cycle_elapsed: float
    error_rate_pct: float
    blocked_decision_count: int
    alerts: list[str] = field(default_factory=list)


# Thresholds
_DEGRADED_ERROR_RATE = 20.0
_CRITICAL_ERROR_RATE = 50.0
_DEGRADED_BLOCKED = 5
_CRITICAL_BLOCKED = 10


class HealthMonitor:
    """Records per-cycle and per-agent metrics in SQLite; exposes health status."""

    def __init__(self, vault_path: Path) -> None:
        self.vault_path = vault_path
        self._db_path = vault_path / ".analytics.db"
        self._start_time = time.monotonic()
        self._conn: sqlite3.Connection | None = None
        self._init_db()

    # -- DB setup -------------------------------------------------------------

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self._db_path))
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def _init_db(self) -> None:
        conn = self._get_conn()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS cycle_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cycle_id TEXT NOT NULL,
                started_at TEXT NOT NULL,
                elapsed_seconds REAL NOT NULL DEFAULT 0.0,
                decisions_executed INTEGER NOT NULL DEFAULT 0,
                decisions_blocked INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'completed'
            );

            CREATE TABLE IF NOT EXISTS agent_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cycle_id TEXT NOT NULL,
                agent_name TEXT NOT NULL,
                elapsed_seconds REAL NOT NULL DEFAULT 0.0,
                tasks_processed INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'completed'
            );
        """)
        conn.commit()

    # -- Recording ------------------------------------------------------------

    def record_cycle(self, cycle_id: str, result: dict) -> None:
        """Insert a row into cycle_metrics."""
        conn = self._get_conn()
        conn.execute(
            """
            INSERT INTO cycle_metrics
                (cycle_id, started_at, elapsed_seconds, decisions_executed,
                 decisions_blocked, status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                cycle_id,
                datetime.now(timezone.utc).isoformat(),
                float(result.get("elapsed_seconds", 0.0)),
                int(result.get("decisions_executed", 0)),
                int(result.get("decisions_blocked", 0)),
                str(result.get("status", "completed")),
            ),
        )
        conn.commit()

    def record_agent_run(self, cycle_id: str, result) -> None:
        """Insert a row into agent_runs from an AgentResult."""
        conn = self._get_conn()
        conn.execute(
            """
            INSERT INTO agent_runs
                (cycle_id, agent_name, elapsed_seconds, tasks_processed, status)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                cycle_id,
                str(result.agent_name),
                float(result.elapsed_seconds),
                int(getattr(result, "tasks_processed", 0)),
                str(result.status),
            ),
        )
        conn.commit()

    # -- Status ---------------------------------------------------------------

    def get_status(self) -> HealthStatus:
        """Compute current health status from stored metrics."""
        conn = self._get_conn()

        row = conn.execute(
            "SELECT COUNT(*) as cnt FROM cycle_metrics"
        ).fetchone()
        total_cycles = row["cnt"] if row else 0

        # Last cycle elapsed
        last_row = conn.execute(
            "SELECT elapsed_seconds, decisions_blocked FROM cycle_metrics "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
        last_elapsed = float(last_row["elapsed_seconds"]) if last_row else 0.0
        last_blocked = int(last_row["decisions_blocked"]) if last_row else 0

        # Error rate: pct of cycles where status == "error"
        err_row = conn.execute(
            "SELECT COUNT(*) as cnt FROM cycle_metrics WHERE status = 'error'"
        ).fetchone()
        error_cycles = err_row["cnt"] if err_row else 0
        error_rate = (error_cycles / total_cycles * 100.0) if total_cycles > 0 else 0.0

        # Total blocked decisions across all cycles
        blocked_row = conn.execute(
            "SELECT COALESCE(SUM(decisions_blocked), 0) as total "
            "FROM cycle_metrics"
        ).fetchone()
        total_blocked = int(blocked_row["total"]) if blocked_row else 0

        alerts = self.check_thresholds()

        # Determine status
        if error_rate >= _CRITICAL_ERROR_RATE or total_blocked >= _CRITICAL_BLOCKED:
            status = "critical"
        elif error_rate >= _DEGRADED_ERROR_RATE or total_blocked >= _DEGRADED_BLOCKED:
            status = "degraded"
        else:
            status = "healthy"

        return HealthStatus(
            status=status,
            uptime_seconds=time.monotonic() - self._start_time,
            cycles_completed=total_cycles,
            last_cycle_elapsed=last_elapsed,
            error_rate_pct=error_rate,
            blocked_decision_count=total_blocked,
            alerts=alerts,
        )

    def check_thresholds(self) -> list[str]:
        """Return list of alert strings for threshold violations."""
        conn = self._get_conn()
        alerts: list[str] = []

        err_row = conn.execute(
            "SELECT COUNT(*) as cnt FROM cycle_metrics WHERE status = 'error'"
        ).fetchone()
        total_row = conn.execute(
            "SELECT COUNT(*) as cnt FROM cycle_metrics"
        ).fetchone()
        error_cycles = err_row["cnt"] if err_row else 0
        total_cycles = total_row["cnt"] if total_row else 0
        error_rate = (error_cycles / total_cycles * 100.0) if total_cycles > 0 else 0.0

        blocked_row = conn.execute(
            "SELECT COALESCE(SUM(decisions_blocked), 0) as total FROM cycle_metrics"
        ).fetchone()
        total_blocked = int(blocked_row["total"]) if blocked_row else 0

        if error_rate >= _CRITICAL_ERROR_RATE:
            alerts.append(f"CRITICAL: error rate {error_rate:.1f}% >= {_CRITICAL_ERROR_RATE}%")
        elif error_rate >= _DEGRADED_ERROR_RATE:
            alerts.append(f"WARN: error rate {error_rate:.1f}% >= {_DEGRADED_ERROR_RATE}%")

        if total_blocked >= _CRITICAL_BLOCKED:
            alerts.append(f"CRITICAL: {total_blocked} blocked decisions >= {_CRITICAL_BLOCKED}")
        elif total_blocked >= _DEGRADED_BLOCKED:
            alerts.append(f"WARN: {total_blocked} blocked decisions >= {_DEGRADED_BLOCKED}")

        return alerts

    def write_health_report(self) -> None:
        """Write a health status snapshot to vault/logs/."""
        hs = self.get_status()
        alerts_str = "; ".join(hs.alerts) if hs.alerts else "none"
        msg = (
            f"HEALTH REPORT: status={hs.status} | "
            f"cycles={hs.cycles_completed} | "
            f"error_rate={hs.error_rate_pct:.1f}% | "
            f"blocked={hs.blocked_decision_count} | "
            f"uptime={hs.uptime_seconds:.1f}s | "
            f"alerts={alerts_str}"
        )
        write_log_entry(self.vault_path, msg, level="info")

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
