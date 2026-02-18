"""Tests for watcher event creation and serialization."""

import json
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


class TestEmailWatcherMetadata:
    """Tests for priority and suggested_actions fields added to EmailWatcher."""

    def test_high_priority_subject_classified(self, tmp_path):
        from email_watcher import EmailWatcher

        w = EmailWatcher(config={}, vault_path=tmp_path / "vault", dry_run=True)
        assert w._classify_priority("URGENT: Server is down") == "high"
        assert w._classify_priority("action required: approve budget") == "high"
        assert w._classify_priority("ASAP review needed") == "high"

    def test_normal_priority_subject_classified(self, tmp_path):
        from email_watcher import EmailWatcher

        w = EmailWatcher(config={}, vault_path=tmp_path / "vault", dry_run=True)
        assert w._classify_priority("Weekly newsletter") == "normal"
        assert w._classify_priority("Meeting notes from yesterday") == "normal"

    def test_suggested_actions_high_priority(self, tmp_path):
        from email_watcher import EmailWatcher

        w = EmailWatcher(config={}, vault_path=tmp_path / "vault", dry_run=True)
        actions = w._suggest_actions("high")
        assert "reply" in actions
        assert "escalate" in actions

    def test_suggested_actions_normal_priority(self, tmp_path):
        from email_watcher import EmailWatcher

        w = EmailWatcher(config={}, vault_path=tmp_path / "vault", dry_run=True)
        actions = w._suggest_actions("normal")
        assert "read" in actions
        assert "archive" in actions


class TestWhatsAppWatcher:
    """Tests for WhatsAppWatcher keyword filtering and event metadata."""

    def _write_msg(
        self,
        inbox: Path,
        filename: str,
        text: str,
        chat: str = "Team",
        sender: str = "Alice",
    ):
        data = {"chat": chat, "sender": sender, "text": text}
        (inbox / filename).write_text(json.dumps(data), encoding="utf-8")

    def test_keyword_match_creates_event(self, tmp_path):
        from whatsapp_watcher import WhatsAppWatcher

        inbox = tmp_path / "whatsapp_inbox"
        inbox.mkdir()
        vault = tmp_path / "vault"
        self._write_msg(inbox, "msg001.json", "URGENT: server is down")

        w = WhatsAppWatcher(
            config={"inbox_path": str(inbox)}, vault_path=vault, dry_run=True
        )
        events = w.poll()
        assert len(events) == 1
        assert events[0].metadata["priority"] == "high"
        assert "urgent" in events[0].metadata["keywords_detected"]

    def test_no_keyword_no_event(self, tmp_path):
        from whatsapp_watcher import WhatsAppWatcher

        inbox = tmp_path / "whatsapp_inbox"
        inbox.mkdir()
        vault = tmp_path / "vault"
        self._write_msg(inbox, "msg001.json", "Hey, how are you doing today?")

        w = WhatsAppWatcher(
            config={"inbox_path": str(inbox)}, vault_path=vault, dry_run=True
        )
        events = w.poll()
        assert len(events) == 0

    def test_dedup_same_file_not_reprocessed(self, tmp_path):
        from whatsapp_watcher import WhatsAppWatcher

        inbox = tmp_path / "whatsapp_inbox"
        inbox.mkdir()
        vault = tmp_path / "vault"
        self._write_msg(inbox, "msg001.json", "urgent: payment needed")

        w = WhatsAppWatcher(
            config={"inbox_path": str(inbox)}, vault_path=vault, dry_run=True
        )
        first = w.poll()
        second = w.poll()
        assert len(first) == 1
        assert len(second) == 0  # already in _seen_files

    def test_metadata_fields_present(self, tmp_path):
        from whatsapp_watcher import WhatsAppWatcher

        inbox = tmp_path / "whatsapp_inbox"
        inbox.mkdir()
        vault = tmp_path / "vault"
        self._write_msg(
            inbox, "msg001.json", "invoice overdue", chat="Finance", sender="Bob"
        )

        w = WhatsAppWatcher(
            config={"inbox_path": str(inbox)}, vault_path=vault, dry_run=True
        )
        events = w.poll()
        assert len(events) == 1
        meta = events[0].metadata
        assert meta["chat"] == "Finance"
        assert meta["sender"] == "Bob"
        assert "suggested_actions" in meta
        assert "keywords_detected" in meta
        assert "invoice" in meta["keywords_detected"]

    def test_missing_inbox_returns_empty(self, tmp_path):
        from whatsapp_watcher import WhatsAppWatcher

        w = WhatsAppWatcher(
            config={"inbox_path": str(tmp_path / "nonexistent")},
            vault_path=tmp_path / "vault",
            dry_run=True,
        )
        assert w.poll() == []
