from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*_args, **_kwargs) -> bool:
        return False


@dataclass
class Settings:
    db_path: Path
    timezone: str
    enable_tiktok: bool
    enable_reddit: bool
    enable_news: bool
    tiktok_provider: str
    tiktok_apify_token: str
    tiktok_apify_actor_id: str
    tiktok_max_items: int
    tiktok_file_path: Path
    reddit_subreddits: list[str]
    reddit_post_limit: int
    news_query: str
    news_max_items: int
    target_segments: list[str]
    app_secret: str
    session_days: int
    public_base_url: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    smtp_from: str
    smtp_use_tls: bool
    smtp_use_ssl: bool
    auto_scan_enabled: bool
    auto_scan_interval_minutes: int
    auto_scan_lookback_hours: int
    auto_scan_limit_per_source: int
    auto_scan_run_on_start: bool
    auth_enabled: bool


def _as_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_list(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def load_settings() -> Settings:
    load_dotenv(override=False)

    return Settings(
        db_path=Path(os.getenv("BOOKTREND_DB_PATH", "data/booktrend.sqlite3")),
        timezone=os.getenv("TIMEZONE", "America/New_York"),
        enable_tiktok=_as_bool(os.getenv("ENABLE_TIKTOK", "true"), True),
        enable_reddit=_as_bool(os.getenv("ENABLE_REDDIT", "true"), True),
        enable_news=_as_bool(os.getenv("ENABLE_NEWS", "true"), True),
        tiktok_provider=os.getenv("TIKTOK_PROVIDER", "file").strip().lower(),
        tiktok_apify_token=os.getenv("TIKTOK_APIFY_TOKEN", "").strip(),
        tiktok_apify_actor_id=os.getenv("TIKTOK_APIFY_ACTOR_ID", "").strip(),
        tiktok_max_items=int(os.getenv("TIKTOK_MAX_ITEMS", "60")),
        tiktok_file_path=Path(os.getenv("TIKTOK_FILE_PATH", "data/tiktok_seed.json")),
        reddit_subreddits=_as_list(os.getenv("REDDIT_SUBREDDITS", "YAlit,books,RomanceBooks,suggestmeabook")),
        reddit_post_limit=int(os.getenv("REDDIT_POST_LIMIT", "50")),
        news_query=os.getenv("NEWS_QUERY", "BookTok YA New Adult books"),
        news_max_items=int(os.getenv("NEWS_MAX_ITEMS", "40")),
        target_segments=_as_list(os.getenv("TARGET_SEGMENTS", "ya,new adult,romantasy")),
        app_secret=os.getenv("APP_SECRET", "dev-change-this-secret"),
        session_days=int(os.getenv("SESSION_DAYS", "14")),
        public_base_url=os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:8000"),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_user=os.getenv("SMTP_USER", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", "").strip(),
        smtp_from=os.getenv("SMTP_FROM", "").strip(),
        smtp_use_tls=_as_bool(os.getenv("SMTP_USE_TLS", "true"), True),
        smtp_use_ssl=_as_bool(os.getenv("SMTP_USE_SSL", "false"), False),
        auto_scan_enabled=_as_bool(os.getenv("AUTO_SCAN_ENABLED", "true"), True),
        auto_scan_interval_minutes=int(os.getenv("AUTO_SCAN_INTERVAL_MINUTES", "60")),
        auto_scan_lookback_hours=int(os.getenv("AUTO_SCAN_LOOKBACK_HOURS", "24")),
        auto_scan_limit_per_source=int(os.getenv("AUTO_SCAN_LIMIT_PER_SOURCE", "120")),
        auto_scan_run_on_start=_as_bool(os.getenv("AUTO_SCAN_RUN_ON_START", "false"), False),
        auth_enabled=_as_bool(os.getenv("AUTH_ENABLED", "false"), False),
    )
