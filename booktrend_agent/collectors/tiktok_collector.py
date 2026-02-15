from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..http import http_post_json
from ..models import Mention
from .base import MentionCollector


class TikTokCollector(MentionCollector):
    def __init__(
        self,
        provider: str,
        max_items: int,
        apify_token: str = "",
        apify_actor_id: str = "",
        file_path: Path | None = None,
        hashtags: list[str] | None = None,
    ) -> None:
        self.provider = provider
        self.max_items = max_items
        self.apify_token = apify_token
        self.apify_actor_id = apify_actor_id
        self.file_path = file_path
        self.hashtags = hashtags or ["booktok", "yalit", "newadult", "romantasy"]

    def _collect_from_file(self) -> list[dict[str, Any]]:
        if not self.file_path or not self.file_path.exists():
            return []
        try:
            data = json.loads(self.file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []

        if isinstance(data, list):
            return data
        return data.get("items", []) if isinstance(data, dict) else []

    def _collect_from_apify(self) -> list[dict[str, Any]]:
        if not self.apify_token or not self.apify_actor_id:
            return []

        url = f"https://api.apify.com/v2/acts/{self.apify_actor_id}/run-sync-get-dataset-items"
        payload = {
            "excludePinnedPosts": True,
            "resultsPerPage": min(self.max_items, 200),
            "searchQueries": [f"#{tag}" for tag in self.hashtags],
            "searchSection": "/video",
            "shouldDownloadCovers": False,
            "shouldDownloadSlideshowImages": False,
            "shouldDownloadSubtitles": False,
            "shouldDownloadVideos": False,
        }

        response = http_post_json(url, payload=payload, params={"token": self.apify_token}, timeout=60)
        if not isinstance(response, list):
            return []
        return response

    def _normalize_items(self, items: list[dict[str, Any]], since: datetime | None) -> list[Mention]:
        mentions: list[Mention] = []

        for item in items[: self.max_items]:
            text = (item.get("text") or item.get("desc") or "").strip()
            if not text:
                continue

            create_time = item.get("createTimeISO") or item.get("createTime")
            created_at = datetime.now(timezone.utc)
            if isinstance(create_time, str):
                try:
                    created_at = datetime.fromisoformat(create_time.replace("Z", "+00:00"))
                except ValueError:
                    pass
            elif isinstance(create_time, (int, float)):
                created_at = datetime.fromtimestamp(float(create_time), tz=timezone.utc)

            if since and created_at < since:
                continue

            stats = item.get("stats") or {}
            author = item.get("authorMeta") or {}
            hashtags = [tag.get("name", "") for tag in item.get("hashtags", []) if isinstance(tag, dict)]

            mentions.append(
                Mention(
                    source="tiktok",
                    platform="tiktok",
                    text=text,
                    url=item.get("webVideoUrl") or item.get("url") or "",
                    created_at=created_at,
                    author_handle=author.get("name") or author.get("nickName") or item.get("author"),
                    likes=int(stats.get("diggCount", item.get("diggCount", 0)) or 0),
                    comments=int(stats.get("commentCount", item.get("commentCount", 0)) or 0),
                    shares=int(stats.get("shareCount", item.get("shareCount", 0)) or 0),
                    views=int(stats.get("playCount", item.get("playCount", 0)) or 0),
                    hashtags=hashtags,
                )
            )

        return mentions

    def collect(self, since: datetime | None = None, limit: int = 100) -> list[Mention]:
        items: list[dict[str, Any]]
        if self.provider == "apify":
            try:
                items = self._collect_from_apify()
            except Exception:
                items = []
        else:
            items = self._collect_from_file()

        mentions = self._normalize_items(items, since)
        return mentions[:limit]
