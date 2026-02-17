"""
Calendar Watcher — Monitors Google Calendar for upcoming events and new invitations.
Silver tier watcher. See CONSTITUTION.md Section 6.3.

Uses the Google Calendar API (free). Requires:
  GOOGLE_CALENDAR_CREDENTIALS  — path to credentials.json (OAuth2)
  Or GOOGLE_API_KEY            — for read-only public calendar access

For simplicity, this uses the same google.genai-compatible API key approach
with the Google Calendar API via HTTP.
"""

import argparse
import json
import logging
import os
import urllib.request
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from base_watcher import BaseWatcher, Event

logger = logging.getLogger(__name__)


class CalendarWatcher(BaseWatcher):
    """Watches Google Calendar for upcoming events."""

    CALENDAR_API = "https://www.googleapis.com/calendar/v3"

    def __init__(self, config: dict, vault_path: Path, dry_run: bool = False):
        super().__init__(config, vault_path, dry_run)
        self.api_key = os.environ.get("GOOGLE_API_KEY", "")
        self.calendar_id = os.environ.get(
            "GOOGLE_CALENDAR_ID", "primary"
        )
        self._seen_event_ids: set[str] = set()
        self._lookahead_hours = config.get("lookahead_hours", 24)

        if not self.api_key:
            logger.warning(
                "GOOGLE_API_KEY not set. Calendar watcher will not connect."
            )

    def _api_get(self, endpoint: str, params: dict) -> dict | None:
        """Make a GET request to Google Calendar API."""
        params["key"] = self.api_key
        qs = urllib.parse.urlencode(params)
        url = f"{self.CALENDAR_API}/{endpoint}?{qs}"
        try:
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            logger.error(f"Calendar API error: {e}")
            return None

    def poll(self) -> list[Event]:
        """Check for upcoming calendar events in the next N hours."""
        if not self.api_key:
            return []

        now = datetime.now(timezone.utc)
        time_min = now.isoformat()
        time_max = (now + timedelta(hours=self._lookahead_hours)).isoformat()

        data = self._api_get(
            f"calendars/{urllib.parse.quote(self.calendar_id)}/events",
            {
                "timeMin": time_min,
                "timeMax": time_max,
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": "20",
            },
        )

        if data is None:
            return []

        events = []
        for item in data.get("items", []):
            event_id = item.get("id", "")
            if event_id in self._seen_event_ids:
                continue

            summary = item.get("summary", "(no title)")
            description = item.get("description", "")
            location = item.get("location", "")
            start = item.get("start", {})
            end = item.get("end", {})
            start_time = start.get("dateTime", start.get("date", ""))
            end_time = end.get("dateTime", end.get("date", ""))
            organizer = item.get("organizer", {}).get("email", "")
            attendees = [
                a.get("email", "") for a in item.get("attendees", [])
            ]
            status = item.get("status", "confirmed")

            body = f"Event: {summary}\n"
            if location:
                body += f"Location: {location}\n"
            body += f"Start: {start_time}\nEnd: {end_time}\n"
            if organizer:
                body += f"Organizer: {organizer}\n"
            if attendees:
                body += f"Attendees: {', '.join(attendees[:10])}\n"
            if description:
                body += f"\n{description}"

            event = Event(
                source="calendar",
                event_type="upcoming-event",
                title=f"Calendar: {summary}",
                content=body,
                metadata={
                    "calendar_event_id": event_id,
                    "summary": summary,
                    "start": start_time,
                    "end": end_time,
                    "location": location,
                    "organizer": organizer,
                    "status": status,
                    "attendee_count": str(len(attendees)),
                },
            )
            events.append(event)
            self._seen_event_ids.add(event_id)

        return events


def main():
    parser = argparse.ArgumentParser(description="Calendar Watcher (Silver tier)")
    parser.add_argument(
        "--dry-run", action="store_true", help="Print events without writing files"
    )
    parser.add_argument(
        "--interval", type=int, default=300, help="Poll interval in seconds"
    )
    parser.add_argument(
        "--vault", type=str, default="./vault", help="Path to vault directory"
    )
    parser.add_argument(
        "--lookahead", type=int, default=24, help="Hours to look ahead"
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    watcher = CalendarWatcher(
        config={"lookahead_hours": args.lookahead},
        vault_path=Path(args.vault),
        dry_run=args.dry_run,
    )
    watcher.run(interval_seconds=args.interval)


if __name__ == "__main__":
    main()
