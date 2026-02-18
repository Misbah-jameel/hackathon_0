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
import re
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
    append_memory,
    search_memory,
    generate_vault_insights,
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
        "name": "update_memory",
        "description": (
            "Store a learned fact, preference, or contact in long-term memory. "
            "Use this to remember information across cycles."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": ["facts", "preferences", "contacts"],
                    "description": "Memory category: facts, preferences, or contacts",
                },
                "content": {
                    "type": "string",
                    "description": "The information to remember",
                },
                "source": {
                    "type": "string",
                    "description": "Where this info came from (e.g. event ID)",
                },
            },
            "required": ["category", "content"],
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
# Semantic similarity helpers
# ---------------------------------------------------------------------------

def _jaccard_similarity(details_a: dict, details_b: dict) -> float:
    """Jaccard similarity over word tokens extracted from action_detail values.

    Tokenisation:
      - Concatenate all string values from the dict.
      - Lowercase, split on any character that is not alphanumeric / @ . _ + -.
        This preserves email addresses as single tokens, making the recipient
        identity a strong overlap signal without special-casing by field name.
      - Discard tokens shorter than 2 characters (filters lone punctuation).

    Returns a float in [0.0, 1.0].

    Edge cases:
      - Both-empty dicts → 1.0 (identical — but structurally caught upstream
        before this is ever reached, so the value is a safe sentinel).
      - One-empty, one-non-empty → 0.0 (nothing in common).
    """
    def _tokens(d: dict) -> set[str]:
        text = " ".join(str(v) for v in d.values()).lower()
        return {t for t in re.findall(r"[a-z0-9@._+-]+", text) if len(t) >= 2}

    tokens_a = _tokens(details_a)
    tokens_b = _tokens(details_b)

    if not tokens_a and not tokens_b:
        return 1.0
    if not tokens_a or not tokens_b:
        return 0.0

    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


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
                parts.append(f"## Memory — {name}\n\n{body[:2000]}")

        # Add insights summary if any exist
        insights = generate_vault_insights(self.vault_path)
        insight_lines: list[str] = []
        if insights["conflicting_preferences"]:
            for cp in insights["conflicting_preferences"]:
                insight_lines.append(
                    f"- CONFLICT: {cp['older'][:80]} vs {cp['newer'][:80]}"
                )
        if insights["unmatched_recipients"]:
            insight_lines.append(
                f"- Unknown contacts: {', '.join(insights['unmatched_recipients'])} "
                f"(consider saving to memory/contacts)"
            )
        if insights["repeated_failures"]:
            for rf in insights["repeated_failures"]:
                insight_lines.append(
                    f"- {rf['action_type']} has failed {rf['count']}x "
                    f"({', '.join(rf['decision_ids'])})"
                )
        if insight_lines:
            parts.append(
                "## Insights (auto-generated)\n\n" + "\n".join(insight_lines)
            )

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

            if tool_name == "update_memory":
                result = append_memory(
                    self.vault_path,
                    category=tool_input["category"],
                    content=tool_input["content"],
                    source=tool_input.get("source", ""),
                )
                if result.startswith("Already known"):
                    write_log_entry(
                        self.vault_path,
                        f"Memory duplicate rejected ({tool_input['category']}): {tool_input['content'][:80]}",
                        level="info",
                    )
                else:
                    write_log_entry(self.vault_path, f"Memory updated: {tool_input['category']}")
                return result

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

    def _get_memory_context(self, action_type: str, action_details: dict, state: VaultState) -> str:
        """Search memory for context relevant to the action being executed."""
        context_parts: list[str] = []

        # Always include preferences if any exist
        prefs = state.memory.get("preferences")
        if prefs and prefs.body.strip():
            context_parts.append(f"Preferences: {prefs.body.strip()[:500]}")

        if action_type == "send_email":
            contacts = state.memory.get("contacts")
            if contacts and contacts.body.strip():
                # Search for recipient in contacts memory
                recipient = action_details.get("to", action_details.get("recipient", ""))
                if recipient:
                    for line in contacts.body.split("\n"):
                        if recipient.lower() in line.lower():
                            context_parts.append(f"Contact match: {line.strip()}")

        elif action_type == "create_calendar_event":
            facts = state.memory.get("facts")
            if facts and facts.body.strip():
                schedule_keywords = ["meeting", "standup", "calendar", "schedule", "weekly", "daily"]
                for line in facts.body.split("\n"):
                    if any(kw in line.lower() for kw in schedule_keywords):
                        context_parts.append(f"Schedule fact: {line.strip()}")

        return " | ".join(context_parts) if context_parts else ""

    def _check_repeated_failures(self, state: VaultState) -> None:
        """Log warnings when the same action_type has multiple blocked decisions."""
        failure_counts: dict[str, int] = {}
        for dec in state.decisions:
            if dec.status == "blocked":
                action_type = dec.frontmatter.get("action_type", "unknown")
                failure_counts[action_type] = failure_counts.get(action_type, 0) + 1

        for action_type, count in failure_counts.items():
            if count >= 2:
                write_log_entry(
                    self.vault_path,
                    f"ALERT: {action_type} has failed {count} times — "
                    f"check MCP server configuration or credentials",
                    level="warning",
                )

    def _log_insights(self, state: VaultState) -> dict:
        """Generate and log structured vault insights."""
        insights = generate_vault_insights(self.vault_path)

        parts: list[str] = []
        if insights["pending_by_contact"]:
            contacts = ", ".join(
                f"{e['decisions'][0]['to']} ({len(e['decisions'])} pending)"
                for e in insights["pending_by_contact"]
            )
            parts.append(f"Pending by contact: {contacts}")
        if insights["unmatched_recipients"]:
            parts.append(f"Unknown recipients: {', '.join(insights['unmatched_recipients'])}")
        if insights["conflicting_preferences"]:
            parts.append(f"{len(insights['conflicting_preferences'])} conflicting preference(s) detected")
        if insights["repeated_failures"]:
            fails = ", ".join(
                f"{e['action_type']} ({e['count']}x)"
                for e in insights["repeated_failures"]
            )
            parts.append(f"Repeated failures: {fails}")

        if parts:
            summary = " | ".join(parts)
            write_log_entry(
                self.vault_path,
                f"INSIGHTS: {summary}",
                level="info",
            )
        return insights

    def _is_duplicate_decision(self, decision, state: VaultState) -> bool:
        """Check if a completed decision with same action_type and key details exists.

        Two-pass check per candidate (same action_type, status == completed):
          Pass 1 — Structural: exact match on the normalised key=value signature.
          Pass 2 — Semantic:   Jaccard similarity on action-detail value tokens
                               meets or exceeds semantic_duplicate_threshold from
                               safety_rules.yaml (default 0.6).

        Structural always runs first; semantic is skipped when structural fires.
        Threshold 1.0 effectively disables semantic detection.
        """
        action_type = decision.frontmatter.get("action_type", "")
        if not action_type:
            return False
        details = self._extract_action_details(decision)
        # Build a signature from action_type + key detail values
        sig_parts = [action_type]
        for key in sorted(details.keys()):
            sig_parts.append(f"{key}={details[key]}")
        signature = "|".join(sig_parts).lower()

        semantic_threshold = float(
            self.safety_rules.get("semantic_duplicate_threshold", 0.6)
        )

        for other in state.decisions:
            if other.id == decision.id or other.status != "completed":
                continue
            other_type = other.frontmatter.get("action_type", "")
            if other_type != action_type:
                continue
            other_details = self._extract_action_details(other)
            other_parts = [other_type]
            for key in sorted(other_details.keys()):
                other_parts.append(f"{key}={other_details[key]}")
            other_sig = "|".join(other_parts).lower()

            # Pass 1 — structural
            if signature == other_sig:
                return True

            # Pass 2 — semantic
            if _jaccard_similarity(details, other_details) >= semantic_threshold:
                return True

        return False

    def _is_auto_approved(self, decision) -> bool:
        """Return True if this decision can execute without a human approval file.

        Requires BOTH:
          - frontmatter safety_level == "auto"
          - action_type is in auto_approved_actions per safety_rules.yaml
        """
        if decision.frontmatter.get("safety_level") != "auto":
            return False
        action_type = decision.frontmatter.get("action_type", "")
        auto_actions = set(self.safety_rules.get("auto_approved_actions", []))
        return action_type in auto_actions

    def _maybe_complete_task(self, task_id: str) -> str | None:
        """Auto-complete a task when all of its related decisions have resolved.

        Conditions (all must hold):
        - task_id is non-empty and matches an active (pending/in_progress) task.
        - At least one decision in the vault references this task.
        - None of those decisions remain in pending or blocked state.

        Returns the completion log message, or None if no action was taken.
        """
        if not task_id:
            return None

        # Fresh read — the decisions were just written in the current loop iteration.
        current_state = read_vault_state(self.vault_path)

        task = next((t for t in current_state.tasks if t.id == task_id), None)
        if task is None or task.status not in ("pending", "in_progress"):
            return None

        related = [
            d for d in current_state.decisions
            if d.frontmatter.get("related_task") == task_id
        ]
        if not related:
            return None  # No decisions yet — task was not driven to completion by this cycle.

        if any(d.status in ("pending", "blocked") for d in related):
            return None  # At least one decision still unresolved.

        update_frontmatter_status(
            task.path, "completed",
            "Auto-completed: all related decisions resolved",
        )
        msg = f"AUTO-COMPLETED {task_id}: all {len(related)} related decision(s) resolved"
        write_log_entry(self.vault_path, msg)
        return msg

    def _extract_and_save_memory(
        self, decision, action_type: str, action_details: dict
    ) -> None:
        """Auto-extract and persist memory from a successfully executed decision.

        - send_email              → saves recipient to memory/contacts
                                    using format "email: <addr>" (≥20 chars for dedup)
        - create_calendar_event   → saves a preference note when the event
                                    looks recurring (recurrence field set, or
                                    summary contains recurring keywords)
        """
        if action_type == "send_email":
            recipient = action_details.get(
                "to", action_details.get("recipient", "")
            ).strip()
            if not recipient:
                return
            # Prefix ensures the normalized string is ≥20 chars for dedup coverage.
            content = f"email: {recipient}"
            result = append_memory(
                self.vault_path, "contacts", content, source=decision.id
            )
            write_log_entry(
                self.vault_path,
                f"Memory extraction ({decision.id}): contacts — {result[:120]}",
            )

        elif action_type == "create_calendar_event":
            summary = action_details.get(
                "summary", action_details.get("title", "")
            ).strip()
            if not summary:
                return
            recurrence = action_details.get("recurrence", "")
            _recurring_kw = {
                "weekly", "daily", "monthly", "standup", "scrum",
                "sync", "every", "regular", "recurring",
            }
            is_recurring = bool(recurrence) or any(
                kw in summary.lower() for kw in _recurring_kw
            )
            if not is_recurring:
                return
            start_time = action_details.get("start_time", "")
            content = f"Recurring event: {summary}"
            if start_time:
                content += f" at {start_time}"
            result = append_memory(
                self.vault_path, "preferences", content, source=decision.id
            )
            write_log_entry(
                self.vault_path,
                f"Memory extraction ({decision.id}): preferences — {result[:120]}",
            )

    def _execute_approved_decisions(self, state: VaultState) -> list[str]:
        results: list[str] = []
        approved_ids = state.approved_decision_ids
        blocked = set(self.safety_rules.get("blocked_actions", []))

        for decision in state.pending_decisions:
            if decision.id not in approved_ids and not self._is_auto_approved(decision):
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

            # Decision deduplication — skip if identical action already completed
            if self._is_duplicate_decision(decision, state):
                write_log_entry(
                    self.vault_path,
                    f"DUPLICATE SKIPPED: {decision.id} — identical {action_type} already completed",
                    level="warning",
                )
                update_frontmatter_status(
                    decision.path, "rejected",
                    f"Duplicate of already-completed {action_type} decision",
                )
                results.append(f"{decision.id}: DUPLICATE SKIPPED")
                task_msg = self._maybe_complete_task(
                    decision.frontmatter.get("related_task", "")
                )
                if task_msg:
                    results.append(task_msg)
                continue

            write_log_entry(self.vault_path, f"Executing approved {decision.id}: {action_type}")

            # Consult memory for relevant context
            action_details = self._extract_action_details(decision)
            memory_ctx = self._get_memory_context(action_type, action_details, state)
            if memory_ctx:
                write_log_entry(
                    self.vault_path,
                    f"Memory context for {decision.id}: {memory_ctx[:300]}",
                )

            # Check if this action has an MCP server mapping
            mcp_mapping = self.ACTION_MCP_MAP.get(action_type)
            if mcp_mapping:
                server_name, tool_name = mcp_mapping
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

            # Auto-extract memory from the just-completed decision.
            self._extract_and_save_memory(decision, action_type, action_details)

            task_msg = self._maybe_complete_task(
                decision.frontmatter.get("related_task", "")
            )
            if task_msg:
                results.append(task_msg)
            results.append(msg)
            write_log_entry(self.vault_path, msg)

        # Check for repeated failure patterns after processing all decisions
        if results:
            updated_state = read_vault_state(self.vault_path)
            self._check_repeated_failures(updated_state)

        return results

    # -- Main cycle ----------------------------------------------------------

    def run_cycle(self) -> dict:
        cycle_start = datetime.now(timezone.utc)
        write_log_entry(self.vault_path, f"=== Cycle started (provider={self.provider_name}) ===")

        # SCAN
        write_log_entry(self.vault_path, "Phase: SCANNING")
        state = read_vault_state(self.vault_path)

        # Generate insights from vault state + memory
        self._log_insights(state)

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

        # Post-THINK: execute auto decisions created during THINKING.
        # This pass runs exactly once — THINKING does not repeat after this.
        write_log_entry(self.vault_path, "Phase: ACTING on post-think decisions")
        post_think_state = read_vault_state(self.vault_path)
        post_think_results = self._execute_approved_decisions(post_think_state)

        actions_taken = list(approval_results) + llm_result.tool_calls_made + post_think_results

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


