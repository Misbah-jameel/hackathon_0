"""Tests for watcher event creation and serialization."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "watchers"))

import pytest
from base_watcher import Event, BaseWatcher


class TestEvent:
    def test_filename_format(self):
        from datetime import datetime, timezone

        e = Event(
            source="clipboard",
            event_type="new-content",
            title="Test",
            content="hello",
            timestamp=datetime(2026, 2, 12, 14, 30, 0, tzinfo=timezone.utc),
        )
        assert e.filename == "2026-02-12T14-30-00_clipboard_new-content.md"

    def test_to_markdown_has_frontmatter(self):
        e = Event(
            source="file",
            event_type="new-file",
            title="New File: test.txt",
            content="file contents here",
            metadata={"path": "/data/test.txt"},
        )
        md = e.to_markdown()
        assert md.startswith("---")
        assert "type: event" in md
        assert "status: pending" in md
        assert "source: watcher_file" in md

    def test_to_markdown_wraps_content(self):
        e = Event(source="clipboard", event_type="test", title="T", content="XSS attempt")
        md = e.to_markdown()
        assert "<untrusted_input>" in md
        assert "XSS attempt" in md
        assert "</untrusted_input>" in md


class TestBaseWatcher:
    def test_write_event(self, tmp_path):
        vault = tmp_path / "vault"
        vault.mkdir()

        class DummyWatcher(BaseWatcher):
            def poll(self):
                return [
                    Event(source="test", event_type="ping", title="Ping", content="pong")
                ]

        w = DummyWatcher(config={}, vault_path=vault)
        events = w.poll()
        path = w.write_event(events[0])
        assert path.exists()
        assert "pong" in path.read_text(encoding="utf-8")

    def test_dry_run_no_file(self, tmp_path):
        vault = tmp_path / "vault"
        vault.mkdir()

        class DummyWatcher(BaseWatcher):
            def poll(self):
                return [
                    Event(source="test", event_type="ping", title="Ping", content="pong")
                ]

        w = DummyWatcher(config={}, vault_path=vault, dry_run=True)
        events = w.poll()
        path = w.write_event(events[0])
        assert not path.exists()  # dry run should not create files
