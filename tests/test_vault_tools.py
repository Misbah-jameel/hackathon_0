"""Tests for orchestrator.tools.vault_tools."""

import sys
from pathlib import Path

# Ensure imports work from project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

import pytest
from tools.vault_tools import (
    parse_vault_file,
    read_vault_state,
    write_task,
    write_decision,
    write_log_entry,
    update_frontmatter_status,
    slugify,
    next_task_id,
    next_decision_id,
)


@pytest.fixture
def vault(tmp_path):
    """Create a temporary vault structure."""
    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (tmp_path / subdir).mkdir()
    return tmp_path


class TestSlugify:
    def test_basic(self):
        assert slugify("Hello World") == "hello-world"

    def test_special_chars(self):
        assert slugify("Send email to boss!") == "send-email-to-boss"

    def test_truncation(self):
        long = "a" * 100
        assert len(slugify(long)) <= 50


class TestParseVaultFile:
    def test_with_frontmatter(self, tmp_path):
        f = tmp_path / "test.md"
        f.write_text('---\nid: "T-1"\nstatus: pending\n---\n\n# Hello\n', encoding="utf-8")
        vf = parse_vault_file(f)
        assert vf is not None
        assert vf.id == "T-1"
        assert vf.status == "pending"
        assert "Hello" in vf.body

    def test_without_frontmatter(self, tmp_path):
        f = tmp_path / "plain.md"
        f.write_text("# Just a title\n\nBody text.\n", encoding="utf-8")
        vf = parse_vault_file(f)
        assert vf is not None
        assert vf.frontmatter == {}

    def test_nonexistent_file(self, tmp_path):
        vf = parse_vault_file(tmp_path / "nope.md")
        assert vf is None


class TestIdGeneration:
    def test_first_task_id(self, vault):
        assert next_task_id(vault) == "TASK-001"

    def test_increments(self, vault):
        write_task(vault, "First task", "desc")
        assert next_task_id(vault) == "TASK-002"

    def test_first_decision_id(self, vault):
        assert next_decision_id(vault) == "DEC-001"


class TestWriteTask:
    def test_creates_file(self, vault):
        task_id, path = write_task(vault, "Test task", "Do the thing", tags=["test"])
        assert task_id == "TASK-001"
        assert path.exists()
        content = path.read_text(encoding="utf-8")
        assert 'id: "TASK-001"' in content
        assert "status: pending" in content
        assert "Do the thing" in content


class TestWriteDecision:
    def test_creates_file(self, vault):
        dec_id, path = write_decision(
            vault,
            title="Send report",
            summary="Send the Q1 report",
            reasoning="Manager requested it",
            action_type="send_email",
            safety_level="gated",
        )
        assert dec_id == "DEC-001"
        assert path.exists()
        content = path.read_text(encoding="utf-8")
        assert "safety_level: gated" in content
        assert "Manager requested it" in content


class TestWriteLogEntry:
    def test_creates_log_file(self, vault):
        write_log_entry(vault, "Test log message")
        logs = list((vault / "logs").glob("*.md"))
        assert len(logs) == 1
        content = logs[0].read_text(encoding="utf-8")
        assert "Test log message" in content
        assert "**INFO**" in content

    def test_appends(self, vault):
        write_log_entry(vault, "First")
        write_log_entry(vault, "Second", level="warning")
        logs = list((vault / "logs").glob("*.md"))
        content = logs[0].read_text(encoding="utf-8")
        assert "First" in content
        assert "Second" in content
        assert "**WARN**" in content


class TestUpdateFrontmatterStatus:
    def test_updates_status(self, vault):
        _, path = write_task(vault, "Task", "desc")
        update_frontmatter_status(path, "completed", "Done!")
        content = path.read_text(encoding="utf-8")
        assert "status: completed" in content
        assert "Done!" in content


class TestReadVaultState:
    def test_reads_empty_vault(self, vault):
        state = read_vault_state(vault)
        assert state.inbox_events == []
        assert state.tasks == []

    def test_reads_tasks(self, vault):
        write_task(vault, "Task A", "do A")
        write_task(vault, "Task B", "do B")
        state = read_vault_state(vault)
        assert len(state.tasks) == 2

    def test_pending_filter(self, vault):
        _, path = write_task(vault, "Task", "desc")
        state = read_vault_state(vault)
        assert len(state.active_tasks) == 1
        update_frontmatter_status(path, "completed")
        state = read_vault_state(vault)
        assert len(state.active_tasks) == 0

    def test_approved_decision_ids(self, vault):
        write_decision(vault, "Dec", "s", "r", "summarize", safety_level="gated")
        # Create approval file
        approval = vault / "approved" / "APPROVED-DEC-001.md"
        approval.write_text(
            '---\nid: "APPROVED-DEC-001"\ntype: approval\nstatus: completed\n---\napproved: true\n',
            encoding="utf-8",
        )
        state = read_vault_state(vault)
        assert "DEC-001" in state.approved_decision_ids
