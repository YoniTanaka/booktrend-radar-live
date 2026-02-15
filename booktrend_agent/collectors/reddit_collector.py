from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..http import http_get_json
from ..models import Mention
from .base import MentionCollector


class RedditCollector(MentionCollector):
    def __init__(self, subreddits: list[str], user_agent: str = "booktrend-agent/0.1") -> None:
        self.subreddits = subreddits
        self.user_agent = user_agent

    def _fetch_listing(self, subreddit: str, sort: str, limit: int) -> list[dict[str, Any]]:
        url = f"https://www.reddit.com/r/{subreddit}/{sort}.json"
        payload = http_get_json(url, params={"limit": min(limit, 100)}, timeout=15)
        return payload.get("data", {}).get("children", [])

    def collect(self, since: datetime | None = None, limit: int = 100) -> list[Mention]:
        mentions: list[Mention] = []

        for subreddit in self.subreddits:
            per_feed = max(10, min(100, limit // max(1, len(self.subreddits))))
            for sort in ("new", "hot"):
                try:
                    posts = self._fetch_listing(subreddit, sort, per_feed)
                except Exception:
                    continue

                for post in posts:
                    data = post.get("data", {})
                    created = datetime.fromtimestamp(float(data.get("created_utc", 0.0)), tz=timezone.utc)
                    if since and created < since:
                        continue

                    text = data.get("title", "")
                    body = data.get("selftext", "")
                    full_text = f"{text}\n{body}".strip()
                    if not full_text:
                        continue

                    mentions.append(
                        Mention(
                            source=f"reddit:r/{subreddit}",
                            platform="reddit",
                            text=full_text,
                            url=f"https://www.reddit.com{data.get('permalink', '')}",
                            created_at=created,
                            author_handle=data.get("author"),
                            likes=int(data.get("score", 0)),
                            comments=int(data.get("num_comments", 0)),
                            shares=0,
                            views=0,
                            hashtags=[],
                        )
                    )

        return mentions[:limit]
