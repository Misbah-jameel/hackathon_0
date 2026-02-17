"""
Orchestrator — Main entry point for the AI Employee system.
Per CONSTITUTION.md Section 7.

Supports three LLM providers:
  --provider gemini    FREE (needs GOOGLE_API_KEY from aistudio.google.com)
  --provider ollama    FREE + LOCAL (needs Ollama running, no API key)
  --provider anthropic PAID (needs ANTHROPIC_API_KEY)
"""

import argparse
import json
import logging
import sys
import time
import yaml
from datetime import datetime, timezone
from pathlib import Path

# Allow imports from orchestrator package
sys.path.insert(0, str(Path(__file__).parent))

from tools.vault_tools import (
    read_vault_state,
    write_task,
    write_decision,
    write_log_entry,
    update_frontmatter_status,
    VaultState,
)
from providers import create_provider
from mcp_client import MCPRegistry

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Tool definitions exposed to the LLM during reasoning
# ---------------------------------------------------------------------------

TOOLS = [
    {
        "name": "create_task",
        "description": (
            "Create a new task file in vault/tasks/ from an inbox event. "
            "Use this when a new inbox event needs to be tracked as work."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Short imperative task title (used in filename)",
                },
                "description": {
                    "type": "string",
                    "description": "Full task description with context and acceptance criteria",
                },
                "source_event": {
                    "type": "string",
                    "description": "ID of the triggering inbox event",
                },
                "tags": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Relevant tags for categorization",
                },
            },
            "required": ["title", "description"],
        },
    },
    {
        "name": "create_decision",
        "description": (
            "Propose an action. Use safety_level='auto' for safe actions "
            "(file reads, summaries) or 'gated' for actions that need human "
            "approval (emails, external writes)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Decision title"},
                "summary": {"type": "string", "description": "What this decision proposes"},
                "reasoning": {"type": "string", "description": "Why this action should be taken"},
                "action_type": {
                    "type": "string",
                    "description": "Action category: summarize, file_write, web_search, send_email, etc.",
                },
                "action_details": {
                    "type": "object",
                    "description": "Key-value parameters for the action",
                },
                "related_task": {"type": "string", "description": "Task ID this relates to"},
                "safety_level": {
                    "type": "string",
                    "enum": ["auto", "gated"],
                    "description": "auto = execute immediately, gated = wait for human approval",
                },
                "risk_reversible": {"type": "boolean"},
                "risk_external_impact": {"type": "boolean"},
                "risk_confidence": {
                    "type": "string",
                    "enum": ["low", "medium", "high"],
                },
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["title", "summary", "reasoning", "action_type", "safety_level"],
        },
    },
    {
        "name": "update_task_status",
        "description": "Update the status of an existing task.",
        "input_schema": {
            "type": "object",
            "properties": {
                "task_id": {"type": "string", "description": "e.g. TASK-001"},
                "new_status": {
                    "type": "string",
                    "enum": ["pending", "in_progress", "blocked", "completed", "rejected"],
                },
                "note": {"type": "string", "description": "Reason for the change"},
            },
            "required": ["task_id", "new_status"],
        },
    },
    {
        "name": "log_thought",
        "description": "Write a reasoning note or observation to today's log.",
        "input_schema": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "Log message"},
                "level": {
                    "type": "string",
                    "enum": ["info", "warning", "error"],
                    "description": "Severity level (default: info)",
                },
            },
            "required": ["message"],
        },
    },
    {
        "name": "mark_event_processed",
        "description": "Mark an inbox event as processed after creating a task or decision for it.",
        "input_schema": {
            "type": "object",
            "properties": {
                "event_id": {"type": "string", "description": "Event ID to mark processed"},
            },
            "required": ["event_id"],
        },
    },
]


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

