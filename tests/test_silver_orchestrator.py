"""Tests for Silver-tier orchestrator features.

Covers:
- _extract_action_details() parsing from frontmatter and body
- _execute_approved_decisions() happy path (MCP call succeeds)
- _execute_approved_decisions() failure path (MCP error, logging)
- _execute_approved_decisions() blocked actions
- _execute_approved_decisions() non-MCP action fallback
- No duplicate execution (completed decisions are skipped)
- Exception resilience (orchestrator loop doesn't crash)

All MCP calls are mocked. No real emails or calendar events.
"""

import json
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

import pytest
from tools.vault_tools import (
    VaultFile,
    VaultState,
    read_vault_state,
    write_decision,
    write_log_entry,
    parse_vault_file,
    append_memory,
    update_frontmatter_status,
    generate_vault_insights,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def vault(tmp_path):
    """Create a minimal vault directory structure."""
    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (tmp_path / subdir).mkdir()
    # Create minimal config for safety rules
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "safety_rules.yaml").write_text(
        "default_safety_level: gated\n"
        "auto_approved_actions:\n  - summarize\n  - vault_write\n"
        "gated_actions:\n  - send_email\n  - create_calendar_event\n"
        "blocked_actions:\n  - delete_external_file\n  - system_command\n",
        encoding="utf-8",
    )
    # Create minimal MCP servers config
    (config_dir / "mcp_servers.json").write_text(json.dumps({
        "servers": [
            {"name": "email", "command": "python", "args": ["actions/mcp_email/server.py"], "safety_level": "gated"},
            {"name": "calendar", "command": "python", "args": ["actions/mcp_calendar/server.py"], "safety_level": "gated"},
        ]
    }), encoding="utf-8")
    return tmp_path


def _create_orchestrator(vault_path: Path):
    """Create an Orchestrator with mocked LLM provider."""
    # We need to set up the directory so the Orchestrator can find config
    # The vault is at vault_path, config at vault_path.parent / "config"
    # But our fixture puts config inside vault_path / "config"
    # So we create a wrapper dir
    wrapper = vault_path.parent
    config_src = vault_path / "config"

    # Import here to avoid provider initialization issues
    from mcp_client import MCPRegistry

    class FakeOrchestrator:
        """Minimal orchestrator for testing without LLM provider."""
        ACTION_MCP_MAP = {
            "send_email": ("email", "send_email"),
            "create_calendar_event": ("calendar", "create_calendar_event"),
        }

        def __init__(self):
            self.vault_path = vault_path
            self.safety_rules = {
                "blocked_actions": ["delete_external_file", "system_command"],
                "auto_approved_actions": ["summarize", "vault_write"],
                "semantic_duplicate_threshold": 0.6,
            }
            self.mcp_registry = MCPRegistry(
                config_path=config_src / "mcp_servers.json",
                project_root=wrapper,
            )

        def _extract_action_details(self, decision):
            # Import the real method
            import types
            from main import Orchestrator
            return Orchestrator._extract_action_details(self, decision)

        def _get_memory_context(self, action_type, action_details, state):
            from main import Orchestrator
            return Orchestrator._get_memory_context(self, action_type, action_details, state)

        def _check_repeated_failures(self, state):
            from main import Orchestrator
            return Orchestrator._check_repeated_failures(self, state)

        def _log_insights(self, state):
            from main import Orchestrator
            return Orchestrator._log_insights(self, state)

        def _is_duplicate_decision(self, decision, state):
            from main import Orchestrator
            return Orchestrator._is_duplicate_decision(self, decision, state)

        def _is_auto_approved(self, decision):
            from main import Orchestrator
            return Orchestrator._is_auto_approved(self, decision)

        def _maybe_complete_task(self, task_id):
            from main import Orchestrator
            return Orchestrator._maybe_complete_task(self, task_id)

        def _extract_and_save_memory(self, decision, action_type, action_details):
            from main import Orchestrator
            return Orchestrator._extract_and_save_memory(
                self, decision, action_type, action_details
            )

        def _execute_approved_decisions(self, state):
            from main import Orchestrator
            return Orchestrator._execute_approved_decisions(self, state)

    return FakeOrchestrator()


def _write_email_decision(vault: Path, dec_id: str = "DEC-001") -> Path:
    """Create a pending send_email decision file."""
    filepath = vault / "decisions" / f"{dec_id}_send-reply.md"
    filepath.write_text(
        f'---\nid: "{dec_id}"\ntype: decision\nstatus: pending\n'
        f'created: 2026-02-17T10:00:00\nsource: orchestrator\n'
        f'safety_level: gated\nrelated_task: "TASK-001"\n'
        f'action_type: send_email\ntags: [email]\n---\n\n'
        f'# {dec_id}: Send Reply to Manager\n\n'
        f'## Summary\nReply to the manager about Q1.\n\n'
        f'## Reasoning\nManager asked for a summary.\n\n'
        f'## Proposed Action\n'
        f'- **Type:** send_email\n'
        f'- **To:** manager@company.com\n'
        f'- **Subject:** Re: Q1 Report\n'
        f'- **Body:** Here are the Q1 metrics.\n\n'
        f'## Risk Assessment\n- **Reversible:** No\n',
        encoding="utf-8",
    )
    return filepath


def _write_calendar_decision(vault: Path, dec_id: str = "DEC-002") -> Path:
    """Create a pending create_calendar_event decision file."""
    filepath = vault / "decisions" / f"{dec_id}_create-standup.md"
    filepath.write_text(
        f'---\nid: "{dec_id}"\ntype: decision\nstatus: pending\n'
        f'created: 2026-02-17T10:00:00\nsource: orchestrator\n'
        f'safety_level: gated\nrelated_task: "TASK-002"\n'
        f'action_type: create_calendar_event\ntags: [calendar]\n---\n\n'
        f'# {dec_id}: Create Standup Meeting\n\n'
        f'## Proposed Action\n'
        f'- **Type:** create_calendar_event\n'
        f'- **Summary:** Daily Standup\n'
        f'- **Start_time:** 2026-02-18T09:00:00Z\n'
        f'- **End_time:** 2026-02-18T09:30:00Z\n',
        encoding="utf-8",
    )
    return filepath


def _write_approval(vault: Path, dec_id: str) -> Path:
    """Create an approval file for a decision."""
    filepath = vault / "approved" / f"APPROVED-{dec_id}.md"
    filepath.write_text(
        f'---\nid: "APPROVED-{dec_id}"\ntype: approval\nstatus: completed\n---\napproved: true\n',
        encoding="utf-8",
    )
    return filepath


