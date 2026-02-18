"""
Vault I/O utilities for the orchestrator.
Per CONSTITUTION.md Sections 2 and 5.
"""

import re
import yaml
from datetime import datetime, timezone
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class VaultFile:
    """Represents a parsed vault markdown file."""

    path: Path
    frontmatter: dict[str, Any]
    body: str

    @property
    def id(self) -> str:
        return self.frontmatter.get("id", "")

    @property
    def status(self) -> str:
        return self.frontmatter.get("status", "")

    @property
    def type(self) -> str:
        return self.frontmatter.get("type", "")

    @property
    def safety_level(self) -> str:
        return self.frontmatter.get("safety_level", "gated")


@dataclass
class VaultState:
    """Snapshot of the current vault state."""

    inbox_events: list[VaultFile] = field(default_factory=list)
    tasks: list[VaultFile] = field(default_factory=list)
    decisions: list[VaultFile] = field(default_factory=list)
    approvals: list[VaultFile] = field(default_factory=list)
    memory: dict[str, VaultFile] = field(default_factory=dict)

    @property
    def pending_events(self) -> list[VaultFile]:
        return [e for e in self.inbox_events if e.status == "pending"]

    @property
    def pending_decisions(self) -> list[VaultFile]:
        return [d for d in self.decisions if d.status == "pending"]

    @property
    def active_tasks(self) -> list[VaultFile]:
        return [t for t in self.tasks if t.status in ("pending", "in_progress")]

    @property
    def approved_decision_ids(self) -> set[str]:
        """Return set of decision IDs that have approval files."""
        ids: set[str] = set()
        for a in self.approvals:
            match = re.search(r"DEC-(\d+)", a.path.stem)
            if match:
                ids.add(f"DEC-{match.group(1)}")
        return ids


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def parse_vault_file(filepath: Path) -> VaultFile | None:
    """Parse a markdown file with YAML frontmatter."""
    try:
        text = filepath.read_text(encoding="utf-8")
    except Exception:
        return None

    frontmatter: dict[str, Any] = {}
    body = text

    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            try:
                frontmatter = yaml.safe_load(parts[1]) or {}
            except yaml.YAMLError:
                pass
            body = parts[2].strip()

    return VaultFile(path=filepath, frontmatter=frontmatter, body=body)


def read_vault_state(vault_path: Path) -> VaultState:
    """Read and parse the entire vault state."""
    state = VaultState()

    for subdir, target in [
        ("inbox", state.inbox_events),
        ("tasks", state.tasks),
        ("decisions", state.decisions),
        ("approved", state.approvals),
    ]:
        d = vault_path / subdir
        if d.exists():
            for f in sorted(d.glob("*.md")):
                vf = parse_vault_file(f)
                if vf:
                    target.append(vf)

    memory_dir = vault_path / "memory"
    if memory_dir.exists():
        for f in sorted(memory_dir.glob("*.md")):
            vf = parse_vault_file(f)
            if vf:
                state.memory[f.stem] = vf

    return state


# ---------------------------------------------------------------------------
# ID Generation
# ---------------------------------------------------------------------------

def _next_id(vault_path: Path, prefix: str, directory: str) -> str:
    """Generate the next sequential ID for a given prefix."""
    target_dir = vault_path / directory
    target_dir.mkdir(parents=True, exist_ok=True)

    max_num = 0
    pattern = re.compile(rf"{prefix}-(\d+)")
    for f in target_dir.glob("*.md"):
        match = pattern.search(f.stem)
        if match:
            max_num = max(max_num, int(match.group(1)))

    return f"{prefix}-{max_num + 1:03d}"


def next_task_id(vault_path: Path) -> str:
    return _next_id(vault_path, "TASK", "tasks")


def next_decision_id(vault_path: Path) -> str:
    return _next_id(vault_path, "DEC", "decisions")


