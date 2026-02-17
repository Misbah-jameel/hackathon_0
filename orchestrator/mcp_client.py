"""
MCP Client — Communicates with MCP action servers via subprocess stdio.
Handles launching MCP servers, sending JSON-RPC requests, and reading responses.

Per CONSTITUTION.md Section 8, all MCP actions are logged.
"""

import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class MCPClient:
    """Client that communicates with an MCP server over stdio JSON-RPC."""

    def __init__(self, server_config: dict, project_root: Path):
        self.name = server_config["name"]
        self.command = server_config["command"]
        self.args = server_config.get("args", [])
        self.safety_level = server_config.get("safety_level", "gated")
        self.project_root = project_root
        self._req_id = 0

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def call_tool(self, tool_name: str, arguments: dict) -> dict:
        """Launch the MCP server, call a tool, and return the result.

        Returns dict with either 'result' or 'error' key.
        """
        cmd = [self.command] + [
            str(self.project_root / a) if a.startswith("actions/") else a
            for a in self.args
        ]

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(self.project_root),
                text=True,
            )

            # Send initialize
            init_req = json.dumps({
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "initialize",
            }) + "\n"

            # Send tool call
            tool_req = json.dumps({
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": arguments,
                },
            }) + "\n"

            stdout, stderr = proc.communicate(
                input=init_req + tool_req,
                timeout=30,
            )

            if stderr:
                logger.debug(f"MCP {self.name} stderr: {stderr.strip()}")

            # Parse responses — take the last valid JSON line (tool call result)
            lines = [l.strip() for l in stdout.strip().split("\n") if l.strip()]
            if not lines:
                return {"error": f"No response from MCP server '{self.name}'"}

            last_response = json.loads(lines[-1])

            if "error" in last_response:
                return {"error": last_response["error"].get("message", str(last_response["error"]))}

            return {"result": last_response.get("result", {})}

        except subprocess.TimeoutExpired:
            proc.kill()
            return {"error": f"MCP server '{self.name}' timed out"}
        except FileNotFoundError:
            return {"error": f"Cannot launch MCP server '{self.name}': command '{self.command}' not found"}
        except Exception as e:
            return {"error": f"MCP client error for '{self.name}': {e}"}


class MCPRegistry:
    """Manages all registered MCP servers from config/mcp_servers.json."""

    def __init__(self, config_path: Path, project_root: Path):
        self.project_root = project_root
        self.servers: dict[str, MCPClient] = {}
        self._load(config_path)

    def _load(self, config_path: Path) -> None:
        if not config_path.exists():
            logger.warning(f"MCP config not found: {config_path}")
            return

        with open(config_path, encoding="utf-8") as f:
            data = json.load(f)

        for server_def in data.get("servers", []):
            name = server_def["name"]
            self.servers[name] = MCPClient(server_def, self.project_root)
            logger.info(f"Registered MCP server: {name} (safety={server_def.get('safety_level')})")

    def get(self, name: str) -> MCPClient | None:
        return self.servers.get(name)

    def call(self, server_name: str, tool_name: str, arguments: dict) -> dict:
        """Call a tool on a named MCP server. Returns result dict."""
        client = self.get(server_name)
        if not client:
            return {"error": f"MCP server '{server_name}' not registered"}
        return client.call_tool(tool_name, arguments)
