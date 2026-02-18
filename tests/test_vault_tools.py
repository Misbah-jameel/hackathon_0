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
    append_memory,
    search_memory,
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


class TestAppendMemory:
    def test_appends_fact_with_source(self, vault):
        result = append_memory(vault, "facts", "Weekly standup every Monday 9 AM", source="EVT-001")
        assert "Saved to memory/facts" in result
        content = (vault / "memory" / "facts.md").read_text(encoding="utf-8")
        assert "Weekly standup every Monday 9 AM" in content
        assert "*(source: EVT-001)*" in content

    def test_appends_contact_without_source(self, vault):
        result = append_memory(vault, "contacts", "Alice Chen (alice@example.com) — manager")
        assert "Saved to memory/contacts" in result
        content = (vault / "memory" / "contacts.md").read_text(encoding="utf-8")
        assert "Alice Chen" in content
        assert "*(source:" not in content

    def test_appends_preference(self, vault):
        append_memory(vault, "preferences", "Boss prefers short summaries")
        content = (vault / "memory" / "preferences.md").read_text(encoding="utf-8")
        assert "Boss prefers short summaries" in content
        assert "memory-preferences" in content

    def test_invalid_category_raises(self, vault):
        with pytest.raises(ValueError, match="Invalid memory category"):
            append_memory(vault, "secrets", "should fail")

    def test_multiple_appends_preserved(self, vault):
        append_memory(vault, "facts", "Fact one")
        append_memory(vault, "facts", "Fact two")
        append_memory(vault, "facts", "Fact three")
        content = (vault / "memory" / "facts.md").read_text(encoding="utf-8")
        assert "Fact one" in content
        assert "Fact two" in content
        assert "Fact three" in content


class TestMemoryDuplicateDetection:
    def test_duplicate_exact_match(self, vault):
        append_memory(vault, "facts", "Weekly standup every Monday at 9 AM")
        result = append_memory(vault, "facts", "Weekly standup every Monday at 9 AM")
        assert "Already known" in result
        content = (vault / "memory" / "facts.md").read_text(encoding="utf-8")
        assert content.count("Weekly standup every Monday at 9 AM") == 1

    def test_duplicate_case_insensitive(self, vault):
        append_memory(vault, "facts", "Boss prefers short email summaries")
        result = append_memory(vault, "facts", "boss prefers short email summaries")
        assert "Already known" in result

    def test_duplicate_with_different_source(self, vault):
        append_memory(vault, "contacts", "Alice Chen (alice@example.com) — manager", source="EVT-001")
        result = append_memory(vault, "contacts", "Alice Chen (alice@example.com) — manager", source="EVT-005")
        assert "Already known" in result

    def test_similar_but_different_preserved(self, vault):
        append_memory(vault, "facts", "Weekly standup every Monday at 9 AM")
        result = append_memory(vault, "facts", "Monthly review on the first Friday at 2 PM")
        assert "Saved to memory/facts" in result
        content = (vault / "memory" / "facts.md").read_text(encoding="utf-8")
        assert "Weekly standup" in content
        assert "Monthly review" in content

    def test_short_content_bypasses_dedup(self, vault):
        append_memory(vault, "facts", "Short note")
        result = append_memory(vault, "facts", "Short note")
        assert "Saved to memory/facts" in result


class TestSearchMemory:
    def test_finds_matching_entry(self, vault):
        append_memory(vault, "contacts", "Alice Chen (alice@example.com) — manager")
        append_memory(vault, "contacts", "Bob Smith (bob@corp.com) — engineer")
        results = search_memory(vault, "contacts", "alice")
        assert len(results) == 1
        assert "Alice Chen" in results[0]

    def test_case_insensitive(self, vault):
        append_memory(vault, "facts", "Weekly standup every Monday at 9 AM")
        results = search_memory(vault, "facts", "STANDUP")
        assert len(results) == 1

    def test_no_match_returns_empty(self, vault):
        append_memory(vault, "facts", "Weekly standup every Monday at 9 AM")
        results = search_memory(vault, "facts", "friday")
        assert results == []

    def test_respects_max_results(self, vault):
        for i in range(10):
            append_memory(vault, "facts", f"Fact number {i} about meetings")
        results = search_memory(vault, "facts", "meetings", max_results=3)
        assert len(results) == 3

    def test_invalid_category_returns_empty(self, vault):
        results = search_memory(vault, "invalid", "anything")
        assert results == []

    def test_missing_file_returns_empty(self, vault):
        results = search_memory(vault, "contacts", "nobody")
        assert results == []
