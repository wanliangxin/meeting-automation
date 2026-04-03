import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from typing import Optional


class Database:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init(self):
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS meetings (
                    event_id      TEXT PRIMARY KEY,
                    title         TEXT NOT NULL,
                    start_time    INTEGER NOT NULL,
                    end_time      INTEGER NOT NULL,
                    attendee_ids  TEXT NOT NULL DEFAULT '[]',
                    state         TEXT NOT NULL DEFAULT 'UPCOMING',
                    notes_doc_url TEXT,
                    retry_count   INTEGER NOT NULL DEFAULT 0,
                    created_at    INTEGER NOT NULL
                )
            """)

    def upsert(self, event_id: str, title: str, start_time: int,
               end_time: int, attendee_ids: list[str]):
        with self._conn() as conn:
            conn.execute("""
                INSERT INTO meetings
                    (event_id, title, start_time, end_time, attendee_ids, state, created_at)
                VALUES (?, ?, ?, ?, ?, 'UPCOMING', ?)
                ON CONFLICT(event_id) DO UPDATE SET
                    title        = excluded.title,
                    start_time   = excluded.start_time,
                    end_time     = excluded.end_time,
                    attendee_ids = excluded.attendee_ids
            """, (event_id, title, start_time, end_time,
                  json.dumps(attendee_ids), int(datetime.now().timestamp())))

    def get(self, event_id: str) -> Optional[dict]:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM meetings WHERE event_id = ?", (event_id,)
            ).fetchone()
            return self._row_to_dict(row) if row else None

    def update_state(self, event_id: str, state: str, notes_doc_url: Optional[str] = None):
        with self._conn() as conn:
            if notes_doc_url:
                conn.execute(
                    "UPDATE meetings SET state = ?, notes_doc_url = ? WHERE event_id = ?",
                    (state, notes_doc_url, event_id),
                )
            else:
                conn.execute(
                    "UPDATE meetings SET state = ? WHERE event_id = ?",
                    (state, event_id),
                )

    def increment_retry(self, event_id: str):
        with self._conn() as conn:
            conn.execute(
                "UPDATE meetings SET retry_count = retry_count + 1 WHERE event_id = ?",
                (event_id,),
            )

    def get_pending_briefings(self, cutoff_ts: int) -> list[dict]:
        """Meetings that start within cutoff_ts and haven't had a briefing sent."""
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT * FROM meetings
                WHERE state = 'UPCOMING' AND start_time <= ?
            """, (cutoff_ts,)).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def get_pending_post_processing(self, cutoff_ts: int) -> list[dict]:
        """Meetings that ended before cutoff_ts and need post-processing."""
        with self._conn() as conn:
            rows = conn.execute("""
                SELECT * FROM meetings
                WHERE state IN ('BRIEFING_SENT', 'POST_PROCESSING')
                  AND end_time <= ?
                  AND retry_count <= 6
            """, (cutoff_ts,)).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def _row_to_dict(self, row) -> dict:
        d = dict(row)
        d["attendee_ids"] = json.loads(d["attendee_ids"])
        return d
