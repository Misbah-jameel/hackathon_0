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
