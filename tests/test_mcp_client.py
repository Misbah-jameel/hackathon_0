"""Tests for MCP Client and Registry — Silver tier.

All subprocess calls are mocked. No real MCP servers are launched.
No real emails sent. No real calendar events created.
"""

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch, PropertyMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

import pytest
from mcp_client import MCPClient, MCPRegistry


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def email_server_config():
    return {
        "name": "email",
        "command": "python",
        "args": ["actions/mcp_email/server.py"],
        "safety_level": "gated",
        "requires_approval": True,
        "tier": "silver",
    }


@pytest.fixture
def mcp_config_file(tmp_path):
    """Create a temporary mcp_servers.json."""
    config = {
        "servers": [
            {
                "name": "email",
                "command": "python",
                "args": ["actions/mcp_email/server.py"],
                "safety_level": "gated",
            },
            {
                "name": "calendar",
                "command": "python",
                "args": ["actions/mcp_calendar/server.py"],
                "safety_level": "gated",
            },
            {
                "name": "file_ops",
                "command": "python",
                "args": ["actions/mcp_file_ops/server.py"],
                "safety_level": "auto",
            },
        ]
    }
    config_path = tmp_path / "mcp_servers.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return config_path


# ---------------------------------------------------------------------------
# MCPClient Tests
# ---------------------------------------------------------------------------

class TestMCPClientInit:
    def test_attributes_from_config(self, email_server_config):
        client = MCPClient(email_server_config, Path("/project"))
        assert client.name == "email"
        assert client.command == "python"
        assert client.safety_level == "gated"
        assert client._req_id == 0

    def test_default_safety_level(self):
        config = {"name": "test", "command": "python"}
        client = MCPClient(config, Path("/project"))
        assert client.safety_level == "gated"

    def test_next_id_increments(self, email_server_config):
        client = MCPClient(email_server_config, Path("/project"))
        assert client._next_id() == 1
        assert client._next_id() == 2
        assert client._next_id() == 3


class TestMCPClientCallTool:
    """All tests mock subprocess.Popen — no real servers launched."""

    def _mock_popen(self, stdout_text: str, stderr_text: str = "", returncode: int = 0):
        """Create a mock Popen that returns the given stdout/stderr."""
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (stdout_text, stderr_text)
        mock_proc.returncode = returncode
        return mock_proc

    @patch("mcp_client.subprocess.Popen")
    def test_happy_path_email(self, mock_popen_cls, email_server_config):
        """Successful MCP call returns result dict."""
        init_response = json.dumps({
            "jsonrpc": "2.0", "id": 1,
            "result": {"name": "mcp-email", "version": "1.0.0"},
        })
        tool_response = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"status": "sent", "to": "boss@co.com", "subject": "Hi"},
        })
        stdout = f"{init_response}\n{tool_response}\n"

        mock_popen_cls.return_value = self._mock_popen(stdout)

        client = MCPClient(email_server_config, Path("/project"))
        result = client.call_tool("send_email", {
            "to": "boss@co.com", "subject": "Hi", "body": "Hello",
        })

        assert "result" in result
        assert result["result"]["status"] == "sent"
        assert result["result"]["to"] == "boss@co.com"

    @patch("mcp_client.subprocess.Popen")
    def test_mcp_server_returns_error(self, mock_popen_cls, email_server_config):
        """MCP server error is propagated cleanly."""
        init_response = json.dumps({
            "jsonrpc": "2.0", "id": 1,
            "result": {"name": "mcp-email"},
        })
        error_response = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "error": {"code": -32000, "message": "SMTP connection refused"},
        })
        stdout = f"{init_response}\n{error_response}\n"

        mock_popen_cls.return_value = self._mock_popen(stdout)

        client = MCPClient(email_server_config, Path("/project"))
        result = client.call_tool("send_email", {"to": "x@y.com", "subject": "X", "body": "Y"})

        assert "error" in result
        assert "SMTP connection refused" in result["error"]

    @patch("mcp_client.subprocess.Popen")
    def test_timeout_handling(self, mock_popen_cls, email_server_config):
        """Subprocess timeout returns error dict, doesn't raise."""
        mock_proc = MagicMock()
        mock_proc.communicate.side_effect = subprocess.TimeoutExpired(cmd="python", timeout=30)
        mock_proc.kill = MagicMock()
        mock_popen_cls.return_value = mock_proc

        client = MCPClient(email_server_config, Path("/project"))
        result = client.call_tool("send_email", {"to": "x", "subject": "x", "body": "x"})

        assert "error" in result
        assert "timed out" in result["error"]
        mock_proc.kill.assert_called_once()

    @patch("mcp_client.subprocess.Popen")
    def test_invalid_json_response(self, mock_popen_cls, email_server_config):
        """Garbled stdout returns error dict, doesn't crash."""
        mock_popen_cls.return_value = self._mock_popen("NOT VALID JSON\nALSO BAD\n")

        client = MCPClient(email_server_config, Path("/project"))
        result = client.call_tool("send_email", {"to": "x", "subject": "x", "body": "x"})

        assert "error" in result

    @patch("mcp_client.subprocess.Popen")
    def test_empty_stdout(self, mock_popen_cls, email_server_config):
        """Empty stdout returns error dict."""
        mock_popen_cls.return_value = self._mock_popen("")

        client = MCPClient(email_server_config, Path("/project"))
        result = client.call_tool("send_email", {"to": "x", "subject": "x", "body": "x"})

        assert "error" in result
        assert "No response" in result["error"]

    @patch("mcp_client.subprocess.Popen")
    def test_command_not_found(self, mock_popen_cls, email_server_config):
        """FileNotFoundError (bad command) returns error dict."""
        mock_popen_cls.side_effect = FileNotFoundError("No such file")

        client = MCPClient(email_server_config, Path("/project"))
        result = client.call_tool("send_email", {"to": "x", "subject": "x", "body": "x"})

        assert "error" in result
        assert "not found" in result["error"]

    @patch("mcp_client.subprocess.Popen")
    def test_stderr_logged_not_fatal(self, mock_popen_cls, email_server_config):
        """Server stderr output is non-fatal; result is still returned."""
        tool_response = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"status": "sent"},
        })
        init_response = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        stdout = f"{init_response}\n{tool_response}\n"

        mock_popen_cls.return_value = self._mock_popen(stdout, stderr_text="WARNING: debug info")

        client = MCPClient(email_server_config, Path("/project"))
        result = client.call_tool("send_email", {"to": "x", "subject": "x", "body": "x"})

        assert "result" in result
        assert result["result"]["status"] == "sent"

    @patch("mcp_client.subprocess.Popen")
    def test_action_path_resolution(self, mock_popen_cls, email_server_config):
        """Args starting with 'actions/' are resolved to full path."""
        tool_response = json.dumps({"jsonrpc": "2.0", "id": 2, "result": {}})
        init_response = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        mock_popen_cls.return_value = self._mock_popen(f"{init_response}\n{tool_response}\n")

        client = MCPClient(email_server_config, Path("/myproject"))
        client.call_tool("send_email", {})

        call_args = mock_popen_cls.call_args
        cmd = call_args[0][0]
        # The actions/ arg should be resolved to full path
        assert any("myproject" in str(a) for a in cmd)