def slugify(text: str) -> str:
    """Convert text to a filename-safe slug."""
    slug = text.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_]+", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    return slug[:50].strip("-")


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def write_task(
    vault_path: Path,
    title: str,
    description: str,
    source_event: str = "",
    tags: list[str] | None = None,
) -> tuple[str, Path]:
    """Create a new task file. Returns (task_id, filepath)."""
    task_id = next_task_id(vault_path)
    slug = slugify(title)
    filename = f"{task_id}_{slug}.md"
    filepath = vault_path / "tasks" / filename
    filepath.parent.mkdir(parents=True, exist_ok=True)

    now = datetime.now(timezone.utc).isoformat()
    tag_str = ", ".join(tags) if tags else ""

    content = f"""---
id: "{task_id}"
type: task
status: pending
created: {now}
source: orchestrator
safety_level: auto
source_event: "{source_event}"
tags: [{tag_str}]
---

# {task_id}: {title}

## Description
{description}

## Status Log
- **{now}** — Task created from event {source_event}
"""
    filepath.write_text(content, encoding="utf-8")
    return task_id, filepath


def write_decision(
    vault_path: Path,
    title: str,
    summary: str,
    reasoning: str,
    action_type: str,
    action_details: dict[str, Any] | None = None,
    related_task: str = "",
    safety_level: str = "gated",
    risk_reversible: bool = True,
    risk_external_impact: bool = False,
    risk_confidence: str = "medium",
    tags: list[str] | None = None,
) -> tuple[str, Path]:
    """Create a new decision file. Returns (decision_id, filepath)."""
    dec_id = next_decision_id(vault_path)
    slug = slugify(title)
    filename = f"{dec_id}_{slug}.md"
    filepath = vault_path / "decisions" / filename
    filepath.parent.mkdir(parents=True, exist_ok=True)

    now = datetime.now(timezone.utc).isoformat()
    tag_str = ", ".join(tags) if tags else ""

    details_lines = ""
    if action_details:
        details_lines = "\n".join(
            f"- **{k}:** {v}" for k, v in action_details.items()
        )

    content = f"""---
id: "{dec_id}"
type: decision
status: pending
created: {now}
source: orchestrator
safety_level: {safety_level}
related_task: "{related_task}"
action_type: {action_type}
tags: [{tag_str}]
---

# {dec_id}: {title}

## Summary
{summary}

## Reasoning
{reasoning}

## Proposed Action
- **Type:** {action_type}
{details_lines}

## Risk Assessment
- **Reversible:** {"Yes" if risk_reversible else "No"}
- **External Impact:** {"Yes" if risk_external_impact else "No"}
- **Confidence:** {risk_confidence.title()}

## To Approve
Create file: `vault/approved/APPROVED-{dec_id}.md` with content `approved: true`
"""
    filepath.write_text(content, encoding="utf-8")
    return dec_id, filepath


def write_log_entry(
    vault_path: Path,
    message: str,
    level: str = "info",
    context: str = "",
) -> None:
    """Append an entry to today's log file."""
    now = datetime.now(timezone.utc)
    date_str = now.strftime("%Y-%m-%d")
    log_dir = vault_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{date_str}_log.md"

    if not log_file.exists():
        header = f"""---
id: "log-{date_str}"
type: log
status: in_progress
created: {now.isoformat()}
source: orchestrator
safety_level: auto
tags: [log, daily]
---

# Log — {date_str}

"""
        log_file.write_text(header, encoding="utf-8")

    timestamp = now.strftime("%H:%M:%S")
    level_marker = {"info": "INFO", "warning": "WARN", "error": "ERROR"}.get(
        level, "INFO"
    )
    entry = f"- `[{timestamp}]` **{level_marker}** — {message}"
    if context:
        entry += f"\n  - Context: {context}"
    entry += "\n"

    with open(log_file, "a", encoding="utf-8") as f:
        f.write(entry)


MEMORY_CATEGORIES = {"facts", "preferences", "contacts"}


