"""
Web Search MCP Server — Bronze tier.
Provides basic web search via DuckDuckGo Instant Answer API.
Per CONSTITUTION.md Section 8.
"""

import json
import sys
import urllib.request
import urllib.parse

ALLOWED_DOMAINS = ["google.com", "wikipedia.org", "github.com", "stackoverflow.com"]
SERVER_INFO = {"name": "web_search", "version": "1.0.0"}

TOOLS = [
    {
        "name": "web_search",
        "description": "Search the web using DuckDuckGo Instant Answers. Returns a summary.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "fetch_url",
        "description": "Fetch the text content of a URL (allowed domains only).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Full URL to fetch",
                },
            },
            "required": ["url"],
        },
    },
]


def _is_domain_allowed(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname or ""
        return any(host.endswith(d) for d in ALLOWED_DOMAINS)
    except Exception:
        return False


def handle_web_search(args: dict) -> dict:
    query = args["query"]
    try:
        encoded = urllib.parse.urlencode({"q": query, "format": "json", "no_html": "1"})
        url = f"https://api.duckduckgo.com/?{encoded}"
        req = urllib.request.Request(url, headers={"User-Agent": "AIEmployee/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        results = []
        if data.get("AbstractText"):
            results.append({"title": data.get("Heading", ""), "text": data["AbstractText"]})
        for topic in data.get("RelatedTopics", [])[:5]:
            if isinstance(topic, dict) and "Text" in topic:
                results.append({"text": topic["Text"], "url": topic.get("FirstURL", "")})

        if not results:
            return {"query": query, "results": [], "note": "No instant answer available."}
        return {"query": query, "results": results}
    except Exception as e:
        return {"error": f"Search failed: {e}"}


def handle_fetch_url(args: dict) -> dict:
    url = args["url"]
    if not _is_domain_allowed(url):
        return {"error": f"Domain not in allow-list. Allowed: {ALLOWED_DOMAINS}"}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AIEmployee/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            content = resp.read().decode("utf-8", errors="replace")
        # Truncate large responses
        if len(content) > 10000:
            content = content[:10000] + "\n\n[... truncated ...]"
        return {"url": url, "content": content}
    except Exception as e:
        return {"error": f"Fetch failed: {e}"}


HANDLERS = {
    "web_search": handle_web_search,
    "fetch_url": handle_fetch_url,
}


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
        return None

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
