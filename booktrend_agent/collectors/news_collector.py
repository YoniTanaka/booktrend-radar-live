from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

from ..http import http_get_text
from ..models import Mention
from .base import MentionCollector


class NewsCollector(MentionCollector):
    def __init__(self, query: str) -> None:
        self.query = query

    def collect(self, since: datetime | None = None, limit: int = 100) -> list[Mention]:
        url = "https://news.google.com/rss/search"
        query = self.query.replace(" ", "+")
        feed_url = f"{url}?q={query}&hl=en-US&gl=US&ceid=US:en"

        try:
            xml_text = http_get_text(feed_url, timeout=15)
            root = ElementTree.fromstring(xml_text)
        except Exception:
            return []

        mentions: list[Mention] = []
        items = root.findall("./channel/item")

        for item in items[:limit]:
            published_dt = datetime.now(timezone.utc)
            pub_date = item.findtext("pubDate")
            if pub_date:
                try:
                    published_dt = parsedate_to_datetime(pub_date).astimezone(timezone.utc)
                except Exception:
                    pass

            if since and published_dt < since:
                continue

            title = item.findtext("title") or ""
            summary = item.findtext("description") or ""
            text = f"{title}\n{summary}".strip()
            if not text:
                continue

            mentions.append(
                Mention(
                    source="google-news-rss",
                    platform="web",
                    text=text,
                    url=item.findtext("link") or "",
                    created_at=published_dt,
                    likes=0,
                    comments=0,
                    shares=0,
                    views=0,
                )
            )

        return mentions
