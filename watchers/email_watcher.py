"""
Email Watcher — Monitors an IMAP mailbox for new unread emails.
Silver tier watcher. See CONSTITUTION.md Section 6.3.

Supports Gmail (IMAP) and any standard IMAP server.
Requires environment variables:
  EMAIL_IMAP_HOST   (default: imap.gmail.com)
  EMAIL_IMAP_PORT   (default: 993)
  EMAIL_ADDRESS     (your email address)
  EMAIL_PASSWORD    (app password for Gmail)
"""

import argparse
import email
import email.header
import email.utils
import imaplib
import logging
import os
from pathlib import Path

from base_watcher import BaseWatcher, Event

logger = logging.getLogger(__name__)

_HIGH_PRIORITY_KEYWORDS = {
    "urgent", "important", "asap", "priority",
    "action required", "critical", "immediate",
}


class EmailWatcher(BaseWatcher):
    """Watches an IMAP mailbox for new unread emails."""

    def __init__(self, config: dict, vault_path: Path, dry_run: bool = False):
        super().__init__(config, vault_path, dry_run)
        self.imap_host = os.environ.get("EMAIL_IMAP_HOST", "imap.gmail.com")
        self.imap_port = int(os.environ.get("EMAIL_IMAP_PORT", "993"))
        self.email_address = os.environ.get("EMAIL_ADDRESS", "")
        self.email_password = os.environ.get("EMAIL_PASSWORD", "")
        self._seen_uids: set[str] = set()

        if not self.email_address or not self.email_password:
            logger.warning(
                "EMAIL_ADDRESS and EMAIL_PASSWORD not set. "
                "Email watcher will not connect."
            )

    def _connect(self) -> imaplib.IMAP4_SSL | None:
        """Connect to IMAP server and login."""
        try:
            mail = imaplib.IMAP4_SSL(self.imap_host, self.imap_port)
            mail.login(self.email_address, self.email_password)
            return mail
        except Exception as e:
            logger.error(f"IMAP connection failed: {e}")
            return None

    def _decode_header(self, raw: str) -> str:
        """Decode an email header value."""
        parts = email.header.decode_header(raw)
        decoded = []
        for data, charset in parts:
            if isinstance(data, bytes):
                decoded.append(data.decode(charset or "utf-8", errors="replace"))
            else:
                decoded.append(data)
        return " ".join(decoded)

    def _classify_priority(self, subject: str) -> str:
        """Return 'high' if subject contains a high-priority keyword, else 'normal'."""
        subject_lower = subject.lower()
        if any(kw in subject_lower for kw in _HIGH_PRIORITY_KEYWORDS):
            return "high"
        return "normal"

    def _suggest_actions(self, priority: str) -> str:
        """Return suggested actions string based on priority."""
        if priority == "high":
            return "reply, escalate"
        return "read, archive"

    def _extract_body(self, msg: email.message.Message) -> str:
        """Extract plain text body from email message."""
        if msg.is_multipart():
            for part in msg.walk():
                content_type = part.get_content_type()
                disposition = str(part.get("Content-Disposition", ""))
                if content_type == "text/plain" and "attachment" not in disposition:
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or "utf-8"
                        return payload.decode(charset, errors="replace")
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                charset = msg.get_content_charset() or "utf-8"
                return payload.decode(charset, errors="replace")
        return "(no text body)"

    def poll(self) -> list[Event]:
        """Check mailbox for new unread emails."""
        if not self.email_address or not self.email_password:
            return []

        mail = self._connect()
        if mail is None:
            return []

        events = []
        try:
            mail.select("INBOX", readonly=True)
            _, data = mail.search(None, "UNSEEN")
            uid_list = data[0].split()

            for uid in uid_list:
                uid_str = uid.decode()
                if uid_str in self._seen_uids:
                    continue

                _, msg_data = mail.fetch(uid, "(RFC822)")
                if not msg_data or not msg_data[0]:
                    continue

                raw_email = msg_data[0][1]
                msg = email.message_from_bytes(raw_email)

                subject = self._decode_header(msg.get("Subject", "(no subject)"))
                from_addr = self._decode_header(msg.get("From", "unknown"))
                to_addr = self._decode_header(msg.get("To", ""))
                date_str = msg.get("Date", "")
                body = self._extract_body(msg)

                # Truncate very long emails
                if len(body) > 5000:
                    body = body[:5000] + "\n\n... (truncated)"

                preview = body[:200].replace("\n", " ")
                priority = self._classify_priority(subject)

                event = Event(
                    source="email",
                    event_type="new-email",
                    title=f"Email: {subject}",
                    content=body,
                    metadata={
                        "from": from_addr,
                        "to": to_addr,
                        "subject": subject,
                        "date": date_str,
                        "preview": preview,
                        "uid": uid_str,
                        "priority": priority,
                        "suggested_actions": self._suggest_actions(priority),
                    },
                )
                events.append(event)
                self._seen_uids.add(uid_str)

        except Exception as e:
            logger.error(f"Error polling email: {e}")
        finally:
            try:
                mail.logout()
            except Exception:
                pass

        return events


def main():
    parser = argparse.ArgumentParser(description="Email Watcher (Silver tier)")
    parser.add_argument(
        "--dry-run", action="store_true", help="Print events without writing files"
    )
    parser.add_argument(
        "--interval", type=int, default=60, help="Poll interval in seconds"
    )
    parser.add_argument(
        "--vault", type=str, default="./vault", help="Path to vault directory"
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    watcher = EmailWatcher(
        config={},
        vault_path=Path(args.vault),
        dry_run=args.dry_run,
    )
    watcher.run(interval_seconds=args.interval)


if __name__ == "__main__":
    main()