def _normalize_memory_content(text: str) -> str:
    """Strip timestamps, source annotations, lowercase, collapse whitespace."""
    text = re.sub(r"\[[\d\-T:]+\]", "", text)
    text = re.sub(r"\*\(source:.*?\)\*", "", text)
    text = re.sub(r"`", "", text)
    text = text.lower().strip()
    text = re.sub(r"\s+", " ", text)
    return text


def _check_memory_duplicate(memory_file: Path, content: str) -> bool:
    """Return True if normalized content is already present in the memory file."""
    normalized_new = _normalize_memory_content(content)
    if len(normalized_new) < 20:
        return False
    try:
        existing = memory_file.read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    normalized_existing = _normalize_memory_content(existing)
    return normalized_new in normalized_existing


def append_memory(
    vault_path: Path,
    category: str,
    content: str,
    source: str = "",
) -> str:
    """Append a timestamped entry to vault/memory/{category}.md.

    Args:
        vault_path: Root vault directory.
        category: One of 'facts', 'preferences', 'contacts'.
        content: The memory entry text.
        source: Optional source reference (e.g. event ID).

    Returns:
        Confirmation string.

    Raises:
        ValueError: If category is not valid.
    """
    if category not in MEMORY_CATEGORIES:
        raise ValueError(
            f"Invalid memory category '{category}'. Must be one of: {sorted(MEMORY_CATEGORIES)}"
        )

    memory_dir = vault_path / "memory"
    memory_dir.mkdir(parents=True, exist_ok=True)
    memory_file = memory_dir / f"{category}.md"

    # Duplicate detection — skip if content already exists
    if memory_file.exists() and _check_memory_duplicate(memory_file, content):
        return f"Already known: {content[:80]} (duplicate not added)"

    if not memory_file.exists():
        now = datetime.now(timezone.utc).isoformat()
        header = f"""---
id: "memory-{category}"
type: memory
status: active
created: {now}
source: orchestrator
safety_level: auto
tags: [memory, {category}]
---

# Memory — {category.title()}

"""
        memory_file.write_text(header, encoding="utf-8")

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    entry = f"- `[{timestamp}]` {content}"
    if source:
        entry += f" *(source: {source})*"
    entry += "\n"

    with open(memory_file, "a", encoding="utf-8") as f:
        f.write(entry)

    return f"Saved to memory/{category}: {content[:80]}"


def search_memory(
    vault_path: Path,
    category: str,
    query: str,
    max_results: int = 5,
) -> list[str]:
    """Search a memory category for entries matching a query string.

    Args:
        vault_path: Root vault directory.
        category: One of 'facts', 'preferences', 'contacts'.
        query: Search string (case-insensitive substring match).
        max_results: Maximum number of matching lines to return.

    Returns:
        List of matching memory entry lines (stripped).
    """
    if category not in MEMORY_CATEGORIES:
        return []
    memory_file = vault_path / "memory" / f"{category}.md"
    if not memory_file.exists():
        return []
    try:
        text = memory_file.read_text(encoding="utf-8")
    except Exception:
        return []
    query_lower = query.lower()
    matches: list[str] = []
    for line in text.split("\n"):
        if line.startswith("- ") and query_lower in line.lower():
            matches.append(line.strip())
            if len(matches) >= max_results:
                break
    return matches


