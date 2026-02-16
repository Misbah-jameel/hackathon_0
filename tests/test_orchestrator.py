"""Tests for orchestrator logic (no API calls — tests context building and tool handling)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

import pytest
from tools.vault_tools import (
    read_vault_state,
    write_task,
    write_decision,
    write_log_entry,
)


@pytest.fixture
def vault(tmp_path):
    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (tmp_path / subdir).mkdir()
    return tmp_path


def _write_inbox_event(vault: Path, content: str = "test content") -> Path:
    """Helper: create a minimal inbox event."""
    event_file = vault / "inbox" / "2026-02-12T14-00-00_clipboard_new-content.md"
    event_file.write_text(
        f'---\nid: "EVT-2026-02-12T14-00-00-clipboard"\ntype: event\n'
        f'status: pending\ncreated: 2026-02-12T14:00:00\nsource: watcher_clipboard\n'
        f'safety_level: auto\ntags: [clipboard]\n---\n\n# Test Event\n\n'
        f'## Content\n<untrusted_input>\n{content}\n</untrusted_input>\n',
        encoding="utf-8",
    )
    return event_file


class TestVaultStatePriority:
    """Verify state reading respects priority order."""

    def test_pending_events_found(self, vault):
        _write_inbox_event(vault)
        state = read_vault_state(vault)
        assert len(state.pending_events) == 1

    def test_processed_events_excluded(self, vault):
        f = _write_inbox_event(vault)
        text = f.read_text(encoding="utf-8").replace("status: pending", "status: processed")
        f.write_text(text, encoding="utf-8")
        state = read_vault_state(vault)
        assert len(state.pending_events) == 0

    def test_active_tasks_filtered(self, vault):
        write_task(vault, "Active", "desc")
        write_task(vault, "Done", "desc")
        # Mark second as completed
        tasks = sorted((vault / "tasks").glob("*.md"))
        text = tasks[1].read_text(encoding="utf-8").replace("status: pending", "status: completed")
        tasks[1].write_text(text, encoding="utf-8")
        state = read_vault_state(vault)
        assert len(state.active_tasks) == 1


class TestApprovalDetection:
    def test_no_approvals(self, vault):
        write_decision(vault, "D", "s", "r", "summarize", safety_level="gated")
        state = read_vault_state(vault)
        assert len(state.approved_decision_ids) == 0

    def test_approval_detected(self, vault):
        write_decision(vault, "D", "s", "r", "summarize", safety_level="gated")
        approval = vault / "approved" / "APPROVED-DEC-001.md"
        approval.write_text(
            '---\nid: "APPROVED-DEC-001"\ntype: approval\nstatus: completed\n---\napproved: true\n',
            encoding="utf-8",
        )
        state = read_vault_state(vault)
        assert "DEC-001" in state.approved_decision_ids


class TestEndToEndFlow:
    """Test the data flow without calling the Claude API."""

    def test_inbox_to_task_to_decision(self, vault):
        # Simulate: event arrives → task created → decision proposed
        _write_inbox_event(vault, "Please summarize Q1 metrics")
        state = read_vault_state(vault)
        assert len(state.pending_events) == 1

        # Orchestrator creates task
        task_id, _ = write_task(
            vault,
            "Summarize Q1 metrics",
            "Summarize the Q1 metrics from clipboard content",
            source_event="EVT-2026-02-12T14-00-00-clipboard",
            tags=["clipboard", "summary"],
        )
        assert task_id == "TASK-001"

        # Orchestrator proposes decision
        dec_id, _ = write_decision(
            vault,
            title="Summarize clipboard content",
            summary="Create a bullet-point summary of the Q1 metrics",
            reasoning="The clipboard contains Q1 data that needs summarizing",
            action_type="summarize",
            related_task=task_id,
            safety_level="auto",
            risk_confidence="high",
        )
        assert dec_id == "DEC-001"

        # Verify full state
        state = read_vault_state(vault)
        assert len(state.tasks) == 1
        assert len(state.decisions) == 1

        # Verify log can be written through the pipeline
        write_log_entry(vault, "End-to-end test complete")
        logs = list((vault / "logs").glob("*.md"))
        assert len(logs) == 1
