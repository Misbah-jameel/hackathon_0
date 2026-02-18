"""Tests for the Platinum-tier MemoryStore.

TestMemoryStoreSync    (4 tests)
TestMemoryStoreSearch  (4 tests)
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "orchestrator"))

from tools.memory_store import MemoryStore


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def vault(tmp_path):
    for subdir in ("inbox", "tasks", "decisions", "approved", "logs", "memory"):
        (tmp_path / subdir).mkdir()
    return tmp_path


@pytest.fixture
def store(vault):
    ms = MemoryStore(vault)
    yield ms
    ms.close()


def _write_memory(vault: Path, category: str, entries: list[str]) -> None:
    memory_file = vault / "memory" / f"{category}.md"
    body = f"---\nid: \"memory-{category}\"\ntype: memory\nstatus: active\n---\n\n# Memory — {category.title()}\n\n"
    for e in entries:
        body += f"- `[2026-02-17T10:00:00]` {e}\n"
    memory_file.write_text(body, encoding="utf-8")


# ---------------------------------------------------------------------------
# TestMemoryStoreSync
# ---------------------------------------------------------------------------

class TestMemoryStoreSync:

    def test_empty_vault_syncs_zero(self, store):
        """sync_from_vault() on an empty memory dir → 0 inserted."""
        count = store.sync_from_vault()
        assert count == 0

    def test_markdown_entries_imported(self, vault, store):
        """Facts memory file with 3 entries → sync returns 3."""
        _write_memory(vault, "facts", [
            "The CEO is Jane Smith.",
            "HQ is in Berlin.",
            "Founded in 2018.",
        ])
        count = store.sync_from_vault()
        assert count == 3

    def test_duplicate_entry_skipped(self, vault, store):
        """Syncing the same file twice should not double-insert rows."""
        _write_memory(vault, "contacts", ["email: alice@example.com"])
        first = store.sync_from_vault()
        second = store.sync_from_vault()

        assert first == 1
        assert second == 0  # duplicate skipped

    def test_stats_correct_after_sync(self, vault, store):
        """stats() should reflect the number of synced rows per category."""
        _write_memory(vault, "facts", ["Fact one.", "Fact two."])
        _write_memory(vault, "contacts", ["email: bob@example.com"])
        store.sync_from_vault()

        s = store.stats()
        assert s["facts"] == 2
        assert s["contacts"] == 1
        assert s["preferences"] == 0
        assert s["total"] == 3


# ---------------------------------------------------------------------------
# TestMemoryStoreSearch
# ---------------------------------------------------------------------------

class TestMemoryStoreSearch:

    def test_finds_matching_entry(self, vault, store):
        """search() should return entries that contain the query string."""
        _write_memory(vault, "contacts", [
            "email: alice@example.com",
            "email: bob@example.com",
        ])
        store.sync_from_vault()

        results = store.search("alice")
        assert len(results) == 1
        assert "alice" in results[0]["content"].lower()

    def test_case_insensitive_search(self, vault, store):
        """search() should match regardless of case."""
        _write_memory(vault, "facts", ["The CEO is Jane Smith."])
        store.sync_from_vault()

        results = store.search("CEO")
        assert len(results) == 1

    def test_category_filter(self, vault, store):
        """search() with category='facts' should only return facts entries."""
        _write_memory(vault, "facts", ["Berlin is the HQ."])
        _write_memory(vault, "contacts", ["Berlin contact: hans@de.example.com"])
        store.sync_from_vault()

        results = store.search("berlin", category="facts")
        assert len(results) == 1
        assert results[0]["category"] == "facts"

    def test_no_match_returns_empty(self, vault, store):
        """search() for a non-existent term should return an empty list."""
        _write_memory(vault, "facts", ["The sky is blue."])
        store.sync_from_vault()

        results = store.search("xyzzy_does_not_exist")
        assert results == []
