from __future__ import annotations

import json
import smtplib
from email.message import EmailMessage
from typing import Any
from urllib.request import Request, urlopen

from .config import Settings
from .db import (
    alert_send_exists,
    list_alert_channels,
    list_users_with_alerting,
    list_watchlists,
    load_run,
    record_alert_send,
)


def _trend_dict(row: Any) -> dict[str, object]:
    return {
        "book_key": str(row["book_key"]),
        "title": str(row["title"]),
        "author": str(row["author"] or "Unknown"),
        "genre": str(row["genre"] or "Unknown"),
        "score": float(row["score"]),
        "mentions": int(row["mention_count"]),
        "platforms": int(row["platform_count"]),
    }


def _segment_match(trend: dict[str, object], segment: str) -> bool:
    if segment == "all":
        return True

    text = f"{trend['genre']} {trend['title']}".lower()
    if segment == "ya":
        return ("ya" in text) or ("young adult" in text)
    if segment == "new-adult":
        return "new adult" in text
    if segment == "romantasy":
        return "romantasy" in text
    return True


def _watchlist_matches(trend: dict[str, object], watchlist: Any) -> bool:
    segment = str(watchlist["segment"] or "all").strip().lower()
    if not _segment_match(trend, segment):
        return False

    keyword = str(watchlist["keyword"] or "").strip().lower()
    if keyword:
        hay = f"{trend['title']} {trend['author']} {trend['genre']}".lower()
        if keyword not in hay:
            return False

    min_score = float(watchlist["min_score"] or 0.0)
    if float(trend["score"]) < min_score:
        return False

    return True


def _build_message(run_at: str, watchlist_name: str, trends: list[dict[str, object]], app_url: str) -> str:
    lines = [
        f"BookTrend alert: {watchlist_name}",
        f"Run: {run_at}",
        "",
    ]

    for idx, trend in enumerate(trends[:5], start=1):
        lines.append(
            f"{idx}. {trend['title']} by {trend['author']} (score {trend['score']:.2f}, mentions {trend['mentions']})"
        )

    lines.append("")
    lines.append(f"Dashboard: {app_url}")
    return "\n".join(lines)


def _send_slack(webhook_url: str, message: str) -> tuple[bool, str]:
    body = json.dumps({"text": message}).encode("utf-8")
    req = Request(webhook_url, data=body, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=20) as response:
            _ = response.read()
    except Exception as exc:
        return False, str(exc)
    return True, "sent"


def _send_email(settings: Settings, to_address: str, message: str) -> tuple[bool, str]:
    if not settings.smtp_host:
        return False, "SMTP host not configured"

    from_address = settings.smtp_from or settings.smtp_user or "booktrend@localhost"
    msg = EmailMessage()
    msg["Subject"] = "BookTrend alert"
    msg["From"] = from_address
    msg["To"] = to_address
    msg.set_content(message)

    try:
        if settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=20) as server:
                if settings.smtp_user and settings.smtp_password:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
                if settings.smtp_use_tls:
                    server.starttls()
                if settings.smtp_user and settings.smtp_password:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
    except Exception as exc:
        return False, str(exc)

    return True, "sent"


def send_channel_alert(settings: Settings, channel: Any, message: str) -> tuple[bool, str]:
    channel_type = str(channel["channel_type"]).lower()
    target = str(channel["target"]).strip()

    if channel_type == "slack":
        return _send_slack(target, message)
    if channel_type == "email":
        return _send_email(settings, target, message)
    return False, f"Unsupported channel type: {channel_type}"


def dispatch_alerts_for_run(settings: Settings, run_at: str | None) -> dict[str, int]:
    rows = load_run(settings.db_path, run_at=run_at)
    if not rows:
        return {"sent": 0, "failed": 0, "skipped": 0, "watchlists_hit": 0}

    resolved_run = str(rows[0]["run_at"])
    trends = [_trend_dict(row) for row in rows]

    sent = 0
    failed = 0
    skipped = 0
    watchlists_hit = 0

    users = list_users_with_alerting(settings.db_path)
    for user in users:
        user_id = int(user["id"])
        watchlists = list_watchlists(settings.db_path, user_id=user_id, active_only=True)
        channels = list_alert_channels(settings.db_path, user_id=user_id, active_only=True)

        if not watchlists or not channels:
            continue

        for watchlist in watchlists:
            matches = [trend for trend in trends if _watchlist_matches(trend, watchlist)]
            if not matches:
                continue

            watchlists_hit += 1
            message = _build_message(
                run_at=resolved_run,
                watchlist_name=str(watchlist["name"]),
                trends=matches,
                app_url=settings.public_base_url,
            )

            watchlist_id = int(watchlist["id"])
            for channel in channels:
                channel_id = int(channel["id"])
                if alert_send_exists(settings.db_path, user_id, watchlist_id, channel_id, resolved_run):
                    skipped += 1
                    continue

                ok, result = send_channel_alert(settings, channel, message)
                status = "sent" if ok else "failed"
                record_alert_send(
                    settings.db_path,
                    user_id=user_id,
                    watchlist_id=watchlist_id,
                    channel_id=channel_id,
                    run_at=resolved_run,
                    status=status,
                    message=result,
                )

                if ok:
                    sent += 1
                else:
                    failed += 1

    return {"sent": sent, "failed": failed, "skipped": skipped, "watchlists_hit": watchlists_hit}