# ---------------------------------------------------------------------------
# _extract_action_details Tests
# ---------------------------------------------------------------------------

class TestExtractActionDetails:
    def test_from_body_parsing(self, vault):
        """Parse key-value pairs from ## Proposed Action section."""
        _write_email_decision(vault)
        state = read_vault_state(vault)
        decision = state.decisions[0]
        orch = _create_orchestrator(vault)
        details = orch._extract_action_details(decision)

        assert details["to"] == "manager@company.com"
        assert details["subject"] == "Re: Q1 Report"
        assert details["body"] == "Here are the Q1 metrics."
        assert "type" not in details  # "Type" key is excluded

    def test_from_frontmatter(self, vault):
        """Frontmatter action_details takes priority over body parsing."""
        filepath = vault / "decisions" / "DEC-010_fm-test.md"
        filepath.write_text(
            '---\nid: "DEC-010"\ntype: decision\nstatus: pending\n'
            'action_type: send_email\n'
            'action_details:\n'
            '  to: "direct@example.com"\n'
            '  subject: "Frontmatter"\n'
            '  body: "From FM"\n'
            '---\n\n# DEC-010\n\n## Proposed Action\n- **To:** wrong@addr.com\n',
            encoding="utf-8",
        )
        state = read_vault_state(vault)
        decision = [d for d in state.decisions if d.id == "DEC-010"][0]
        orch = _create_orchestrator(vault)
        details = orch._extract_action_details(decision)

        assert details["to"] == "direct@example.com"
        assert details["subject"] == "Frontmatter"

    def test_empty_action_section(self, vault):
        """Decision with no Proposed Action section returns empty dict."""
        filepath = vault / "decisions" / "DEC-011_empty.md"
        filepath.write_text(
            '---\nid: "DEC-011"\ntype: decision\nstatus: pending\n'
            'action_type: summarize\n---\n\n# DEC-011\n\nJust a summary.\n',
            encoding="utf-8",
        )
        state = read_vault_state(vault)
        decision = [d for d in state.decisions if d.id == "DEC-011"][0]
        orch = _create_orchestrator(vault)
        details = orch._extract_action_details(decision)

        assert details == {}

    def test_stops_at_next_section(self, vault):
        """Parser stops at ## Risk Assessment, doesn't leak into it."""
        _write_email_decision(vault)
        state = read_vault_state(vault)
        decision = state.decisions[0]
        orch = _create_orchestrator(vault)
        details = orch._extract_action_details(decision)

        assert "reversible" not in details


# ---------------------------------------------------------------------------
# _execute_approved_decisions Tests
# ---------------------------------------------------------------------------

