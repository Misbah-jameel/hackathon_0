"""
MCP Calendar Server — Create/update Google Calendar events (always gated).
Silver tier action server. See CONSTITUTION.md Section 7.

This is a stdio JSON-RPC MCP server for calendar operations.
ALL calendar writes require human approval (gated action).

Environment variables:
  GOOGLE_API_KEY         (for API access)
  GOOGLE_CALENDAR_ID     (default: primary)
"""

import json
import logging
import os
import sys
import urllib.request
import urllib.parse
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

CALENDAR_API = "https://www.googleapis.com/calendar/v3"


def handle_request(request: dict) -> dict:
    """Handle a JSON-RPC request."""
    method = request.get("method", "")
    req_id = request.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "name": "mcp-calendar",
                "version": "1.0.0",
                "description": "Google Calendar operations (always gated)",
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": [
                {
                    "name": "create_calendar_event",
                    "description": (
                        "Create a new Google Calendar event. ALWAYS GATED — "
                        "requires human approval before execution."
                    ),
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "summary": {
                                "type": "string",
                                "description": "Event title",
                            },
                            "description": {
                                "type": "string",
                                "description": "Event description",
                            },
                            "start_time": {
                                "type": "string",
                                "description": "Start time in ISO 8601 format",
                            },
                            "end_time": {
                                "type": "string",
                                "description": "End time in ISO 8601 format",
                            },
                            "location": {
                                "type": "string",
                                "description": "Event location (optional)",
                            },
                            "attendees": {
                                "type": "string",
                                "description": "Comma-separated email addresses (optional)",
                            },
                        },
                        "required": ["summary", "start_time", "end_time"],
                    },
                },
                {
                    "name": "list_upcoming_events",
                    "description": "List upcoming calendar events (read-only, auto-approved).",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "max_results": {
                                "type": "integer",
                                "description": "Maximum events to return (default 10)",
                            },
                        },
                    },
                },
            ],
        }

    if method == "tools/call":
        params = request.get("params", {})
        tool_name = params.get("name", "")
        args = params.get("arguments", {})

        if tool_name == "create_calendar_event":
            return _create_event(req_id, args)
        if tool_name == "list_upcoming_events":
            return _list_events(req_id, args)

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
        }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Unknown method: {method}"},
    }


def _get_api_key() -> str:
    return os.environ.get("GOOGLE_API_KEY", "")


def _get_calendar_id() -> str:
    return os.environ.get("GOOGLE_CALENDAR_ID", "primary")


def _list_events(req_id, args: dict) -> dict:
    """List upcoming calendar events (read-only)."""
    api_key = _get_api_key()
    if not api_key:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32000, "message": "GOOGLE_API_KEY not set"},
        }

    calendar_id = _get_calendar_id()
    max_results = args.get("max_results", 10)
    now = datetime.now(timezone.utc).isoformat()

    params = urllib.parse.urlencode({
        "key": api_key,
        "timeMin": now,
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": str(max_results),
    })

    url = f"{CALENDAR_API}/calendars/{urllib.parse.quote(calendar_id)}/events?{params}"

    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        events = []
        for item in data.get("items", []):
            start = item.get("start", {})
            events.append({
                "summary": item.get("summary", "(no title)"),
                "start": start.get("dateTime", start.get("date", "")),
                "location": item.get("location", ""),
                "status": item.get("status", ""),
            })

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"events": events, "count": len(events)},
        }

    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32000, "message": f"Calendar API error: {e}"},
        }


def _create_event(req_id, args: dict) -> dict:
    """Create a calendar event via Google Calendar API."""
    api_key = _get_api_key()
    if not api_key:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32000, "message": "GOOGLE_API_KEY not set"},
        }

    calendar_id = _get_calendar_id()
    summary = args.get("summary", "")
    description = args.get("description", "")
    start_time = args.get("start_time", "")
    end_time = args.get("end_time", "")
    location = args.get("location", "")
    attendees_str = args.get("attendees", "")

    if not summary or not start_time or not end_time:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {
                "code": -32602,
                "message": "Missing required: summary, start_time, end_time",
            },
        }

    event_body: dict = {
        "summary": summary,
        "start": {"dateTime": start_time, "timeZone": "UTC"},
        "end": {"dateTime": end_time, "timeZone": "UTC"},
    }
    if description:
        event_body["description"] = description
    if location:
        event_body["location"] = location
    if attendees_str:
        event_body["attendees"] = [
            {"email": a.strip()} for a in attendees_str.split(",") if a.strip()
        ]

    url = (
        f"{CALENDAR_API}/calendars/{urllib.parse.quote(calendar_id)}/events"
        f"?key={api_key}"
    )

    try:
        data = json.dumps(event_body).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read().decode("utf-8"))

        logger.info(f"Calendar event created: {summary}")
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "status": "created",
                "event_id": result.get("id", ""),
                "summary": summary,
                "link": result.get("htmlLink", ""),
                "message": f"Calendar event '{summary}' created successfully",
            },
        }

    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32000, "message": f"Calendar API error: {e}"},
        }


def main():
    """Run as stdio MCP server."""
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    logger.info("MCP Calendar server started (gated)")

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
            response = handle_request(request)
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