def generate_vault_insights(vault_path: Path) -> dict:
    """Analyze vault state + memory to produce structured insights.

    Returns a dict with keys:
        pending_by_contact: list of {contact, decisions: [...]} for pending
            email decisions whose recipient matches a known contact.
        conflicting_preferences: list of {older, newer} pairs where entries
            contain opposing keywords (concise/detailed, short/long, etc.).
        repeated_failures: list of {action_type, count, decision_ids} for
            action types with 2+ blocked decisions.
        unmatched_recipients: list of email addresses in pending decisions
            that have no corresponding contacts memory entry.
    """
    state = read_vault_state(vault_path)
    insights: dict = {
        "pending_by_contact": [],
        "conflicting_preferences": [],
        "repeated_failures": [],
        "unmatched_recipients": [],
    }

    # --- Pending decisions by contact ---
    contacts_lines: list[str] = []
    contacts_mem = state.memory.get("contacts")
    if contacts_mem and contacts_mem.body.strip():
        contacts_lines = [
            ln.strip() for ln in contacts_mem.body.split("\n")
            if ln.strip().startswith("- ")
        ]

    contact_map: dict[str, list[dict]] = {}  # contact_line -> [decision info]
    unmatched: list[str] = []
    for dec in state.pending_decisions:
        action_type = dec.frontmatter.get("action_type", "")
        if action_type != "send_email":
            continue
        # Parse "to" from body
        recipient = ""
        for line in dec.body.split("\n"):
            if "**to:**" in line.lower() or "**recipient:**" in line.lower():
                recipient = re.sub(r".*\*\*\s*", "", line).strip()
                break
        fm_details = dec.frontmatter.get("action_details")
        if isinstance(fm_details, dict):
            recipient = fm_details.get("to", fm_details.get("recipient", recipient))
        if not recipient:
            continue
        matched = False
        for cl in contacts_lines:
            if recipient.lower() in cl.lower():
                contact_map.setdefault(cl, []).append({"id": dec.id, "to": recipient})
                matched = True
                break
        if not matched:
            unmatched.append(recipient)

    for contact_line, decs in contact_map.items():
        insights["pending_by_contact"].append({
            "contact": contact_line,
            "decisions": decs,
        })
    insights["unmatched_recipients"] = sorted(set(unmatched))

    # --- Conflicting preferences ---
    _OPPOSING = [
        (["concise", "brief", "short"], ["detailed", "verbose", "long"]),
        (["formal"], ["casual", "informal"]),
        (["always"], ["never"]),
    ]
    pref_lines: list[str] = []
    prefs_mem = state.memory.get("preferences")
    if prefs_mem and prefs_mem.body.strip():
        pref_lines = [
            ln.strip() for ln in prefs_mem.body.split("\n")
            if ln.strip().startswith("- ")
        ]

    for i, line_a in enumerate(pref_lines):
        for line_b in pref_lines[i + 1:]:
            a_lower = line_a.lower()
            b_lower = line_b.lower()
            for group_x, group_y in _OPPOSING:
                a_has_x = any(kw in a_lower for kw in group_x)
                b_has_y = any(kw in b_lower for kw in group_y)
                a_has_y = any(kw in a_lower for kw in group_y)
                b_has_x = any(kw in b_lower for kw in group_x)
                if (a_has_x and b_has_y) or (a_has_y and b_has_x):
                    insights["conflicting_preferences"].append({
                        "older": line_a,
                        "newer": line_b,
                    })
                    break

    # --- Repeated failures ---
    failure_map: dict[str, list[str]] = {}
    for dec in state.decisions:
        if dec.status == "blocked":
            at = dec.frontmatter.get("action_type", "unknown")
            failure_map.setdefault(at, []).append(dec.id)
    for at, ids in failure_map.items():
        if len(ids) >= 2:
            insights["repeated_failures"].append({
                "action_type": at,
                "count": len(ids),
                "decision_ids": ids,
            })

    return insights


def update_frontmatter_status(
    filepath: Path, new_status: str, note: str = ""
) -> None:
    """Update the status field in a file's YAML frontmatter."""
    text = filepath.read_text(encoding="utf-8")

    if not text.startswith("---"):
        return

    updated = re.sub(
        r"(status:\s*)\S+",
        rf"\g<1>{new_status}",
        text,
        count=1,
    )

    if note:
        now = datetime.now(timezone.utc).isoformat()
        updated += f"\n- **{now}** — {note}\n"

    filepath.write_text(updated, encoding="utf-8")
