"""
File Operations MCP Server — Bronze tier.
Provides read/write/list within allowed paths via stdio JSON-RPC.
Per CONSTITUTION.md Section 8.
"""

import json
import sys
from pathlib import Path

# Allowed paths (relative to project root). Resolved at startup.
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ALLOWED_PATHS = [
    PROJECT_ROOT / "vault",
    PROJECT_ROOT / "data",
]

SERVER_INFO = {"name": "file_ops", "version": "1.0.0"}

TOOLS = [
    {
        "name": "read_file",
        "description": "Read the contents of a text file within allowed paths.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path relative to project root (e.g. vault/inbox/event.md)",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Write content to a file within allowed paths.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Path relative to project root",
                },
                "content": {"type": "string", "description": "Content to write"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "list_files",
        "description": "List files in a directory within allowed paths.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Directory path relative to project root",
                },
                "pattern": {
                    "type": "string",
                    "description": "Glob pattern (default: *)",
                },
            },
            "required": ["path"],
        },
    },
]


def _is_allowed(path: Path) -> bool:
    """Check if resolved path is inside an allowed directory."""
    resolved = path.resolve()
    return any(
        str(resolved).startswith(str(a)) for a in ALLOWED_PATHS
    )


def _resolve(rel: str) -> Path:
    return (PROJECT_ROOT / rel).resolve()


def handle_read_file(args: dict) -> dict:
    path = _resolve(args["path"])
    if not _is_allowed(path):
        return {"error": f"Path outside allowed directories: {args['path']}"}
    if not path.exists():
        return {"error": f"File not found: {args['path']}"}
    try:
        return {"content": path.read_text(encoding="utf-8")}
    except Exception as e:
        return {"error": str(e)}


def handle_write_file(args: dict) -> dict:
    path = _resolve(args["path"])
    if not _is_allowed(path):
        return {"error": f"Path outside allowed directories: {args['path']}"}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(args["content"], encoding="utf-8")
        return {"status": "written", "path": args["path"]}
    except Exception as e:
        return {"error": str(e)}


def handle_list_files(args: dict) -> dict:
    path = _resolve(args["path"])
    if not _is_allowed(path):
        return {"error": f"Path outside allowed directories: {args['path']}"}
    if not path.is_dir():
        return {"error": f"Not a directory: {args['path']}"}
    pattern = args.get("pattern", "*")
    files = sorted(str(f.relative_to(path)) for f in path.glob(pattern) if f.is_file())
    return {"files": files}


HANDLERS = {
    "read_file": handle_read_file,
    "write_file": handle_write_file,
    "list_files": handle_list_files,
}


# ---------------------------------------------------------------------------
# JSON-RPC / MCP protocol handler
# ---------------------------------------------------------------------------

def handle_request(request: dict) -> dict | None:
    method = request.get("method", "")
    req_id = request.get("id")
    params = request.get("params", {})

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "notifications/initialized":
        return None  # notification — no response

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments", {})
        handler = HANDLERS.get(tool_name)
        if not handler:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
            }
        result = handler(tool_args)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(result)}],
                "isError": "error" in result,
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main():
    """Run as stdio MCP server."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
            response = handle_request(request)
            if response is not None:
                sys.stdout.write(json.dumps(response) + "\n")
                sys.stdout.flush()
        except json.JSONDecodeError:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
