"""
Clipboard Watcher — Monitors system clipboard for new content.
Bronze tier watcher. See CONSTITUTION.md Section 6.3.
"""

import argparse
import logging
import hashlib
from pathlib import Path

from base_watcher import BaseWatcher, Event

logger = logging.getLogger(__name__)


class ClipboardWatcher(BaseWatcher):
    """Watches the system clipboard for new text content."""

    def __init__(self, config: dict, vault_path: Path, dry_run: bool = False):
        super().__init__(config, vault_path, dry_run)
        self._last_hash: str | None = None

    def _get_clipboard(self) -> str | None:
        """Get current clipboard text content."""
        try:
            import pyperclip
            text = pyperclip.paste()
            return text if text and text.strip() else None
        except Exception:
            logger.debug("Could not read clipboard")
            return None

    def poll(self) -> list[Event]:
        """Check clipboard for new content."""
        text = self._get_clipboard()
        if text is None:
            return []

        text_hash = hashlib.sha256(text.encode()).hexdigest()[:12]
        if text_hash == self._last_hash:
            return []

        self._last_hash = text_hash

        # Truncate very long clipboard content
        preview = text[:200] + "..." if len(text) > 200 else text

        event = Event(
            source="clipboard",
            event_type="new-content",
            title=f"Clipboard Content ({len(text)} chars)",
            content=text,
            metadata={
                "char_count": str(len(text)),
                "hash": text_hash,
                "preview": preview,
            },
        )
        return [event]


def main():
    parser = argparse.ArgumentParser(description="Clipboard Watcher")
    parser.add_argument(
        "--dry-run", action="store_true", help="Print events without writing files"
    )
    parser.add_argument(
        "--interval", type=int, default=5, help="Poll interval in seconds"
    )
    parser.add_argument(
        "--vault", type=str, default="./vault", help="Path to vault directory"
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    watcher = ClipboardWatcher(
        config={},
        vault_path=Path(args.vault),
        dry_run=args.dry_run,
    )
    watcher.run(interval_seconds=args.interval)


if __name__ == "__main__":
    main()
