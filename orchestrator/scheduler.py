"""Scheduler — triggers recurring/timed vault tasks.

State file: vault/.scheduler_state.json (hidden, not a vault markdown file).
No external dependencies — stdlib only.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tools.vault_tools import parse_vault_file, write_log_entry


@dataclass
class ScheduledTask:
    """A vault task with a `schedule:` frontmatter field."""

    task_id: str
    title: str
    schedule: str           # "hourly" | "daily" | "weekly" | "cron:HH:MM"
    next_run: datetime
    path: Path


_INTERVALS: dict[str, timedelta] = {
    "hourly": timedelta(hours=1),
    "daily": timedelta(hours=24),
    "weekly": timedelta(days=7),
}

_CRON_RE = re.compile(r"^cron:(\d{1,2}):(\d{2})$")


def _compute_next_run(schedule: str, last_run: datetime | None) -> datetime:
    """Compute next_run from schedule string and last_run timestamp."""
    now = datetime.now(timezone.utc)
    base = last_run if last_run is not None else now

    if schedule in _INTERVALS:
        candidate = base + _INTERVALS[schedule]
        return candidate

    m = _CRON_RE.match(schedule)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate

    # Unknown schedule — default to 24h
    return base + timedelta(hours=24)


class Scheduler:
    """Scans vault/tasks/ for tasks with `schedule:` frontmatter and triggers them."""

    def __init__(self, vault_path: Path) -> None:
        self.vault_path = vault_path
        self._state_file = vault_path / ".scheduler_state.json"

    # -- State file helpers ---------------------------------------------------

    def _load_state(self) -> dict:
        """Load scheduler state from JSON file."""
        if self._state_file.exists():
            try:
                return json.loads(self._state_file.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
        return {}

    def _save_state(self, state: dict) -> None:
        self._state_file.write_text(
            json.dumps(state, default=str, indent=2), encoding="utf-8"
        )

    # -- Main API -------------------------------------------------------------

    def load_scheduled_tasks(self) -> list[ScheduledTask]:
        """Scan vault/tasks/*.md for tasks with a `schedule:` field."""
        tasks_dir = self.vault_path / "tasks"
        if not tasks_dir.exists():
            return []

        state = self._load_state()
        scheduled: list[ScheduledTask] = []

        for md_file in sorted(tasks_dir.glob("*.md")):
            vf = parse_vault_file(md_file)
            if vf is None:
                continue
            schedule = vf.frontmatter.get("schedule", "")
            if not schedule:
                continue

            task_id = vf.id or md_file.stem
            title = vf.frontmatter.get("title", task_id)
            if not title:
                # Derive from first heading
                for line in vf.body.splitlines():
                    line = line.strip()
                    if line.startswith("# "):
                        title = line.lstrip("# ").strip()
                        break
                if not title:
                    title = task_id

            # Compute next_run from last_run stored in state file
            last_run_str = state.get(task_id, {}).get("last_run")
            last_run: datetime | None = None
            if last_run_str:
                try:
                    last_run = datetime.fromisoformat(last_run_str)
                except ValueError:
                    pass

            next_run = _compute_next_run(schedule, last_run)
            scheduled.append(
                ScheduledTask(
                    task_id=task_id,
                    title=title,
                    schedule=schedule,
                    next_run=next_run,
                    path=md_file,
                )
            )

        return scheduled

    def get_due_tasks(self) -> list[ScheduledTask]:
        """Return tasks whose next_run is in the past."""
        now = datetime.now(timezone.utc)
        return [t for t in self.load_scheduled_tasks() if t.next_run <= now]

    def trigger_task(self, task: ScheduledTask) -> str:
        """Write an inbox event for the task and record last_run."""
        now = datetime.now(timezone.utc)
        timestamp = now.strftime("%Y-%m-%dT%H-%M-%S")

        inbox_dir = self.vault_path / "inbox"
        inbox_dir.mkdir(parents=True, exist_ok=True)

        filename = f"{timestamp}_scheduled_{task.task_id}.md"
        filepath = inbox_dir / filename

        content = f"""---
id: "SCHED-{task.task_id}-{timestamp}"
type: inbox_event
status: pending
created: {now.isoformat()}
source: scheduler
safety_level: auto
tags: [scheduled, {task.task_id}]
---

# Scheduled trigger: {task.title}

This event was auto-created by the Scheduler for task `{task.task_id}`.
Schedule: `{task.schedule}`
"""
        filepath.write_text(content, encoding="utf-8")

        # Update state file
        state = self._load_state()
        state.setdefault(task.task_id, {})["last_run"] = now.isoformat()
        self._save_state(state)

        write_log_entry(
            self.vault_path,
            f"SCHEDULER: triggered {task.task_id} ({task.schedule}) → {filename}",
        )
        return f"Triggered {task.task_id}: {task.title}"

    def check_and_trigger(self) -> list[str]:
        """Trigger all due tasks. Returns list of trigger messages."""
        due = self.get_due_tasks()
        messages: list[str] = []
        for task in due:
            msg = self.trigger_task(task)
            messages.append(msg)
        return messages
