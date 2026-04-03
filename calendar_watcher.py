import logging
from datetime import datetime, timedelta, timezone
from typing import Union

from db import Database
from lark import run_lark

logger = logging.getLogger(__name__)
UTC8 = timezone(timedelta(hours=8))


def sync_upcoming_meetings(db: Database, look_ahead_hours: int = 25) -> int:
    """Poll calendar and upsert upcoming meetings into DB. Returns count synced."""
    now = datetime.now(UTC8)
    end = now + timedelta(hours=look_ahead_hours)

    try:
        data = run_lark([
            "calendar", "+agenda",
            "--start", now.isoformat(),
            "--end", end.isoformat(),
        ])
    except Exception as e:
        logger.error(f"Failed to fetch calendar agenda: {e}")
        return 0

    # +agenda returns {"data": [...]} in real API; mock uses {"events": [...]}
    raw_events = data.get("data") or data.get("events", []) if isinstance(data, dict) else []
    synced = 0
    for event in raw_events:
        event_id = event.get("event_id")
        if not event_id:
            continue

        try:
            start_ts = _parse_ts(event.get("start_time", ""))
            end_ts = _parse_ts(event.get("end_time", ""))
        except Exception as e:
            logger.warning(f"Skipping event {event_id} due to bad timestamps: {e}")
            continue

        attendee_ids = _fetch_attendee_ids(event_id)

        db.upsert(
            event_id=event_id,
            title=event.get("summary", "未命名会议"),
            start_time=start_ts,
            end_time=end_ts,
            attendee_ids=attendee_ids,
        )
        synced += 1

    logger.info(f"Calendar sync: {synced} events upserted (look-ahead {look_ahead_hours}h)")
    return synced


def _fetch_attendee_ids(event_id: str) -> list[str]:
    """Fetch user open_ids for a calendar event via event.attendees list."""
    import json as _json
    try:
        data = run_lark([
            "calendar", "event.attendees", "list",
            "--params", _json.dumps({"calendar_id": "primary", "event_id": event_id}),
        ])
        items = data.get("data", {}).get("items", []) if isinstance(data, dict) else []
        return [
            item["user_id"]
            for item in items
            if item.get("type") == "user" and item.get("user_id")
        ]
    except Exception as e:
        logger.warning(f"Could not fetch attendees for {event_id}: {e}")
        return []


def _parse_ts(value: Union[str, int, dict]) -> int:
    # Real API returns {"datetime": "2026-...", "timezone": "..."} or unix int
    if isinstance(value, dict):
        value = value.get("datetime") or value.get("timestamp", 0)
    if isinstance(value, int):
        return value
    # ISO 8601 string
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC8)
    return int(dt.timestamp())
