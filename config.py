import os
from dataclasses import dataclass


@dataclass
class Config:
    kimi_api_key: str
    poll_interval_minutes: int = 15
    briefing_lead_minutes: int = 60
    post_meeting_delay_minutes: int = 30
    max_retries: int = 3
    db_path: str = "meetings.db"
    model: str = "moonshot-v1-8k"
    api_base_url: str = "https://api.moonshot.cn/v1"


def load_config() -> Config:
    api_key = os.environ.get("MOONSHOT_API_KEY")
    if not api_key:
        raise ValueError("MOONSHOT_API_KEY environment variable is required")
    return Config(
        kimi_api_key=api_key,
        poll_interval_minutes=int(os.environ.get("POLL_INTERVAL_MINUTES", "15")),
        briefing_lead_minutes=int(os.environ.get("BRIEFING_LEAD_MINUTES", "60")),
        post_meeting_delay_minutes=int(os.environ.get("POST_MEETING_DELAY_MINUTES", "30")),
        max_retries=int(os.environ.get("MAX_RETRIES", "3")),
        db_path=os.environ.get("DB_PATH", "meetings.db"),
        model=os.environ.get("KIMI_MODEL", "moonshot-v1-8k"),
        api_base_url=os.environ.get("KIMI_BASE_URL", "https://api.moonshot.cn/v1"),
    )
