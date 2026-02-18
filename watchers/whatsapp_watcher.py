"""
WhatsApp Watcher — Monitors a local JSON message inbox directory.
Silver tier watcher. See CONSTITUTION.md Section 6.3.

WhatsApp has no public personal API. This watcher monitors a local
directory for JSON message files produced by bridge tools, webhook
receivers, or manual exports (e.g., whatsapp-web.js, Baileys, etc.).

Each JSON file must contain an object with keys:
  chat      — conversation name or phone number
  sender    — display name or phone number
  text      — message text
  timestamp — ISO 8601 string (optional; ignored, file mtime used)

Config keys (from settings.yaml watchers.whatsapp):
  inbox_path — directory to monitor (default: ./data/whatsapp_inbox)
  keywords   — list of trigger keywords
               (default: urgent, invoice, payment, help, asap, emergency)
"""

import argparse
import json
import logging
from pathlib import Path

from base_watcher import BaseWatcher, Event

logger = logging.getLogger(__name__)

_DEFAULT_KEYWORDS = ["urgent", "invoice", "payment", "help", "asap", "emergency"]


class WhatsAppWatcher(BaseWatcher):
    """Watches a local JSON inbox directory for WhatsApp messages."""

    def __init__(self, config: dict, vault_path: Path, dry_run: bool = False):
        super().__init__(config, vault_path, dry_run)
        inbox_path = config.get("inbox_path", "./data/whatsapp_inbox")
        self.inbox_path = Path(inbox_path)
        raw_keywords = config.get("keywords", _DEFAULT_KEYWORDS)
        self.keywords = [kw.lower() for kw in raw_keywords]
        self._seen_files: set[str] = set()

    def _matches_keywords(self, text: str) -> list[str]:
        """Return sorted list of trigger keywords found in text."""
        text_lower = text.lower()
        return sorted(kw for kw in self.keywords if kw in text_lower)

    def poll(self) -> list[Event]:
        """Scan inbox directory for new JSON message files matching keywords."""
        if not self.inbox_path.exists():
            logger.debug(f"WhatsApp inbox path does not exist: {self.inbox_path}")
            return []

        events = []
        for json_file in sorted(self.inbox_path.glob("*.json")):
            if json_file.name in self._seen_files:
                continue

            try:
                data = json.loads(json_file.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as e:
                logger.warning(f"Could not read {json_file.name}: {e}")
                self._seen_files.add(json_file.name)
                continue

            text = data.get("text", "")
            matched = self._matches_keywords(text)

            # Always mark as seen; only emit an event if keywords match
            self._seen_files.add(json_file.name)
            if not matched:
                continue

            chat = data.get("chat", "unknown")
            sender = data.get("sender", "unknown")
            preview = text[:200].replace("\n", " ")
            title_text = text[:60] + ("..." if len(text) > 60 else "")

            event = Event(
                source="whatsapp",
                event_type="new-message",
                title=f"WhatsApp [{chat}]: {title_text}",
                content=text,
                metadata={
                    "chat": chat,
                    "sender": sender,
                    "keywords_detected": ", ".join(matched),
                    "priority": "high",
                    "suggested_actions": "reply, escalate",
                    "file": json_file.name,
                    "preview": preview,
                },
            )
            events.append(event)

        return events


def main():
    parser = argparse.ArgumentParser(description="WhatsApp Watcher (Silver tier)")
    parser.add_argument(
        "--dry-run", action="store_true", help="Print events without writing files"
    )
    parser.add_argument(
        "--interval", type=int, default=30, help="Poll interval in seconds"
    )
    parser.add_argument(
        "--vault", type=str, default="./vault", help="Path to vault directory"
    )
    parser.add_argument(
        "--inbox",
        type=str,
        default="./data/whatsapp_inbox",
        help="Path to WhatsApp JSON inbox directory",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    watcher = WhatsAppWatcher(
        config={"inbox_path": args.inbox},
        vault_path=Path(args.vault),
        dry_run=args.dry_run,
    )
    watcher.run(interval_seconds=args.interval)


if __name__ == "__main__":
    main()