class TestExecuteApprovedDecisions:

    @patch("mcp_client.subprocess.Popen")
    def test_happy_path_email_execution(self, mock_popen_cls, vault):
        """Approved email decision calls MCP server and marks completed."""
        _write_email_decision(vault, "DEC-001")
        _write_approval(vault, "DEC-001")

        # Mock MCP server response
        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        tool_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"status": "sent", "to": "manager@company.com"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{tool_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 1
        assert "Executed via MCP" in results[0]
        assert "send_email" in results[0]

        # Verify decision is now completed
        updated_state = read_vault_state(vault)
        dec = updated_state.decisions[0]
        assert dec.status == "completed"

    @patch("mcp_client.subprocess.Popen")
    def test_mcp_failure_marks_blocked(self, mock_popen_cls, vault):
        """MCP error marks decision as blocked, not completed."""
        _write_email_decision(vault, "DEC-001")
        _write_approval(vault, "DEC-001")

        # Mock MCP server error
        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        error_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "error": {"code": -32000, "message": "SMTP auth failed"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{error_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 1
        assert "MCP FAILED" in results[0]

        # Decision should be blocked, NOT completed
        updated_state = read_vault_state(vault)
        dec = updated_state.decisions[0]
        assert dec.status == "blocked"

    @patch("mcp_client.subprocess.Popen")
    def test_failure_is_logged(self, mock_popen_cls, vault):
        """MCP failure writes an error entry to the log file."""
        _write_email_decision(vault, "DEC-001")
        _write_approval(vault, "DEC-001")

        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        error_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "error": {"code": -32000, "message": "Connection refused"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{error_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._execute_approved_decisions(state)

        log_files = list((vault / "logs").glob("*.md"))
        assert len(log_files) >= 1
        log_content = log_files[0].read_text(encoding="utf-8")
        assert "MCP FAILED" in log_content
        assert "Connection refused" in log_content

    def test_blocked_action_not_executed(self, vault):
        """Actions in blocked_actions list are rejected even if approved."""
        filepath = vault / "decisions" / "DEC-003_delete-file.md"
        filepath.write_text(
            '---\nid: "DEC-003"\ntype: decision\nstatus: pending\n'
            'action_type: delete_external_file\nsafety_level: gated\n---\n\n'
            '# DEC-003: Delete a file\n',
            encoding="utf-8",
        )
        _write_approval(vault, "DEC-003")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 1
        assert "BLOCKED" in results[0]

    def test_unapproved_decision_skipped(self, vault):
        """Decisions without approval files are not executed."""
        _write_email_decision(vault, "DEC-001")
        # No approval file created

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 0

    def test_non_mcp_action_fallback(self, vault):
        """Non-MCP action (e.g. summarize) is marked completed without MCP call."""
        filepath = vault / "decisions" / "DEC-004_summarize.md"
        filepath.write_text(
            '---\nid: "DEC-004"\ntype: decision\nstatus: pending\n'
            'action_type: summarize\nsafety_level: auto\n---\n\n'
            '# DEC-004: Summarize inbox\n',
            encoding="utf-8",
        )
        _write_approval(vault, "DEC-004")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 1
        assert "Executed (summarize)" in results[0]

        updated_state = read_vault_state(vault)
        dec = [d for d in updated_state.decisions if d.id == "DEC-004"][0]
        assert dec.status == "completed"


class TestNoDuplicateExecution:
    """Verify completed decisions are never re-executed."""

    @patch("mcp_client.subprocess.Popen")
    def test_completed_decision_not_reprocessed(self, mock_popen_cls, vault):
        """After execution, a second scan does not re-execute the decision."""
        _write_email_decision(vault, "DEC-001")
        _write_approval(vault, "DEC-001")

        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        tool_resp = json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"status": "sent"}})
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{tool_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)

        # First execution
        state1 = read_vault_state(vault)
        results1 = orch._execute_approved_decisions(state1)
        assert len(results1) == 1

        # Second scan — decision is now completed, should be skipped
        state2 = read_vault_state(vault)
        results2 = orch._execute_approved_decisions(state2)
        assert len(results2) == 0

    def test_already_completed_ignored(self, vault):
        """A decision with status=completed is never in pending_decisions."""
        filepath = vault / "decisions" / "DEC-005_old.md"
        filepath.write_text(
            '---\nid: "DEC-005"\ntype: decision\nstatus: completed\n'
            'action_type: send_email\n---\n\n# DEC-005\n',
            encoding="utf-8",
        )
        _write_approval(vault, "DEC-005")

        state = read_vault_state(vault)
        assert len(state.pending_decisions) == 0


class TestExceptionResilience:
    """Ensure exceptions in execution don't crash the loop."""

    @patch("mcp_client.subprocess.Popen")
    def test_multiple_decisions_one_fails(self, mock_popen_cls, vault):
        """If one decision fails, others still execute."""
        _write_email_decision(vault, "DEC-001")
        _write_approval(vault, "DEC-001")

        # Second decision (non-MCP, will succeed)
        filepath = vault / "decisions" / "DEC-002_summarize.md"
        filepath.write_text(
            '---\nid: "DEC-002"\ntype: decision\nstatus: pending\n'
            'action_type: summarize\nsafety_level: auto\n---\n\n# DEC-002\n',
            encoding="utf-8",
        )
        _write_approval(vault, "DEC-002")

        # Mock MCP failure for the email
        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        error_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "error": {"code": -32000, "message": "SMTP down"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{error_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        # Both decisions should be processed (one failed, one succeeded)
        assert len(results) == 2
        failed = [r for r in results if "FAILED" in r]
        succeeded = [r for r in results if "Executed" in r and "FAILED" not in r]
        assert len(failed) == 1
        assert len(succeeded) == 1

    @patch("mcp_client.subprocess.Popen")
    def test_calendar_happy_path(self, mock_popen_cls, vault):
        """Calendar event creation via MCP works end-to-end."""
        _write_calendar_decision(vault, "DEC-002")
        _write_approval(vault, "DEC-002")

        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        tool_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"status": "created", "event_id": "gcal_abc123"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{tool_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 1
        assert "Executed via MCP (create_calendar_event)" in results[0]


# ---------------------------------------------------------------------------
# Memory Context Tests
# ---------------------------------------------------------------------------

class TestMemoryContext:
    """Test _get_memory_context() returns relevant memory for decisions."""

    def test_email_contact_match(self, vault):
        """Contacts memory is searched when executing send_email."""
        append_memory(vault, "contacts", "Alice Chen (manager@company.com) — Boss's manager")
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        ctx = orch._get_memory_context(
            "send_email", {"to": "manager@company.com"}, state
        )
        assert "Alice Chen" in ctx
        assert "Contact match" in ctx

    def test_email_no_contact_match(self, vault):
        """No contact match returns only preferences (if any)."""
        append_memory(vault, "contacts", "Alice Chen (alice@example.com) — manager")
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        ctx = orch._get_memory_context(
            "send_email", {"to": "unknown@nowhere.com"}, state
        )
        assert "Contact match" not in ctx

    def test_calendar_schedule_facts(self, vault):
        """Facts with schedule keywords are returned for calendar actions."""
        append_memory(vault, "facts", "Weekly standup every Monday at 9:00 AM")
        append_memory(vault, "facts", "Boss likes coffee at 3 PM")
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        ctx = orch._get_memory_context(
            "create_calendar_event", {"summary": "Team Sync"}, state
        )
        assert "standup" in ctx.lower()
        assert "coffee" not in ctx.lower()

    def test_preferences_always_included(self, vault):
        """Preferences are included for any action type."""
        append_memory(vault, "preferences", "Boss prefers concise summaries under 3 bullets")
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        ctx = orch._get_memory_context("summarize", {}, state)
        assert "Preferences" in ctx
        assert "concise summaries" in ctx

    def test_empty_memory_returns_empty(self, vault):
        """No memory files returns empty context."""
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        ctx = orch._get_memory_context("send_email", {"to": "x@y.com"}, state)
        assert ctx == ""


# ---------------------------------------------------------------------------
# Decision Deduplication Tests
# ---------------------------------------------------------------------------

class TestDecisionDeduplication:
    """Test _is_duplicate_decision() and execution pipeline dedup."""

    def test_duplicate_decision_detected(self, vault):
        """A pending decision matching a completed one is flagged as duplicate."""
        # Create and complete a decision
        _write_email_decision(vault, "DEC-001")
        update_frontmatter_status(
            vault / "decisions" / "DEC-001_send-reply.md", "completed"
        )
        # Create an identical pending decision
        _write_email_decision(vault, "DEC-002")
        _write_approval(vault, "DEC-002")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        assert orch._is_duplicate_decision(state.pending_decisions[0], state) is True

    def test_different_decisions_not_duplicate(self, vault):
        """Decisions with different details are not flagged."""
        _write_email_decision(vault, "DEC-001")
        update_frontmatter_status(
            vault / "decisions" / "DEC-001_send-reply.md", "completed"
        )
        # Calendar decision is a different action type
        _write_calendar_decision(vault, "DEC-002")
        _write_approval(vault, "DEC-002")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        assert orch._is_duplicate_decision(state.pending_decisions[0], state) is False

    def test_duplicate_skipped_in_execution(self, vault):
        """Execution pipeline skips and rejects duplicate decisions."""
        _write_email_decision(vault, "DEC-001")
        update_frontmatter_status(
            vault / "decisions" / "DEC-001_send-reply.md", "completed"
        )
        _write_email_decision(vault, "DEC-002")
        _write_approval(vault, "DEC-002")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 1
        assert "DUPLICATE SKIPPED" in results[0]

        # Verify it's marked rejected
        updated = read_vault_state(vault)
        dec2 = [d for d in updated.decisions if d.id == "DEC-002"][0]
        assert dec2.status == "rejected"

    def test_duplicate_logged(self, vault):
        """Duplicate skip is written to the log file."""
        _write_email_decision(vault, "DEC-001")
        update_frontmatter_status(
            vault / "decisions" / "DEC-001_send-reply.md", "completed"
        )
        _write_email_decision(vault, "DEC-002")
        _write_approval(vault, "DEC-002")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._execute_approved_decisions(state)

        log_files = list((vault / "logs").glob("*.md"))
        log_content = log_files[0].read_text(encoding="utf-8")
        assert "DUPLICATE SKIPPED" in log_content


# ---------------------------------------------------------------------------
# Memory-Influenced Decision Scenarios
# ---------------------------------------------------------------------------

class TestMemoryInfluencedScenarios:
    """End-to-end scenarios where memory context is logged during execution."""

    @patch("mcp_client.subprocess.Popen")
    def test_email_with_known_contact_logs_context(self, mock_popen_cls, vault):
        """When executing email to a known contact, memory context is logged."""
        append_memory(vault, "contacts", "Alice Manager (manager@company.com) — VP of Engineering")
        _write_email_decision(vault, "DEC-001")
        _write_approval(vault, "DEC-001")

        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        tool_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"status": "sent"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{tool_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 1
        assert "Executed via MCP" in results[0]

        log_content = list((vault / "logs").glob("*.md"))[0].read_text(encoding="utf-8")
        assert "Memory context for DEC-001" in log_content
        assert "Alice Manager" in log_content

    @patch("mcp_client.subprocess.Popen")
    def test_calendar_with_schedule_fact_logs_context(self, mock_popen_cls, vault):
        """When creating calendar event with known schedule, memory context is logged."""
        append_memory(vault, "facts", "Weekly standup every Monday at 9:00 AM")
        _write_calendar_decision(vault, "DEC-002")
        _write_approval(vault, "DEC-002")

        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        tool_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"status": "created", "event_id": "gcal_xyz"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{tool_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 1
        log_content = list((vault / "logs").glob("*.md"))[0].read_text(encoding="utf-8")
        assert "Memory context for DEC-002" in log_content
        assert "standup" in log_content.lower()


# ---------------------------------------------------------------------------
# Edge Case: Conflicting Memory
# ---------------------------------------------------------------------------

class TestConflictingMemory:
    """Edge cases where memory entries conflict or are incomplete."""

    def test_conflicting_preferences_both_surfaced(self, vault):
        """Both conflicting preferences appear in context (newer first in file)."""
        append_memory(vault, "preferences", "Boss prefers detailed 10-point summaries")
        append_memory(vault, "preferences", "Boss prefers concise 3-bullet summaries")
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        ctx = orch._get_memory_context("summarize", {}, state)
        assert "detailed" in ctx.lower()
        assert "concise" in ctx.lower()

    def test_multiple_schedule_facts_all_returned(self, vault):
        """Multiple schedule facts are all surfaced for calendar decisions."""
        append_memory(vault, "facts", "Weekly standup every Monday at 9:00 AM")
        append_memory(vault, "facts", "Monthly meeting first Friday at 2:00 PM")
        append_memory(vault, "facts", "Daily scrum at 10:00 AM")
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        ctx = orch._get_memory_context(
            "create_calendar_event", {"summary": "Sync"}, state
        )
        # All three should be in context (they all contain schedule keywords)
        assert "standup" in ctx.lower()
        assert "monthly" in ctx.lower() or "meeting" in ctx.lower()
        assert "scrum" in ctx.lower() or "daily" in ctx.lower()

    def test_only_some_memory_categories_exist(self, vault):
        """Gracefully handles when only facts exist, no contacts or preferences."""
        append_memory(vault, "facts", "Weekly standup every Monday at 9:00 AM")
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        # Email action with no contacts file — should not crash
        ctx = orch._get_memory_context(
            "send_email", {"to": "someone@company.com"}, state
        )
        assert "Contact match" not in ctx
        assert "Preferences" not in ctx

    def test_decision_dedup_empty_details_not_false_positive(self, vault):
        """Two summarize decisions (both with empty details) correctly match as duplicates."""
        filepath1 = vault / "decisions" / "DEC-001_summarize.md"
        filepath1.write_text(
            '---\nid: "DEC-001"\ntype: decision\nstatus: completed\n'
            'action_type: summarize\n---\n\n# DEC-001: Summarize inbox\n',
            encoding="utf-8",
        )
        filepath2 = vault / "decisions" / "DEC-002_summarize.md"
        filepath2.write_text(
            '---\nid: "DEC-002"\ntype: decision\nstatus: pending\n'
            'action_type: summarize\n---\n\n# DEC-002: Summarize inbox\n',
            encoding="utf-8",
        )
        _write_approval(vault, "DEC-002")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        assert orch._is_duplicate_decision(state.pending_decisions[0], state) is True

    def test_blocked_decision_allows_retry(self, vault):
        """A blocked (failed) decision does NOT prevent re-proposing the same action."""
        _write_email_decision(vault, "DEC-001")
        update_frontmatter_status(
            vault / "decisions" / "DEC-001_send-reply.md", "blocked",
            "MCP execution failed: SMTP down",
        )
        _write_email_decision(vault, "DEC-002")
        _write_approval(vault, "DEC-002")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        # Should NOT be flagged as duplicate (blocked != completed)
        assert orch._is_duplicate_decision(state.pending_decisions[0], state) is False


# ---------------------------------------------------------------------------
# Failure Pattern Alerting
# ---------------------------------------------------------------------------

class TestRepeatedFailureAlerts:
    """Test _check_repeated_failures() alert logging."""

    def test_single_failure_no_alert(self, vault):
        """One blocked decision does not trigger an alert."""
        _write_email_decision(vault, "DEC-001")
        update_frontmatter_status(
            vault / "decisions" / "DEC-001_send-reply.md", "blocked"
        )
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._check_repeated_failures(state)

        log_files = list((vault / "logs").glob("*.md"))
        if log_files:
            content = log_files[0].read_text(encoding="utf-8")
            assert "ALERT" not in content

    def test_two_failures_triggers_alert(self, vault):
        """Two blocked decisions of same type trigger an alert."""
        _write_email_decision(vault, "DEC-001")
        update_frontmatter_status(
            vault / "decisions" / "DEC-001_send-reply.md", "blocked"
        )
        _write_email_decision(vault, "DEC-002")
        update_frontmatter_status(
            vault / "decisions" / "DEC-002_send-reply.md", "blocked"
        )
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._check_repeated_failures(state)

        log_files = list((vault / "logs").glob("*.md"))
        assert len(log_files) >= 1
        content = log_files[0].read_text(encoding="utf-8")
        assert "ALERT" in content
        assert "send_email" in content
        assert "2 times" in content

    @patch("mcp_client.subprocess.Popen")
    def test_alert_triggered_after_execution(self, mock_popen_cls, vault):
        """Alert fires at end of _execute_approved_decisions when pattern exists."""
        # Pre-existing blocked decision
        _write_email_decision(vault, "DEC-001")
        update_frontmatter_status(
            vault / "decisions" / "DEC-001_send-reply.md", "blocked"
        )
        # New email decision that will also fail
        _write_email_decision(vault, "DEC-002")
        _write_approval(vault, "DEC-002")

        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        error_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "error": {"code": -32000, "message": "SMTP still down"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{error_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert any("FAILED" in r for r in results)

        log_content = list((vault / "logs").glob("*.md"))[0].read_text(encoding="utf-8")
        assert "ALERT" in log_content
        assert "send_email has failed 2 times" in log_content


# ---------------------------------------------------------------------------
# Tool Handler: Memory Dedup Logging
# ---------------------------------------------------------------------------

class TestToolHandlerMemoryLogging:
    """Verify the tool handler logs differently for duplicates vs new entries."""

    def test_new_memory_logs_updated(self, vault):
        """New memory entry logs 'Memory updated'."""
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._handle_tool_call = lambda name, inp, st: (
            __import__("main", fromlist=["Orchestrator"]).Orchestrator._handle_tool_call(orch, name, inp, st)
        )
        from main import Orchestrator
        result = Orchestrator._handle_tool_call(
            orch,
            "update_memory",
            {"category": "facts", "content": "Weekly standup every Monday at 9 AM"},
            state,
        )
        assert "Saved to memory/facts" in result
        log_content = list((vault / "logs").glob("*.md"))[0].read_text(encoding="utf-8")
        assert "Memory updated: facts" in log_content

    def test_duplicate_memory_logs_rejected(self, vault):
        """Duplicate memory entry logs 'duplicate rejected'."""
        append_memory(vault, "facts", "Weekly standup every Monday at 9 AM")
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        from main import Orchestrator
        result = Orchestrator._handle_tool_call(
            orch,
            "update_memory",
            {"category": "facts", "content": "Weekly standup every Monday at 9 AM"},
            state,
        )
        assert "Already known" in result
        log_content = list((vault / "logs").glob("*.md"))[0].read_text(encoding="utf-8")
        assert "duplicate rejected" in log_content


# ---------------------------------------------------------------------------
# Structured Insights Tests
# ---------------------------------------------------------------------------

class TestGenerateVaultInsights:
    """Test generate_vault_insights() structured analysis."""

    def test_pending_by_contact_matched(self, vault):
        """Pending email decisions are matched to known contacts."""
        append_memory(vault, "contacts", "Alice Manager (manager@company.com) — VP")
        _write_email_decision(vault, "DEC-001")
        # DEC-001 sends to manager@company.com

        insights = generate_vault_insights(vault)
        assert len(insights["pending_by_contact"]) == 1
        assert "manager@company.com" in insights["pending_by_contact"][0]["contact"].lower()
        assert insights["pending_by_contact"][0]["decisions"][0]["id"] == "DEC-001"

    def test_unmatched_recipient_flagged(self, vault):
        """Email to unknown recipient appears in unmatched list."""
        _write_email_decision(vault, "DEC-001")
        # No contacts memory at all

        insights = generate_vault_insights(vault)
        assert "manager@company.com" in insights["unmatched_recipients"]
        assert len(insights["pending_by_contact"]) == 0

    def test_conflicting_preferences_detected(self, vault):
        """Opposing preference keywords are flagged as conflicts."""
        append_memory(vault, "preferences", "Boss prefers detailed meeting notes with full context")
        append_memory(vault, "preferences", "Boss wants concise summaries, max 3 bullets")

        insights = generate_vault_insights(vault)
        assert len(insights["conflicting_preferences"]) == 1
        conflict = insights["conflicting_preferences"][0]
        assert "detailed" in conflict["older"].lower()
        assert "concise" in conflict["newer"].lower()

    def test_no_conflicts_when_aligned(self, vault):
        """Non-conflicting preferences produce no conflicts."""
        append_memory(vault, "preferences", "Boss prefers concise summaries")
        append_memory(vault, "preferences", "Boss likes morning emails before 9 AM")

        insights = generate_vault_insights(vault)
        assert len(insights["conflicting_preferences"]) == 0

    def test_repeated_failures_reported(self, vault):
        """Two blocked decisions of same type appear as repeated failure."""
        _write_email_decision(vault, "DEC-001")
        update_frontmatter_status(
            vault / "decisions" / "DEC-001_send-reply.md", "blocked"
        )
        _write_email_decision(vault, "DEC-002")
        update_frontmatter_status(
            vault / "decisions" / "DEC-002_send-reply.md", "blocked"
        )

        insights = generate_vault_insights(vault)
        assert len(insights["repeated_failures"]) == 1
        assert insights["repeated_failures"][0]["action_type"] == "send_email"
        assert insights["repeated_failures"][0]["count"] == 2

    def test_single_failure_not_reported(self, vault):
        """One blocked decision does not appear as repeated failure."""
        _write_email_decision(vault, "DEC-001")
        update_frontmatter_status(
            vault / "decisions" / "DEC-001_send-reply.md", "blocked"
        )

        insights = generate_vault_insights(vault)
        assert len(insights["repeated_failures"]) == 0

    def test_empty_vault_returns_empty_insights(self, vault):
        """Empty vault produces empty insights."""
        insights = generate_vault_insights(vault)
        assert insights["pending_by_contact"] == []
        assert insights["conflicting_preferences"] == []
        assert insights["repeated_failures"] == []
        assert insights["unmatched_recipients"] == []


class TestInsightsLogging:
    """Test _log_insights() integration."""

    def test_insights_logged_when_present(self, vault):
        """Insights summary appears in log when issues exist."""
        append_memory(vault, "preferences", "Boss prefers detailed meeting notes with full context")
        append_memory(vault, "preferences", "Boss wants concise summaries max 3 bullets")
        _write_email_decision(vault, "DEC-001")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._log_insights(state)

        log_content = list((vault / "logs").glob("*.md"))[0].read_text(encoding="utf-8")
        assert "INSIGHTS" in log_content
        assert "conflicting preference" in log_content.lower()

    def test_no_log_when_no_insights(self, vault):
        """Nothing logged when vault has no actionable insights."""
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._log_insights(state)

        log_files = list((vault / "logs").glob("*.md"))
        if log_files:
            content = log_files[0].read_text(encoding="utf-8")
            assert "INSIGHTS" not in content


# ---------------------------------------------------------------------------
# Auto-Decision Execution Tests
# ---------------------------------------------------------------------------

def _write_auto_decision(vault: Path, dec_id: str = "DEC-001", action_type: str = "summarize") -> Path:
    """Create a pending auto-safety decision file (no approval file needed)."""
    path = vault / "decisions" / f"{dec_id}_auto-action.md"
    path.write_text(
        f'---\nid: "{dec_id}"\ntype: decision\nstatus: pending\n'
        f'created: 2026-02-16T20:00:00+00:00\nsource: orchestrator\n'
        f'safety_level: auto\naction_type: {action_type}\nrelated_task: ""\ntags: []\n---\n\n'
        f'# {dec_id}\n\n## Proposed Action\n- **Type:** {action_type}\n'
        f'- **content_to_summarize:** Key metrics for Q1.\n\n## Risk Assessment\n'
        f'- **Reversible:** Yes\n- **External Impact:** No\n- **Confidence:** Low\n',
        encoding="utf-8",
    )
    return path


class TestAutoDecisionExecution:
    """Verify auto decisions execute without approval files."""

    def test_auto_decision_executed_same_cycle(self, vault):
        """Auto decision with whitelisted action_type executes without approval file."""
        _write_auto_decision(vault, "DEC-001", "summarize")
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 1
        assert "DEC-001" in results[0]
        assert "Executed" in results[0]

        state2 = read_vault_state(vault)
        assert state2.decisions[0].status == "completed"

    def test_gated_decision_not_auto_executed(self, vault):
        """Gated send_email decision without approval file is not executed."""
        _write_email_decision(vault, "DEC-001")  # safety_level: gated
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert len(results) == 0

    def test_duplicate_auto_decision_rejected(self, vault):
        """Duplicate auto decision matching a completed one is rejected, not re-executed."""
        # First decision: already completed
        completed = vault / "decisions" / "DEC-001_old.md"
        completed.write_text(
            '---\nid: "DEC-001"\ntype: decision\nstatus: completed\n'
            'created: 2026-02-15T10:00:00+00:00\nsource: orchestrator\n'
            'safety_level: auto\naction_type: summarize\ntags: []\n---\n\n'
            '## Proposed Action\n- **Type:** summarize\n'
            '- **content_to_summarize:** Key metrics for Q1.\n',
            encoding="utf-8",
        )
        # Second decision: pending auto, same action_details
        _write_auto_decision(vault, "DEC-002", "summarize")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        assert any("DEC-002: DUPLICATE SKIPPED" in r for r in results)

        state2 = read_vault_state(vault)
        dec002 = next(d for d in state2.decisions if d.id == "DEC-002")
        assert dec002.status == "rejected"

    def test_auto_safety_level_blocked_action_type_not_executed(self, vault):
        """safety_level=auto with action_type NOT in whitelist is not auto-executed."""
        path = vault / "decisions" / "DEC-001_sneaky.md"
        path.write_text(
            '---\nid: "DEC-001"\ntype: decision\nstatus: pending\n'
            'created: 2026-02-16T20:00:00+00:00\nsource: orchestrator\n'
            'safety_level: auto\naction_type: send_email\ntags: []\n---\n\n'
            '## Proposed Action\n- **Type:** send_email\n- **to:** test@example.com\n',
            encoding="utf-8",
        )
        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        # send_email is not in auto_approved_actions → needs human approval file
        assert len(results) == 0


# ---------------------------------------------------------------------------
# Task Auto-Completion Tests
# ---------------------------------------------------------------------------

def _write_task(vault: Path, task_id: str = "TASK-001", status: str = "pending") -> Path:
    """Create a minimal task file with the given status."""
    path = vault / "tasks" / f"{task_id}_test-task.md"
    path.write_text(
        f'---\nid: "{task_id}"\ntype: task\nstatus: {status}\n'
        f'created: 2026-02-16T20:00:00+00:00\nsource: orchestrator\n'
        f'safety_level: auto\ntags: []\n---\n\n'
        f'# {task_id}: Test Task\n\n## Description\nTest task for auto-completion.\n',
        encoding="utf-8",
    )
    return path


class TestTaskAutoCompletion:
    """Verify tasks auto-complete when all related decisions resolve."""

    def test_task_completes_when_last_decision_resolves(self, vault):
        """Task moves to completed after its only auto decision executes."""
        _write_task(vault, "TASK-001")
        # Decision references TASK-001 and is auto-approved
        path = vault / "decisions" / "DEC-001_summarize.md"
        path.write_text(
            '---\nid: "DEC-001"\ntype: decision\nstatus: pending\n'
            'created: 2026-02-16T20:00:00+00:00\nsource: orchestrator\n'
            'safety_level: auto\naction_type: summarize\n'
            'related_task: "TASK-001"\ntags: []\n---\n\n'
            '## Proposed Action\n- **Type:** summarize\n'
            '- **content_to_summarize:** Q1 metrics.\n',
            encoding="utf-8",
        )

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        # Decision executed
        state2 = read_vault_state(vault)
        dec = next(d for d in state2.decisions if d.id == "DEC-001")
        assert dec.status == "completed"

        # Task auto-completed
        task = next(t for t in state2.tasks if t.id == "TASK-001")
        assert task.status == "completed"

        # Auto-completion message surfaced in results
        assert any("AUTO-COMPLETED TASK-001" in r for r in results)

    def test_task_not_completed_while_decision_pending(self, vault):
        """Task stays active when a sibling decision is still pending (no approval file)."""
        _write_task(vault, "TASK-001")

        # DEC-001: auto-approved, will execute
        path1 = vault / "decisions" / "DEC-001_summarize.md"
        path1.write_text(
            '---\nid: "DEC-001"\ntype: decision\nstatus: pending\n'
            'created: 2026-02-16T20:00:00+00:00\nsource: orchestrator\n'
            'safety_level: auto\naction_type: summarize\n'
            'related_task: "TASK-001"\ntags: []\n---\n\n'
            '## Proposed Action\n- **Type:** summarize\n',
            encoding="utf-8",
        )
        # DEC-002: gated, no approval file — will remain pending
        path2 = vault / "decisions" / "DEC-002_email.md"
        path2.write_text(
            '---\nid: "DEC-002"\ntype: decision\nstatus: pending\n'
            'created: 2026-02-16T20:01:00+00:00\nsource: orchestrator\n'
            'safety_level: gated\naction_type: send_email\n'
            'related_task: "TASK-001"\ntags: []\n---\n\n'
            '## Proposed Action\n- **Type:** send_email\n- **To:** x@example.com\n',
            encoding="utf-8",
        )

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._execute_approved_decisions(state)

        state2 = read_vault_state(vault)
        task = next(t for t in state2.tasks if t.id == "TASK-001")
        assert task.status != "completed"  # DEC-002 still pending

    def test_blocked_decision_prevents_task_completion(self, vault):
        """A blocked sibling decision holds the task open."""
        _write_task(vault, "TASK-001")

        # DEC-001: already blocked (prior MCP failure)
        blocked = vault / "decisions" / "DEC-001_blocked.md"
        blocked.write_text(
            '---\nid: "DEC-001"\ntype: decision\nstatus: blocked\n'
            'created: 2026-02-15T10:00:00+00:00\nsource: orchestrator\n'
            'safety_level: gated\naction_type: send_email\n'
            'related_task: "TASK-001"\ntags: []\n---\n\n'
            '## Proposed Action\n- **Type:** send_email\n',
            encoding="utf-8",
        )
        # DEC-002: auto, will execute this cycle
        path2 = vault / "decisions" / "DEC-002_summarize.md"
        path2.write_text(
            '---\nid: "DEC-002"\ntype: decision\nstatus: pending\n'
            'created: 2026-02-16T20:00:00+00:00\nsource: orchestrator\n'
            'safety_level: auto\naction_type: summarize\n'
            'related_task: "TASK-001"\ntags: []\n---\n\n'
            '## Proposed Action\n- **Type:** summarize\n',
            encoding="utf-8",
        )

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._execute_approved_decisions(state)

        state2 = read_vault_state(vault)
        task = next(t for t in state2.tasks if t.id == "TASK-001")
        # DEC-001 is blocked → task must NOT auto-complete
        assert task.status != "completed"

    def test_rejected_duplicate_counts_as_resolved(self, vault):
        """A rejected-as-duplicate decision is terminal; task completes when all decisions are terminal."""
        _write_task(vault, "TASK-001")

        # DEC-001: already completed (the original)
        completed = vault / "decisions" / "DEC-001_done.md"
        completed.write_text(
            '---\nid: "DEC-001"\ntype: decision\nstatus: completed\n'
            'created: 2026-02-15T10:00:00+00:00\nsource: orchestrator\n'
            'safety_level: auto\naction_type: summarize\n'
            'related_task: "TASK-001"\ntags: []\n---\n\n'
            '## Proposed Action\n- **Type:** summarize\n'
            '- **content_to_summarize:** Q1 metrics.\n',
            encoding="utf-8",
        )
        # DEC-002: auto, same action — will be rejected as duplicate
        _write_auto_decision(vault, "DEC-002", "summarize")
        # Patch related_task onto DEC-002
        dec2_path = vault / "decisions" / "DEC-002_auto-action.md"
        dec2_path.write_text(
            '---\nid: "DEC-002"\ntype: decision\nstatus: pending\n'
            'created: 2026-02-16T20:00:00+00:00\nsource: orchestrator\n'
            'safety_level: auto\naction_type: summarize\n'
            'related_task: "TASK-001"\ntags: []\n---\n\n'
            '## Proposed Action\n- **Type:** summarize\n'
            '- **content_to_summarize:** Q1 metrics.\n',
            encoding="utf-8",
        )

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        results = orch._execute_approved_decisions(state)

        state2 = read_vault_state(vault)
        dec2 = next(d for d in state2.decisions if d.id == "DEC-002")
        assert dec2.status == "rejected"

        # Both DEC-001 (completed) and DEC-002 (rejected) are terminal → task completes
        task = next(t for t in state2.tasks if t.id == "TASK-001")
        assert task.status == "completed"
        assert any("AUTO-COMPLETED TASK-001" in r for r in results)


# ---------------------------------------------------------------------------
# Memory Extraction After Execution Tests
# ---------------------------------------------------------------------------

class TestMemoryExtractionAfterExecution:
    """Auto-save memory facts from successfully executed decisions."""

    @patch("mcp_client.subprocess.Popen")
    def test_new_contact_saved_after_send_email(self, mock_popen_cls, vault):
        """Recipient is saved to contacts memory after a successful send_email."""
        _write_email_decision(vault, "DEC-001")  # sends to manager@company.com
        _write_approval(vault, "DEC-001")

        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        tool_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"status": "sent", "to": "manager@company.com"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{tool_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._execute_approved_decisions(state)

        contacts_file = vault / "memory" / "contacts.md"
        assert contacts_file.exists(), "contacts.md not created"
        contacts_text = contacts_file.read_text(encoding="utf-8")
        assert "manager@company.com" in contacts_text

        log_text = list((vault / "logs").glob("*.md"))[0].read_text(encoding="utf-8")
        assert "Memory extraction" in log_text
        assert "Saved to memory/contacts" in log_text

    @patch("mcp_client.subprocess.Popen")
    def test_existing_contact_not_duplicated(self, mock_popen_cls, vault):
        """Recipient already in contacts is not written again; log notes 'Already known'."""
        # Pre-populate with the exact format the implementation will produce.
        append_memory(vault, "contacts", "email: manager@company.com")

        _write_email_decision(vault, "DEC-001")
        _write_approval(vault, "DEC-001")

        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        tool_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"status": "sent"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{tool_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        contacts_file = vault / "memory" / "contacts.md"
        count_before = contacts_file.read_text(encoding="utf-8").count(
            "manager@company.com"
        )

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._execute_approved_decisions(state)

        count_after = contacts_file.read_text(encoding="utf-8").count(
            "manager@company.com"
        )
        assert count_after == count_before, "Duplicate contact entry was written"

        log_text = list((vault / "logs").glob("*.md"))[0].read_text(encoding="utf-8")
        assert "Already known" in log_text

    @patch("mcp_client.subprocess.Popen")
    def test_recurring_calendar_event_saves_preference(self, mock_popen_cls, vault):
        """A recurring calendar event saves a preference note."""
        _write_calendar_decision(vault, "DEC-002")  # summary: Daily Standup
        _write_approval(vault, "DEC-002")

        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        tool_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"status": "created", "event_id": "gcal_abc"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{tool_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._execute_approved_decisions(state)

        prefs_file = vault / "memory" / "preferences.md"
        assert prefs_file.exists(), "preferences.md not created"
        prefs_text = prefs_file.read_text(encoding="utf-8")
        assert "standup" in prefs_text.lower()

        log_text = list((vault / "logs").glob("*.md"))[0].read_text(encoding="utf-8")
        assert "Memory extraction" in log_text
        assert "preferences" in log_text

    @patch("mcp_client.subprocess.Popen")
    def test_non_recurring_calendar_event_not_saved(self, mock_popen_cls, vault):
        """A one-off calendar event (no recurring keyword) is not saved to preferences."""
        path = vault / "decisions" / "DEC-003_oneoff.md"
        path.write_text(
            '---\nid: "DEC-003"\ntype: decision\nstatus: pending\n'
            'created: 2026-02-17T10:00:00\nsource: orchestrator\n'
            'safety_level: gated\nrelated_task: ""\n'
            'action_type: create_calendar_event\ntags: []\n---\n\n'
            '## Proposed Action\n'
            '- **Type:** create_calendar_event\n'
            '- **Summary:** Q1 Board Presentation\n'
            '- **Start_time:** 2026-03-01T14:00:00Z\n'
            '- **End_time:** 2026-03-01T15:00:00Z\n',
            encoding="utf-8",
        )
        _write_approval(vault, "DEC-003")

        init_resp = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        tool_resp = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"status": "created", "event_id": "gcal_xyz"},
        })
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_resp}\n{tool_resp}\n", "")
        mock_popen_cls.return_value = mock_proc

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        orch._execute_approved_decisions(state)

        prefs_file = vault / "memory" / "preferences.md"
        assert not prefs_file.exists(), "preferences.md should not exist for one-off event"


# ---------------------------------------------------------------------------
# Semantic Duplicate Detection Tests
# ---------------------------------------------------------------------------

def _write_decision_with_details(
    vault: Path,
    dec_id: str,
    action_type: str,
    action_details: dict,
    status: str = "pending",
) -> Path:
    """Create a decision file whose action_details come from frontmatter.

    This ensures _extract_action_details returns exactly the supplied dict,
    making Jaccard scores fully deterministic in tests.
    """
    # Build indented YAML block for action_details
    details_yaml = "\n".join(f'  {k}: "{v}"' for k, v in action_details.items())
    path = vault / "decisions" / f"{dec_id}_sem-test.md"
    path.write_text(
        f'---\nid: "{dec_id}"\ntype: decision\nstatus: {status}\n'
        f'created: 2026-02-16T20:00:00+00:00\nsource: orchestrator\n'
        f'safety_level: gated\naction_type: {action_type}\n'
        f'related_task: ""\ntags: []\n'
        f'action_details:\n{details_yaml}\n'
        f'---\n\n# {dec_id}\n\n## Proposed Action\n- **Type:** {action_type}\n',
        encoding="utf-8",
    )
    return path


class TestSemanticDuplicateDetection:
    """Semantic (Jaccard) duplicate layer on top of structural detection.

    All Jaccard scores are calculated in comments so the thresholds are
    auditable without running the code.
    """

    def test_paraphrased_duplicate_caught(self, vault):
        """Structurally different subjects/body but same recipient and high token
        overlap are flagged as semantic duplicates.

        Completed values: "alice@corp.com | q1 performance report | q1 metrics and performance summary"
        Pending values:   "alice@corp.com | q1 metrics report     | q1 performance metrics summary"
        Shared tokens:    {alice@corp.com, q1, performance, report, metrics, summary} = 6
        Union tokens:     add {and} = 7
        Jaccard = 6/7 ≈ 0.857  →  above threshold 0.6  →  duplicate ✓
        """
        _write_decision_with_details(vault, "DEC-001", "send_email", {
            "to": "alice@corp.com",
            "subject": "q1 performance report",
            "body": "q1 metrics and performance summary",
        }, status="completed")
        _write_decision_with_details(vault, "DEC-002", "send_email", {
            "to": "alice@corp.com",
            "subject": "q1 metrics report",
            "body": "q1 performance metrics summary",
        }, status="pending")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        pending = next(d for d in state.pending_decisions if d.id == "DEC-002")
        assert orch._is_duplicate_decision(pending, state) is True

    def test_same_contact_same_intent_different_wording(self, vault):
        """Same recipient, reordered subject words, paraphrased body — flagged.

        Completed values: "bob@example.com | weekly team update | weekly status and team progress notes"
        Pending values:   "bob@example.com | team weekly status | weekly team update progress notes"
        Shared tokens:    {bob@example.com, weekly, team, update, status, progress, notes} = 7
        Union tokens:     add {and} = 8
        Jaccard = 7/8 = 0.875  →  above threshold 0.6  →  duplicate ✓
        """
        _write_decision_with_details(vault, "DEC-001", "send_email", {
            "to": "bob@example.com",
            "subject": "weekly team update",
            "body": "weekly status and team progress notes",
        }, status="completed")
        _write_decision_with_details(vault, "DEC-002", "send_email", {
            "to": "bob@example.com",
            "subject": "team weekly status",
            "body": "weekly team update progress notes",
        }, status="pending")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        pending = next(d for d in state.pending_decisions if d.id == "DEC-002")
        assert orch._is_duplicate_decision(pending, state) is True

    def test_different_intent_not_flagged(self, vault):
        """Same recipient but completely different topic — not a duplicate.

        Completed values: "alice@corp.com | q1 performance report | q1 metrics summary"
        Pending values:   "alice@corp.com | vacation request      | requesting annual leave approval"
        Shared tokens:    {alice@corp.com} = 1
        Union tokens:     {alice@corp.com, q1, performance, report, metrics,
                           summary, vacation, request, requesting, annual, leave, approval} = 12
        Jaccard = 1/12 ≈ 0.083  →  below threshold 0.6  →  not a duplicate ✓
        """
        _write_decision_with_details(vault, "DEC-001", "send_email", {
            "to": "alice@corp.com",
            "subject": "q1 performance report",
            "body": "q1 metrics summary",
        }, status="completed")
        _write_decision_with_details(vault, "DEC-002", "send_email", {
            "to": "alice@corp.com",
            "subject": "vacation request",
            "body": "requesting annual leave approval",
        }, status="pending")

        orch = _create_orchestrator(vault)
        state = read_vault_state(vault)
        pending = next(d for d in state.pending_decisions if d.id == "DEC-002")
        assert orch._is_duplicate_decision(pending, state) is False

    def test_threshold_at_one_disables_semantic_detection(self, vault):
        """With threshold=1.0, paraphrased decisions are not flagged (only
        structural exact-match fires).  Demonstrates configurability.

        Uses the same paraphrased pair from test_paraphrased_duplicate_caught
        (Jaccard ≈ 0.857), which is below 1.0 so semantic check won't fire.
        """
        _write_decision_with_details(vault, "DEC-001", "send_email", {
            "to": "alice@corp.com",
            "subject": "q1 performance report",
            "body": "q1 metrics and performance summary",
        }, status="completed")
        _write_decision_with_details(vault, "DEC-002", "send_email", {
            "to": "alice@corp.com",
            "subject": "q1 metrics report",
            "body": "q1 performance metrics summary",
        }, status="pending")

        orch = _create_orchestrator(vault)
        orch.safety_rules["semantic_duplicate_threshold"] = 1.0
        state = read_vault_state(vault)
        pending = next(d for d in state.pending_decisions if d.id == "DEC-002")
        # Structural: signatures differ. Semantic: 0.857 < 1.0. → not flagged.
        assert orch._is_duplicate_decision(pending, state) is False