def _run_demo(vault_path: Path, config: dict) -> None:
    """Run a full Platinum pipeline demo cycle with pre-seeded fixtures."""
    import time as _time

    # Ensure vault dirs exist
    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (vault_path / subdir).mkdir(parents=True, exist_ok=True)

    # 1. Write a demo inbox event
    now_ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")
    inbox_file = vault_path / "inbox" / f"{now_ts}_demo_event.md"
    inbox_file.write_text(
        f"""---
id: "DEMO-EVT-001"
type: inbox_event
status: pending
created: {datetime.now(timezone.utc).isoformat()}
source: demo
safety_level: auto
tags: [demo]
---

# Analyze Q1 performance and send summary to manager@company.com

Demo inbox event for the Platinum pipeline demonstration.
""",
        encoding="utf-8",
    )

    # 2. Write a pre-seeded auto summarize decision
    dec_dir = vault_path / "decisions"
    dec_dir.mkdir(parents=True, exist_ok=True)
    dec_file = dec_dir / "DEC-DEMO-001_summarize-q1.md"
    dec_file.write_text(
        f"""---
id: "DEC-DEMO-001"
type: decision
status: pending
created: {datetime.now(timezone.utc).isoformat()}
source: demo
safety_level: auto
related_task: ""
action_type: summarize
tags: [demo]
---

# DEC-DEMO-001: Summarize Q1 Performance

## Summary
Produce a Q1 summary for the manager.

## Reasoning
Demo decision — auto-approved for summarize action.

## Proposed Action
- **Type:** summarize
""",
        encoding="utf-8",
    )

    # 3. Write a pre-seeded send_email decision + approval file
    dec_file2 = dec_dir / "DEC-DEMO-002_send-summary-email.md"
    dec_file2.write_text(
        f"""---
id: "DEC-DEMO-002"
type: decision
status: pending
created: {datetime.now(timezone.utc).isoformat()}
source: demo
safety_level: gated
related_task: ""
action_type: send_email
tags: [demo]
---

# DEC-DEMO-002: Send Summary Email

## Summary
Send Q1 summary email to manager@company.com.

## Reasoning
Demo decision — pre-approved for demo mode.

## Proposed Action
- **Type:** send_email
- **to:** manager@company.com
- **subject:** Q1 Performance Summary
""",
        encoding="utf-8",
    )

    approved_dir = vault_path / "approved"
    approved_dir.mkdir(parents=True, exist_ok=True)
    (approved_dir / "APPROVED-DEC-DEMO-002.md").write_text(
        "---\napproved: true\n---\n",
        encoding="utf-8",
    )

    # 4. Instantiate MultiAgentOrchestrator with no-op MCP
    from multi_agent import MultiAgentOrchestrator
    from health_monitor import HealthMonitor
    from scheduler import Scheduler

    class _NoOpMCPRegistry:
        def call(self, server: str, tool: str, args: dict) -> dict:
            return {"result": f"[demo] {server}/{tool} called with {list(args.keys())}"}

    safety_rules = {
        "auto_approved_actions": ["summarize", "vault_write", "file_read"],
        "blocked_actions": [],
        "semantic_duplicate_threshold": 0.6,
    }

    health_monitor = HealthMonitor(vault_path)
    scheduler = Scheduler(vault_path)

    orchestrator = MultiAgentOrchestrator(
        vault_path=vault_path,
        safety_rules=safety_rules,
        mcp_registry=_NoOpMCPRegistry(),
        health_monitor=health_monitor,
        scheduler=scheduler,
    )

    demo_start = _time.monotonic()
    result = orchestrator.run_cycle()
    demo_elapsed = _time.monotonic() - demo_start

    hs = health_monitor.get_status()
    scheduler_msgs = result.get("scheduler_messages", [])

    agents = result.get("agents", {})
    planner = agents.get("planner")
    executor = agents.get("executor")
    reviewer = agents.get("reviewer")

    planner_summary = (
        " | ".join(planner.messages[:3]) if planner and planner.messages else "No events processed"
    )
    executor_summary = (
        " | ".join(executor.messages[:3]) if executor and executor.messages else "No decisions executed"
    )
    reviewer_summary = (
        " | ".join(reviewer.messages[:3]) if reviewer and reviewer.messages else "No decisions reviewed"
    )
    scheduler_summary = (
        " | ".join(scheduler_msgs) if scheduler_msgs else "No tasks due"
    )

    print("=== JARVIS — PLATINUM DEMO ===")
    print(f"[Planner]   {planner_summary}")
    print(f"[Executor]  {executor_summary}")
    print(f"[Reviewer]  {reviewer_summary}")
    print(
        f"[Health]    Status: {hs.status} | "
        f"Cycles: {hs.cycles_completed} | "
        f"Elapsed: {demo_elapsed:.2f}s"
    )
    print(f"[Scheduler] {scheduler_summary}")
    print("==============================")

    health_monitor.close()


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
    parser.add_argument(
        "--demo", action="store_true",
        help="Run a Platinum pipeline demo cycle (no LLM, no real MCP, exits in < 5s)",
    )
    parser.add_argument(
        "--platinum", action="store_true",
        help="Use MultiAgentOrchestrator (Planner→Executor→Reviewer pipeline)",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    config = load_config(Path(args.config))
    vault_path = Path(args.vault)

    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (vault_path / subdir).mkdir(parents=True, exist_ok=True)

    if args.demo:
        _run_demo(vault_path, config)
        return

    if args.platinum:
        from multi_agent import MultiAgentOrchestrator
        from health_monitor import HealthMonitor
        from scheduler import Scheduler
        from mcp_client import MCPRegistry

        safety_rules_path = vault_path.parent / "config" / "safety_rules.yaml"
        safety_rules: dict = {}
        if safety_rules_path.exists():
            with open(safety_rules_path, encoding="utf-8") as f:
                safety_rules = yaml.safe_load(f) or {}

        mcp_registry = MCPRegistry(
            config_path=vault_path.parent / "config" / "mcp_servers.json",
            project_root=vault_path.parent,
        )
        health_monitor = HealthMonitor(vault_path)
        scheduler = Scheduler(vault_path)
        ma_orchestrator = MultiAgentOrchestrator(
            vault_path=vault_path,
            safety_rules=safety_rules,
            mcp_registry=mcp_registry,
            health_monitor=health_monitor,
            scheduler=scheduler,
        )

        if args.once:
            result = ma_orchestrator.run_cycle()
            print(json.dumps(result, indent=2, default=str))
        else:
            interval = args.interval or config.get("orchestrator", {}).get("poll_interval_seconds", 30)
            while True:
                try:
                    ma_orchestrator.run_cycle()
                except KeyboardInterrupt:
                    break
                except Exception as exc:
                    logger.exception("Platinum cycle error: %s", exc)
                time.sleep(interval)
        return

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
