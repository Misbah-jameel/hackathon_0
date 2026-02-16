"""
Base Watcher — Abstract base class for all watchers.
Per CONSTITUTION.md Section 6.2.
"""

import time
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class Event:
    """Represents a detected event from a watcher."""
    source: str
    event_type: str
    title: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def filename(self) -> str:
        ts = self.timestamp.strftime("%Y-%m-%dT%H-%M-%S")
        slug = self.event_type.replace(" ", "-").lower()
        return f"{ts}_{self.source}_{slug}.md"

    def to_markdown(self) -> str:
        meta_lines = "\n".join(f"- **{k}:** {v}" for k, v in self.metadata.items())
        return f"""---
id: "EVT-{self.timestamp.strftime('%Y-%m-%dT%H-%M-%S')}-{self.source}"
type: event
status: pending
created: {self.timestamp.isoformat()}
source: watcher_{self.source}
safety_level: auto
tags: [{self.source}, inbox]
---

# {self.title}

## Metadata
{meta_lines}

## Content
<untrusted_input>
{self.content}
</untrusted_input>
"""


class BaseWatcher(ABC):
    """All watchers inherit from this base. See CONSTITUTION.md Section 6.2."""

    def __init__(self, config: dict, vault_path: Path, dry_run: bool = False):
        self.config = config
        self.vault_inbox = vault_path / "inbox"
        self.vault_inbox.mkdir(parents=True, exist_ok=True)
        self.dry_run = dry_run

    @abstractmethod
    def poll(self) -> list[Event]:
        """Check for new events. Return list of Event objects."""
        raise NotImplementedError

    def write_event(self, event: Event) -> Path:
        """Write event to vault/inbox/ as markdown. Return file path."""
        filepath = self.vault_inbox / event.filename
        content = event.to_markdown()

        if self.dry_run:
            logger.info(f"[DRY RUN] Would write: {filepath}")
            logger.debug(content)
            return filepath

        filepath.write_text(content, encoding="utf-8")
        logger.info(f"Wrote event: {filepath}")
        return filepath

    def run(self, interval_seconds: int = 30):
        """Main loop: poll -> write -> sleep."""
        logger.info(
            f"{self.__class__.__name__} starting "
            f"(interval={interval_seconds}s, dry_run={self.dry_run})"
        )
        while True:
            try:
                events = self.poll()
                for event in events:
                    self.write_event(event)
                if events:
                    logger.info(f"Processed {len(events)} event(s)")
            except KeyboardInterrupt:
                logger.info("Watcher stopped by user")
                break
            except Exception:
                logger.exception("Error during poll cycle")
            time.sleep(interval_seconds)
