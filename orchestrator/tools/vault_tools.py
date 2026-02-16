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
