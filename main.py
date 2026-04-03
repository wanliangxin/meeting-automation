"""
Meeting Automation — entry point.

Runs a polling loop every POLL_INTERVAL_MINUTES minutes:
  1. Sync upcoming calendar events into SQLite
  2. Send pre-meeting briefings (T-60min before start)
  3. Process post-meeting notes (T+30min after end)

Usage:
    export MOONSHOT_API_KEY=sk-...
    python main.py
"""

import logging
import time

from briefing import send_briefings
from calendar_watcher import sync_upcoming_meetings
from claude_client import ClaudeClient
from config import load_config
from db import Database
from post_meeting import process_post_meetings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def run_once(db: Database, claude: ClaudeClient, config) -> None:
    sync_upcoming_meetings(db)
    send_briefings(db, claude, config.briefing_lead_minutes)
    process_post_meetings(db, claude, config.post_meeting_delay_minutes)


def main() -> None:
    config = load_config()
    db = Database(config.db_path)
    claude = ClaudeClient(config.kimi_api_key, config.model, config.api_base_url)

    logger.info(
        f"Meeting automation started | "
        f"poll={config.poll_interval_minutes}min | "
        f"briefing_lead={config.briefing_lead_minutes}min | "
        f"post_delay={config.post_meeting_delay_minutes}min | "
        f"model={config.model}"
    )

    while True:
        try:
            run_once(db, claude, config)
        except Exception as e:
            logger.error(f"Unexpected error in poll cycle: {e}", exc_info=True)
        logger.info(f"Sleeping {config.poll_interval_minutes}min until next cycle…")
        time.sleep(config.poll_interval_minutes * 60)


if __name__ == "__main__":
    main()
