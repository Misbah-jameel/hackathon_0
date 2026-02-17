"""
MCP Email Server — Send emails via SMTP (always gated).
Silver tier action server. See CONSTITUTION.md Section 7.

This is a stdio JSON-RPC MCP server that provides email sending capability.
ALL email sends require human approval (gated action).

Environment variables:
  EMAIL_SMTP_HOST     (default: smtp.gmail.com)
  EMAIL_SMTP_PORT     (default: 587)
  EMAIL_ADDRESS       (sender address)
  EMAIL_PASSWORD      (app password for Gmail)
"""

import json
import logging
import os
import smtplib
import sys
from datetime import datetime, timezone
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

logger = logging.getLogger(__name__)


def handle_request(request: dict) -> dict:
    """Handle a JSON-RPC request."""
    method = request.get("method", "")
    req_id = request.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "name": "mcp-email",
                "version": "1.0.0",
                "description": "Email sending via SMTP (always gated)",
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": [
                {
                    "name": "send_email",
                    "description": (
                        "Send an email via SMTP. ALWAYS GATED — requires human approval. "
                        "The orchestrator must create a gated decision and wait for approval "
                        "before calling this tool."
                    ),
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "to": {
                                "type": "string",
                                "description": "Recipient email address",
                            },
                            "subject": {
                                "type": "string",
                                "description": "Email subject line",
                            },
                            "body": {
                                "type": "string",
                                "description": "Email body (plain text)",
                            },
                            "cc": {
                                "type": "string",
                                "description": "CC recipients (comma-separated, optional)",
                            },
                        },
                        "required": ["to", "subject", "body"],
                    },
                },
            ],
        }

    if method == "tools/call":
        params = request.get("params", {})
        tool_name = params.get("name", "")
        args = params.get("arguments", {})

        if tool_name == "send_email":
            return _send_email(req_id, args)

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


def _send_email(req_id, args: dict) -> dict:
    """Send an email via SMTP."""
    smtp_host = os.environ.get("EMAIL_SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.environ.get("EMAIL_SMTP_PORT", "587"))
    sender = os.environ.get("EMAIL_ADDRESS", "")
    password = os.environ.get("EMAIL_PASSWORD", "")

    if not sender or not password:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {
                "code": -32000,
                "message": "EMAIL_ADDRESS and EMAIL_PASSWORD not configured",
            },
        }

    to_addr = args.get("to", "")
    subject = args.get("subject", "")
    body = args.get("body", "")
    cc = args.get("cc", "")

    if not to_addr or not subject:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32602, "message": "Missing required: to, subject"},
        }

    try:
        msg = MIMEMultipart()
        msg["From"] = sender
        msg["To"] = to_addr
        msg["Subject"] = subject
        if cc:
            msg["Cc"] = cc
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP(smtp_host, smtp_port) as server:
            server.starttls()
            server.login(sender, password)
            recipients = [to_addr] + ([c.strip() for c in cc.split(",")] if cc else [])
            server.send_message(msg, from_addr=sender, to_addrs=recipients)

        timestamp = datetime.now(timezone.utc).isoformat()
        logger.info(f"Email sent to {to_addr}: {subject}")

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "status": "sent",
                "to": to_addr,
                "subject": subject,
                "timestamp": timestamp,
                "message": f"Email sent successfully to {to_addr}",
            },
        }

    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32000, "message": f"SMTP error: {e}"},
        }


def main():
    """Run as stdio MCP server."""
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    logger.info("MCP Email server started (gated)")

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