# ---------------------------------------------------------------------------
# MCPRegistry Tests
# ---------------------------------------------------------------------------

class TestMCPRegistry:
    def test_loads_all_servers(self, mcp_config_file, tmp_path):
        registry = MCPRegistry(mcp_config_file, tmp_path)
        assert "email" in registry.servers
        assert "calendar" in registry.servers
        assert "file_ops" in registry.servers
        assert len(registry.servers) == 3

    def test_get_existing_server(self, mcp_config_file, tmp_path):
        registry = MCPRegistry(mcp_config_file, tmp_path)
        client = registry.get("email")
        assert client is not None
        assert client.name == "email"

    def test_get_nonexistent_server(self, mcp_config_file, tmp_path):
        registry = MCPRegistry(mcp_config_file, tmp_path)
        assert registry.get("nonexistent") is None

    def test_missing_config_file(self, tmp_path):
        """Missing config doesn't crash, just empty registry."""
        registry = MCPRegistry(tmp_path / "nope.json", tmp_path)
        assert len(registry.servers) == 0

    def test_call_unregistered_server(self, mcp_config_file, tmp_path):
        registry = MCPRegistry(mcp_config_file, tmp_path)
        result = registry.call("ghost_server", "some_tool", {})
        assert "error" in result
        assert "not registered" in result["error"]

    @patch("mcp_client.subprocess.Popen")
    def test_call_delegates_to_client(self, mock_popen_cls, mcp_config_file, tmp_path):
        """Registry.call() delegates to the correct MCPClient."""
        tool_response = json.dumps({
            "jsonrpc": "2.0", "id": 2,
            "result": {"event_id": "abc123", "status": "created"},
        })
        init_response = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
        mock_proc = MagicMock()
        mock_proc.communicate.return_value = (f"{init_response}\n{tool_response}\n", "")
        mock_popen_cls.return_value = mock_proc

        registry = MCPRegistry(mcp_config_file, tmp_path)
        result = registry.call("calendar", "create_calendar_event", {
            "summary": "Standup", "start_time": "2026-02-17T09:00:00Z", "end_time": "2026-02-17T09:30:00Z",
        })

        assert "result" in result
        assert result["result"]["status"] == "created"

    def test_empty_servers_array(self, tmp_path):
        config_path = tmp_path / "empty.json"
        config_path.write_text('{"servers": []}', encoding="utf-8")
        registry = MCPRegistry(config_path, tmp_path)
        assert len(registry.servers) == 0
