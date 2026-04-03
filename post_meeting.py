import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from claude_client import ClaudeClient
from db import Database
from lark import run_lark

logger = logging.getLogger(__name__)
UTC8 = timezone(timedelta(hours=8))


def process_post_meetings(db: Database, claude: ClaudeClient, delay_minutes: int):
    """Process meetings that ended more than delay_minutes ago."""
    now_ts = int(datetime.now(UTC8).timestamp())
    cutoff_ts = now_ts - delay_minutes * 60

    pending = db.get_pending_post_processing(cutoff_ts)
    if not pending:
        return

    logger.info(f"Post-processing {len(pending)} meeting(s)")
    for meeting in pending:
        try:
            db.update_state(meeting["event_id"], "POST_PROCESSING")
            _process(meeting, db, claude)
        except Exception as e:
            logger.error(
                f"Post-meeting failed for '{meeting['title']}' ({meeting['event_id']}): {e}"
            )
            db.increment_retry(meeting["event_id"])
            db.update_state(meeting["event_id"], "BRIEFING_SENT")  # back to retry queue


def _process(meeting: dict, db: Database, claude: ClaudeClient):
    event_id = meeting["event_id"]
    title = meeting["title"]
    attendees = meeting["attendee_ids"]

    # ── Step 1: Fetch meeting notes via calendar event ID ──────────────────
    notes_data = {}
    try:
        notes_data = run_lark(["vc", "+notes", "--calendar-event-ids", event_id])
    except Exception as e:
        logger.warning(f"Could not fetch vc notes for {event_id}: {e}")

    meeting_notes = (
        notes_data.get("meeting_notes")
        or notes_data.get("data", {}).get("meeting_notes")
        or notes_data.get("data", {}).get("notes")
        or []
    )

    if not meeting_notes:
        if meeting["retry_count"] < 6:
            logger.info(
                f"Notes not ready for '{title}' (retry {meeting['retry_count'] + 1}/6), "
                "will retry next cycle"
            )
            db.increment_retry(event_id)
            db.update_state(event_id, "BRIEFING_SENT")
            return
        logger.warning(f"Notes never arrived for '{title}', proceeding with empty content")

    note = meeting_notes[0] if meeting_notes else {}
    ai_summary = note.get("summary", "")
    raw_content = note.get("content", "")

    # If note has a doc token but no inline content, fetch the doc markdown
    if not raw_content and note.get("note_doc_token"):
        try:
            doc_data = run_lark(["docs", "+fetch", "--doc", note["note_doc_token"]])
            raw_content = doc_data.get("data", {}).get("markdown", "")
            if not ai_summary:
                ai_summary = raw_content[:500]
            logger.info(f"Fetched note doc content ({len(raw_content)} chars) for '{title}'")
        except Exception as e:
            logger.warning(f"Could not fetch note doc {note['note_doc_token']}: {e}")

    # Fetch verbatim transcript if available
    verbatim_content = ""
    if note.get("verbatim_doc_token"):
        try:
            vdoc = run_lark(["docs", "+fetch", "--doc", note["verbatim_doc_token"]])
            verbatim_content = vdoc.get("data", {}).get("markdown", "")
            logger.info(f"Fetched verbatim transcript ({len(verbatim_content)} chars) for '{title}'")
        except Exception as e:
            logger.warning(f"Could not fetch verbatim doc {note['verbatim_doc_token']}: {e}")

    # ── Step 2: Resolve attendee names ─────────────────────────────────────
    attendees_with_ids = _resolve_attendees(attendees)

    # ── Step 3: Claude extraction ──────────────────────────────────────────
    extracted = claude.extract_meeting_data(
        title=title,
        attendees_with_ids=attendees_with_ids,
        ai_summary=ai_summary,
        raw_content=raw_content,
        verbatim=verbatim_content,
    )

    # ── Step 4: Create meeting notes document ──────────────────────────────
    doc_url = None
    try:
        doc_result = run_lark([
            "docs", "+create",
            "--title", f"【纪要】{title}",
            "--markdown", extracted["doc_markdown"],
        ])
        doc_url = (
            doc_result.get("doc_url")
            or doc_result.get("data", {}).get("doc_url")
        )
        logger.info(f"Created meeting notes doc: {doc_url}")
    except Exception as e:
        logger.error(f"Failed to create notes doc for '{title}': {e}")

    # ── Step 5: Create tasks for each action item ──────────────────────────
    action_items = extracted.get("action_items", [])
    tasks_created = 0
    for item in action_items:
        try:
            args = ["task", "+create", "--summary", item["description"]]
            if item.get("due_date"):
                args += ["--due", item["due_date"]]
            if item.get("owner_open_id"):
                args += ["--assignee", item["owner_open_id"]]
            run_lark(args)
            tasks_created += 1
        except Exception as e:
            logger.warning(f"Failed to create task '{item['description']}': {e}")

    logger.info(f"Created {tasks_created}/{len(action_items)} tasks for '{title}'")

    # ── Step 6: Send summary to all attendees ──────────────────────────────
    msg = _build_summary_message(title, extracted, doc_url)
    sent, failed = 0, 0
    for open_id in attendees:
        try:
            run_lark(["im", "+messages-send", "--as", "bot", "--user-id", open_id, "--text", msg])
            sent += 1
        except Exception as e:
            logger.warning(f"Failed to send summary to {open_id}: {e}")
            failed += 1

    logger.info(f"Summary sent for '{title}': sent={sent}, failed={failed}")
    db.update_state(event_id, "DONE", notes_doc_url=doc_url)


def _resolve_attendees(open_ids: list[str]) -> list[dict]:
    result = []
    for oid in open_ids:
        try:
            data = run_lark(["contact", "+get-user", "--user-id", oid])
            name = (
                data.get("data", {}).get("user", {}).get("name")
                or data.get("user", {}).get("name")
                or oid
            )
            result.append({"open_id": oid, "name": name})
        except Exception:
            result.append({"open_id": oid, "name": oid})
    return result


def _build_summary_message(title: str, extracted: dict, doc_url: Optional[str]) -> str:
    parts = [f"【会议纪要】{title}\n"]

    summary = extracted.get("summary", "")
    if summary:
        parts.append(f"📝 摘要：{summary}\n")

    decisions = extracted.get("decisions", [])
    if decisions:
        parts.append("✅ 主要决策：")
        parts.extend(f"  • {d}" for d in decisions)
        parts.append("")

    action_items = extracted.get("action_items", [])
    if action_items:
        parts.append(f"📌 行动项（共 {len(action_items)} 条，已自动创建飞书任务）：")
        for item in action_items:
            due = f"（截止 {item['due_date']}）" if item.get("due_date") else ""
            parts.append(f"  • {item['description']}{due}")
        parts.append("")

    if doc_url:
        parts.append(f"📄 完整纪要：{doc_url}")

    return "\n".join(parts)
