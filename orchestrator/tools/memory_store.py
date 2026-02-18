"""MemoryStore — SQLite index over vault/memory/*.md files.

Database: vault/.analytics.db (shared with HealthMonitor).
SQLite is analytics-only; files remain the source of truth per CONSTITUTION.md.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


_MEMORY_FILES = ("facts", "preferences", "contacts")

# Pattern matching lines like: - `[2026-02-17T12:00:00]` content *(source: DEC-001)*
_ENTRY_RE = re.compile(r"^-\s+`\[.*?\]`\s+(.+?)(?:\s+\*\(source:.*?\)\*)?$")


def _normalize(text: str) -> str:
    """Lowercase, strip timestamps and source annotations, collapse whitespace."""
    text = re.sub(r"\[[\d\-T:]+\]", "", text)
    text = re.sub(r"\*\(source:.*?\)\*", "", text)
    text = re.sub(r"`", "", text)
    return re.sub(r"\s+", " ", text).lower().strip()


class MemoryStore:
    """SQLite-backed index of vault/memory/*.md entries."""

    def __init__(self, vault_path: Path) -> None:
        self.vault_path = vault_path
        self._db_path = vault_path / ".analytics.db"
        self._conn: sqlite3.Connection | None = None
        self._init_db()

    # -- DB setup -------------------------------------------------------------

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self._db_path))
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def _init_db(self) -> None:
        conn = self._get_conn()
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS memory_index (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                normalized TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT '',
                synced_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_memory_category
                ON memory_index (category);

            CREATE INDEX IF NOT EXISTS idx_memory_normalized
                ON memory_index (normalized);
        """)
        conn.commit()

    # -- Sync -----------------------------------------------------------------

    def sync_from_vault(self) -> int:
        """Read vault/memory/*.md and insert new entries.

        Skips entries whose normalized content is already in the index.
        Returns the count of newly inserted rows.
        """
        conn = self._get_conn()
        memory_dir = self.vault_path / "memory"
        inserted = 0

        for category in _MEMORY_FILES:
            md_path = memory_dir / f"{category}.md"
            if not md_path.exists():
                continue

            try:
                text = md_path.read_text(encoding="utf-8")
            except OSError:
                continue

            for line in text.splitlines():
                line = line.strip()
                if not line.startswith("- "):
                    continue

                m = _ENTRY_RE.match(line)
                raw_content = m.group(1).strip() if m else line.lstrip("- ").strip()
                if not raw_content:
                    continue

                # Extract source if present
                source = ""
                src_m = re.search(r"\*\(source:\s*(.+?)\)\*", line)
                if src_m:
                    source = src_m.group(1).strip()

                normalized = _normalize(raw_content)
                if not normalized:
                    continue

                # Skip if already present
                existing = conn.execute(
                    "SELECT id FROM memory_index WHERE normalized = ? AND category = ?",
                    (normalized, category),
                ).fetchone()
                if existing:
                    continue

                conn.execute(
                    """
                    INSERT INTO memory_index (category, content, normalized, source, synced_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        category,
                        raw_content,
                        normalized,
                        source,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                inserted += 1

        conn.commit()
        return inserted

    # -- Search ---------------------------------------------------------------

    def search(
        self,
        query: str,
        category: str | None = None,
        limit: int = 10,
    ) -> list[dict]:
        """Substring search on the normalized column.

        Args:
            query: Case-insensitive search string.
            category: Optional category filter ('facts', 'preferences', 'contacts').
            limit: Maximum rows to return.

        Returns:
            List of dicts with keys: category, content, source.
        """
        conn = self._get_conn()
        q_lower = f"%{query.lower()}%"

        if category:
            rows = conn.execute(
                """
                SELECT category, content, source
                FROM memory_index
                WHERE normalized LIKE ? AND category = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (q_lower, category, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT category, content, source
                FROM memory_index
                WHERE normalized LIKE ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (q_lower, limit),
            ).fetchall()

        return [
            {"category": r["category"], "content": r["content"], "source": r["source"]}
            for r in rows
        ]

    # -- Stats ----------------------------------------------------------------

    def stats(self) -> dict:
        """Return count per category and total."""
        conn = self._get_conn()
        rows = conn.execute(
            "SELECT category, COUNT(*) as cnt FROM memory_index GROUP BY category"
        ).fetchall()
        result: dict[str, int] = {cat: 0 for cat in _MEMORY_FILES}
        for row in rows:
            result[row["category"]] = row["cnt"]
        result["total"] = sum(result.values())
        return result

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
