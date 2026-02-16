"""
File Watcher — Monitors a directory for file changes.
Bronze tier watcher. See CONSTITUTION.md Section 6.3.
"""

import argparse
import logging
from pathlib import Path

from base_watcher import BaseWatcher, Event

logger = logging.getLogger(__name__)


class FileWatcher(BaseWatcher):
    """Watches a directory for new or modified files."""

    def __init__(self, config: dict, vault_path: Path, dry_run: bool = False):
        super().__init__(config, vault_path, dry_run)
        watch_paths = config.get("watch_paths", ["./data"])
        self._watch_dirs = [Path(p) for p in watch_paths]
        self._seen_files: dict[str, float] = {}  # path -> mtime

    def poll(self) -> list[Event]:
        """Check watched directories for new or modified files."""
        events: list[Event] = []

        for watch_dir in self._watch_dirs:
            if not watch_dir.exists():
                continue

            for filepath in watch_dir.rglob("*"):
                if not filepath.is_file():
                    continue

                key = str(filepath)
                mtime = filepath.stat().st_mtime

                if key in self._seen_files and self._seen_files[key] >= mtime:
                    continue

                is_new = key not in self._seen_files
                self._seen_files[key] = mtime

                # Read content for text files, skip binary
                content = ""
                try:
                    content = filepath.read_text(encoding="utf-8", errors="ignore")
                    if len(content) > 5000:
                        content = content[:5000] + "\n\n[... truncated ...]"
                except Exception:
                    content = f"[Binary or unreadable file: {filepath.suffix}]"

                event_type = "new-file" if is_new else "modified-file"
                event = Event(
                    source="file",
                    event_type=event_type,
                    title=f"{'New' if is_new else 'Modified'} File: {filepath.name}",
                    content=content,
                    metadata={
                        "path": str(filepath),
                        "size_bytes": str(filepath.stat().st_size),
                        "extension": filepath.suffix,
                        "action": "created" if is_new else "modified",
                    },
                )
                events.append(event)

        return events


def main():
    parser = argparse.ArgumentParser(description="File Watcher")
    parser.add_argument(
        "--dry-run", action="store_true", help="Print events without writing files"
    )
    parser.add_argument(
        "--interval", type=int, default=10, help="Poll interval in seconds"
    )
    parser.add_argument(
        "--vault", type=str, default="./vault", help="Path to vault directory"
    )
    parser.add_argument(
        "--watch", type=str, nargs="+", default=["./data"],
        help="Directories to watch",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    watcher = FileWatcher(
        config={"watch_paths": args.watch},
        vault_path=Path(args.vault),
        dry_run=args.dry_run,
    )
    watcher.run(interval_seconds=args.interval)


if __name__ == "__main__":
    main()
