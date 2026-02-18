"""Tests for the Platinum-tier Scheduler.

TestScheduledTaskLoading  (4 tests)
TestDueTasks              (4 tests)
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

from scheduler import Scheduler, ScheduledTask, _compute_next_run


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def vault(tmp_path):
    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (tmp_path / subdir).mkdir()
    return tmp_path


def _write_task(vault: Path, task_id: str, schedule: str | None = None) -> Path:
    sched_line = f"schedule: {schedule}\n" if schedule else ""
    filepath = vault / "tasks" / f"{task_id}_task.md"
    filepath.write_text(
        f"---\nid: \"{task_id}\"\ntype: task\nstatus: pending\n"
        f"created: 2026-02-17T10:00:00Z\nsource: test\nsafety_level: auto\n"
        f"title: {task_id} Task\n"
        f"source_event: \"\"\ntags: []\n{sched_line}---\n\n"
        f"# {task_id} Task\n\n## Description\nScheduled task.\n",
        encoding="utf-8",
    )
    return filepath


# ---------------------------------------------------------------------------
# TestScheduledTaskLoading
# ---------------------------------------------------------------------------

class TestScheduledTaskLoading:

    def test_daily_task_loaded(self, vault):
        """A task with schedule: daily should appear in load_scheduled_tasks()."""
        _write_task(vault, "TASK-001", schedule="daily")
        scheduler = Scheduler(vault)
        tasks = scheduler.load_scheduled_tasks()

        assert len(tasks) == 1
        assert tasks[0].task_id == "TASK-001"
        assert tasks[0].schedule == "daily"

    def test_task_without_schedule_excluded(self, vault):
        """A task with no `schedule:` field must not appear."""
        _write_task(vault, "TASK-002", schedule=None)
        scheduler = Scheduler(vault)
        tasks = scheduler.load_scheduled_tasks()

        assert len(tasks) == 0

    def test_weekly_task_loaded(self, vault):
        """A task with schedule: weekly should appear."""
        _write_task(vault, "TASK-003", schedule="weekly")
        scheduler = Scheduler(vault)
        tasks = scheduler.load_scheduled_tasks()

        assert len(tasks) == 1
        assert tasks[0].schedule == "weekly"

    def test_next_run_computed_correctly_for_cron(self, vault):
        """A cron:23:59 schedule should produce next_run at 23:59 UTC today or tomorrow."""
        _write_task(vault, "TASK-004", schedule="cron:23:59")
        scheduler = Scheduler(vault)
        tasks = scheduler.load_scheduled_tasks()

        assert len(tasks) == 1
        t = tasks[0]
        assert t.next_run.hour == 23
        assert t.next_run.minute == 59


# ---------------------------------------------------------------------------
# TestDueTasks
# ---------------------------------------------------------------------------

class TestDueTasks:

    def test_past_due_task_returned(self, vault):
        """A task whose next_run is in the past should appear in get_due_tasks()."""
        _write_task(vault, "TASK-001", schedule="daily")
        scheduler = Scheduler(vault)

        # Force last_run to 2 days ago so next_run (last_run+24h) is in the past
        two_days_ago = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        state_file = vault / ".scheduler_state.json"
        state_file.write_text(
            json.dumps({"TASK-001": {"last_run": two_days_ago}}),
            encoding="utf-8",
        )

        due = scheduler.get_due_tasks()
        assert len(due) == 1
        assert due[0].task_id == "TASK-001"

    def test_future_task_not_returned(self, vault):
        """A task with next_run in the future should NOT be in get_due_tasks()."""
        _write_task(vault, "TASK-002", schedule="daily")
        scheduler = Scheduler(vault)

        # Set last_run to now so next_run = now + 24h (future)
        state_file = vault / ".scheduler_state.json"
        state_file.write_text(
            json.dumps({"TASK-002": {"last_run": datetime.now(timezone.utc).isoformat()}}),
            encoding="utf-8",
        )

        due = scheduler.get_due_tasks()
        assert len(due) == 0

    def test_trigger_writes_inbox_event(self, vault):
        """trigger_task() should create a file in vault/inbox/."""
        _write_task(vault, "TASK-001", schedule="daily")
        scheduler = Scheduler(vault)
        tasks = scheduler.load_scheduled_tasks()
        assert len(tasks) == 1

        msg = scheduler.trigger_task(tasks[0])

        inbox_files = list((vault / "inbox").glob("*.md"))
        assert len(inbox_files) == 1
        assert "TASK-001" in inbox_files[0].name
        assert "Triggered TASK-001" in msg

    def test_state_file_updated_after_trigger(self, vault):
        """After trigger_task(), .scheduler_state.json should record last_run."""
        _write_task(vault, "TASK-001", schedule="hourly")
        scheduler = Scheduler(vault)
        tasks = scheduler.load_scheduled_tasks()

        scheduler.trigger_task(tasks[0])

        state = json.loads((vault / ".scheduler_state.json").read_text(encoding="utf-8"))
        assert "TASK-001" in state
        assert "last_run" in state["TASK-001"]
