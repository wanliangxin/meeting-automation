import logging
from datetime import datetime, timedelta, timezone

from claude_client import ClaudeClient
from db import Database
from lark import run_lark

logger = logging.getLogger(__name__)
UTC8 = timezone(timedelta(hours=8))


def send_briefings(db: Database, claude: ClaudeClient, lead_minutes: int):
    """Send pre-meeting briefings for meetings starting within lead_minutes."""
    now_ts = int(datetime.now(UTC8).timestamp())
    cutoff_ts = now_ts + lead_minutes * 60

    pending = db.get_pending_briefings(cutoff_ts)
    if not pending:
        return

    logger.info(f"Sending briefings for {len(pending)} upcoming meeting(s)")
    for meeting in pending:
        try:
            _send_briefing(meeting, db, claude)
        except Exception as e:
            logger.error(
                f"Briefing failed for '{meeting['title']}' ({meeting['event_id']}): {e}"
            )


def _send_briefing(meeting: dict, db: Database, claude: ClaudeClient):
    event_id = meeting["event_id"]
    title = meeting["title"]
    attendees = meeting["attendee_ids"]

    start_dt = datetime.fromtimestamp(meeting["start_time"], UTC8)
    time_str = start_dt.strftime("%Y-%m-%d %H:%M")

    # Gather related docs (best-effort)
    related_docs: list[dict] = []
    try:
        result = run_lark(["docs", "+search", "--query", title])
        items = result.get("items", []) if isinstance(result, dict) else []
        related_docs = items[:3]
    except Exception as e:
        logger.warning(f"Could not fetch related docs: {e}")

    # Gather related tasks (best-effort, filter by title keywords)
    related_tasks: list[dict] = []
    try:
        result = run_lark(["task", "+get-my-tasks"])
        all_tasks = result.get("items", []) if isinstance(result, dict) else []
        keywords = set(title.lower().split())
        related_tasks = [
            t for t in all_tasks
            if keywords & set(t.get("summary", "").lower().split())
        ][:5]
    except Exception as e:
        logger.warning(f"Could not fetch related tasks: {e}")

    briefing_text = claude.generate_briefing(
        title=title,
        time_str=time_str,
        attendees=attendees,
        description="",
        docs=related_docs,
        tasks=related_tasks,
    )

    sent, failed = 0, 0
    for open_id in attendees:
        try:
            run_lark(["im", "+messages-send", "--as", "bot", "--user-id", open_id, "--text", briefing_text])
            sent += 1
        except Exception as e:
            logger.warning(f"Failed to send briefing to {open_id}: {e}")
            failed += 1

    logger.info(
        f"Briefing for '{title}': sent={sent}, failed={failed}, "
        f"total_attendees={len(attendees)}"
    )
    if sent > 0:
        db.update_state(event_id, "BRIEFING_SENT")
    else:
        logger.warning(
            f"Briefing for '{title}' ({event_id}): no messages sent "
            f"(attendees={len(attendees)}), state kept as UPCOMING for retry"
        )