class Orchestrator:
    """Implements the SCAN -> THINK -> PLAN -> WRITE -> ACT loop."""

    # Map decision action_types to MCP server + tool pairs
    ACTION_MCP_MAP: dict[str, tuple[str, str]] = {
        "send_email": ("email", "send_email"),
        "create_calendar_event": ("calendar", "create_calendar_event"),
        "list_calendar_events": ("calendar", "list_upcoming_events"),
    }

    def __init__(self, vault_path: Path, config: dict, provider_name: str = "gemini"):
        self.vault_path = vault_path
        self.config = config
        self.provider = create_provider(provider_name, config)
        self.provider_name = provider_name
        self.system_prompt = self._load_system_prompt()
        self.safety_rules = self._load_safety_rules()
        self.mcp_registry = MCPRegistry(
            config_path=vault_path.parent / "config" / "mcp_servers.json",
            project_root=vault_path.parent,
        )

    # -- Setup helpers -------------------------------------------------------

    def _load_system_prompt(self) -> str:
        prompt_path = Path(__file__).parent / "prompts" / "system.md"
        if prompt_path.exists():
            return prompt_path.read_text(encoding="utf-8")
        return "You are an AI Employee. Follow CONSTITUTION.md."

    def _load_safety_rules(self) -> dict:
        rules_path = self.vault_path.parent / "config" / "safety_rules.yaml"
        if rules_path.exists():
            with open(rules_path, encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        return {"default_safety_level": "gated"}

    # -- Context building ----------------------------------------------------

    def _build_context(self, state: VaultState) -> str:
        """Assemble vault state into a context message for the LLM."""
        parts: list[str] = []

        approved_ids = state.approved_decision_ids
        for dec in state.pending_decisions:
            if dec.id in approved_ids:
                parts.append(
                    f"## APPROVED DECISION — Execute Now\n**ID:** {dec.id}\n\n{dec.body}"
                )

        for task in state.active_tasks:
            parts.append(f"## Active Task: {task.id}\n\n{task.body}")

        for event in state.pending_events:
            parts.append(f"## New Inbox Event: {event.id}\n\n{event.body}")

        for name, mem in state.memory.items():
            body = mem.body.strip()
            if body:
                parts.append(f"## Memory — {name}\n\n{body[:500]}")

        if not parts:
            return "No new events, tasks, or decisions require attention. The vault is idle."

        return "\n\n---\n\n".join(parts)

    # -- Tool execution ------------------------------------------------------

    def _handle_tool_call(
        self, tool_name: str, tool_input: dict, state: VaultState
    ) -> str:
        """Execute a single tool call; return a text result."""
        try:
            if tool_name == "create_task":
                task_id, path = write_task(
                    self.vault_path,
                    title=tool_input["title"],
                    description=tool_input["description"],
                    source_event=tool_input.get("source_event", ""),
                    tags=tool_input.get("tags"),
                )
                write_log_entry(self.vault_path, f"Created {task_id}: {tool_input['title']}")
                return f"Created {task_id} at {path.name}"

            if tool_name == "create_decision":
                dec_id, path = write_decision(
                    self.vault_path,
                    title=tool_input["title"],
                    summary=tool_input["summary"],
                    reasoning=tool_input["reasoning"],
                    action_type=tool_input["action_type"],
                    action_details=tool_input.get("action_details"),
                    related_task=tool_input.get("related_task", ""),
                    safety_level=tool_input.get("safety_level", "gated"),
                    risk_reversible=tool_input.get("risk_reversible", True),
                    risk_external_impact=tool_input.get("risk_external_impact", False),
                    risk_confidence=tool_input.get("risk_confidence", "medium"),
                    tags=tool_input.get("tags"),
                )
                write_log_entry(self.vault_path, f"Proposed {dec_id}: {tool_input['title']}")
                return f"Created {dec_id} at {path.name}"

            if tool_name == "update_task_status":
                task_id = tool_input["task_id"]
                new_status = tool_input["new_status"]
                note = tool_input.get("note", "")
                for task in state.tasks:
                    if task.id == task_id:
                        update_frontmatter_status(task.path, new_status, note)
                        write_log_entry(self.vault_path, f"Updated {task_id} -> {new_status}")
                        return f"Updated {task_id} to {new_status}"
                return f"Task {task_id} not found"

            if tool_name == "log_thought":
                write_log_entry(
                    self.vault_path,
                    tool_input["message"],
                    level=tool_input.get("level", "info"),
                )
                return "Logged"

            if tool_name == "mark_event_processed":
                event_id = tool_input["event_id"]
                for event in state.inbox_events:
                    if event.id == event_id:
                        update_frontmatter_status(event.path, "processed")
                        write_log_entry(self.vault_path, f"Marked {event_id} as processed")
                        return f"Marked {event_id} as processed"
                return f"Event {event_id} not found"

            return f"Unknown tool: {tool_name}"

        except Exception as e:
            error_msg = f"Tool {tool_name} failed: {e}"
            write_log_entry(self.vault_path, error_msg, level="error")
            return error_msg

    # -- Approval execution --------------------------------------------------

    def _extract_action_details(self, decision) -> dict:
        """Extract action_details from a decision file's body.

        Looks for key-value pairs under '## Proposed Action' section.
        """
        details: dict = {}
        # Try frontmatter first
        fm_details = decision.frontmatter.get("action_details")
        if isinstance(fm_details, dict):
            return fm_details

        # Parse from body: lines like "- **key:** value"
        import re
        in_action_section = False
        for line in decision.body.split("\n"):
            if line.strip().startswith("## Proposed Action"):
                in_action_section = True
                continue
            if in_action_section and line.strip().startswith("## "):
                break
            if in_action_section:
                match = re.match(r"- \*\*(.+?):\*\*\s*(.+)", line.strip())
                if match:
                    key = match.group(1).strip().lower().replace(" ", "_")
                    val = match.group(2).strip()
                    if key != "type":
                        details[key] = val
        return details

    def _execute_approved_decisions(self, state: VaultState) -> list[str]:
        results: list[str] = []
        approved_ids = state.approved_decision_ids
        blocked = set(self.safety_rules.get("blocked_actions", []))

        for decision in state.pending_decisions:
            if decision.id not in approved_ids:
                continue

            action_type = decision.frontmatter.get("action_type", "unknown")
            if action_type in blocked:
                write_log_entry(
                    self.vault_path,
                    f"BLOCKED: {decision.id} action '{action_type}'",
                    level="warning",
                )
                results.append(f"{decision.id}: BLOCKED")
                continue

            write_log_entry(self.vault_path, f"Executing approved {decision.id}: {action_type}")

            # Check if this action has an MCP server mapping
            mcp_mapping = self.ACTION_MCP_MAP.get(action_type)
            if mcp_mapping:
                server_name, tool_name = mcp_mapping
                action_details = self._extract_action_details(decision)
                write_log_entry(
                    self.vault_path,
                    f"Calling MCP server '{server_name}' tool '{tool_name}' "
                    f"with args: {json.dumps(action_details, default=str)[:200]}",
                )
                mcp_result = self.mcp_registry.call(server_name, tool_name, action_details)

                if "error" in mcp_result:
                    write_log_entry(
                        self.vault_path,
                        f"MCP FAILED for {decision.id}: {mcp_result['error']}",
                        level="error",
                    )
                    update_frontmatter_status(
                        decision.path, "blocked",
                        f"MCP execution failed: {mcp_result['error']}",
                    )
                    results.append(f"{decision.id}: MCP FAILED ({mcp_result['error']})")
                    continue

                write_log_entry(
                    self.vault_path,
                    f"MCP SUCCESS for {decision.id}: {json.dumps(mcp_result['result'], default=str)[:300]}",
                )
                update_frontmatter_status(
                    decision.path, "completed",
                    f"Executed via MCP server '{server_name}'. Result: {json.dumps(mcp_result['result'], default=str)[:200]}",
                )
                msg = f"{decision.id}: Executed via MCP ({action_type})"
            else:
                # Non-MCP actions (e.g. summarize, vault_write) — mark complete
                update_frontmatter_status(
                    decision.path, "completed",
                    f"Executed after human approval. Action: {action_type}",
                )
                msg = f"{decision.id}: Executed ({action_type})"

            results.append(msg)
            write_log_entry(self.vault_path, msg)

        return results

    # -- Main cycle ----------------------------------------------------------

    def run_cycle(self) -> dict:
        cycle_start = datetime.now(timezone.utc)
        write_log_entry(self.vault_path, f"=== Cycle started (provider={self.provider_name}) ===")

        # SCAN
        write_log_entry(self.vault_path, "Phase: SCANNING")
        state = read_vault_state(self.vault_path)

        # ACT on approved decisions
        write_log_entry(self.vault_path, "Phase: ACTING on approvals")
        approval_results = self._execute_approved_decisions(state)
        if approval_results:
            state = read_vault_state(self.vault_path)

        # Build context
        context = self._build_context(state)
        if "vault is idle" in context.lower():
            write_log_entry(self.vault_path, "Vault idle.")
            return {"status": "idle", "actions": approval_results}

        # THINK via provider
        write_log_entry(self.vault_path, f"Phase: THINKING ({self.provider_name})")

        user_message = (
            "Process the following vault state. Create tasks for new events, "
            "propose decisions where appropriate, and update statuses.\n\n"
            + context
        )

        # The provider handles the full tool-use loop
        # We wrap _handle_tool_call to capture the current state
        current_state = [state]  # mutable ref for closure

        def tool_handler(name: str, args: dict) -> str:
            result = self._handle_tool_call(name, args, current_state[0])
            current_state[0] = read_vault_state(self.vault_path)
            return result

        llm_result = self.provider.reason(
            system_prompt=self.system_prompt,
            user_message=user_message,
            tools=TOOLS,
            tool_handler=tool_handler,
        )

        # Log LLM text responses
        for text in llm_result.text_responses:
            write_log_entry(self.vault_path, f"LLM: {text[:300]}")

        actions_taken = list(approval_results) + llm_result.tool_calls_made

        elapsed = (datetime.now(timezone.utc) - cycle_start).total_seconds()
        write_log_entry(
            self.vault_path,
            f"=== Cycle complete ({elapsed:.1f}s, {len(actions_taken)} actions) ===",
        )
        return {
            "status": "completed",
            "actions": actions_taken,
            "elapsed_seconds": elapsed,
        }

    def run(self, once: bool = False, interval: int = 30) -> dict | None:
        mode = "once" if once else "loop"
        logger.info(f"Orchestrator starting (provider={self.provider_name}, mode={mode})")
        write_log_entry(self.vault_path, f"Orchestrator started ({self.provider_name}, {mode})")

        while True:
            try:
                result = self.run_cycle()
                logger.info(
                    "Cycle: %s (%d actions)",
                    result["status"],
                    len(result.get("actions", [])),
                )
                if once:
                    return result
            except KeyboardInterrupt:
                write_log_entry(self.vault_path, "Orchestrator stopped by user")
                logger.info("Stopped by user")
                break
            except Exception as exc:
                logger.exception("Cycle error")
                write_log_entry(self.vault_path, f"Cycle error: {exc}", level="error")
                if once:
                    return {"status": "error", "error": str(exc), "actions": []}

            time.sleep(interval)

        return None


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def load_config(config_path: Path) -> dict:
    if config_path.exists():
        with open(config_path, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


def main():
    parser = argparse.ArgumentParser(
        description="AI Employee Orchestrator",
        epilog=(
            "Provider options:\n"
            "  gemini    FREE — set GOOGLE_API_KEY (get at aistudio.google.com/apikey)\n"
            "  ollama    FREE — run 'ollama serve' locally, no API key needed\n"
            "  anthropic PAID — set ANTHROPIC_API_KEY\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--provider", type=str, default="gemini",
        choices=["gemini", "ollama", "anthropic"],
        help="LLM provider (default: gemini — free)",
    )
    parser.add_argument("--once", action="store_true", help="Single cycle then exit")
    parser.add_argument("--interval", type=int, default=30, help="Loop interval (seconds)")
    parser.add_argument("--vault", type=str, default="./vault", help="Vault directory path")
    parser.add_argument("--config", type=str, default="./config/settings.yaml", help="Config path")
    parser.add_argument("--verbose", action="store_true", help="Debug logging")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    config = load_config(Path(args.config))
    vault_path = Path(args.vault)

    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (vault_path / subdir).mkdir(parents=True, exist_ok=True)

    orchestrator = Orchestrator(
        vault_path=vault_path,
        config=config,
        provider_name=args.provider,
    )
    interval = args.interval or config.get("orchestrator", {}).get("poll_interval_seconds", 30)
    result = orchestrator.run(once=args.once, interval=interval)

    if args.once and result:
        print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
