from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .collectors import NewsCollector, RedditCollector, TikTokCollector
from .config import Settings
from .db import fetch_previous_counts, init_db, save_snapshot
from .extraction import BookCanonicalizer, BookExtractor
from .models import Mention
from .scoring import TrendScorer


class TrendPipeline:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.extractor = BookExtractor(settings.target_segments)
        self.canonicalizer = BookCanonicalizer()
        self.scorer = TrendScorer(settings.target_segments)

    def _collectors(self):
        collectors = []
        if self.settings.enable_tiktok:
            collectors.append(
                TikTokCollector(
                    provider=self.settings.tiktok_provider,
                    max_items=self.settings.tiktok_max_items,
                    apify_token=self.settings.tiktok_apify_token,
                    apify_actor_id=self.settings.tiktok_apify_actor_id,
                    file_path=self.settings.tiktok_file_path,
                )
            )
        if self.settings.enable_reddit:
            collectors.append(RedditCollector(subreddits=self.settings.reddit_subreddits))
        if self.settings.enable_news:
            collectors.append(NewsCollector(query=self.settings.news_query))
        return collectors

    def _collect_mentions(self, since: datetime, limit_per_source: int) -> list[Mention]:
        mentions: list[Mention] = []
        for collector in self._collectors():
            try:
                source_mentions = collector.collect(since=since, limit=limit_per_source)
            except Exception:
                source_mentions = []
            mentions.extend(source_mentions)
        return mentions

    def run_once(self, lookback_hours: int = 24, limit_per_source: int = 80) -> dict[str, int | str]:
        init_db(self.settings.db_path)

        since = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        mentions = self._collect_mentions(since=since, limit_per_source=limit_per_source)

        candidates = self.extractor.extract(mentions)
        resolved = [(candidate, self.canonicalizer.resolve(candidate)) for candidate in candidates]

        previous_counts = fetch_previous_counts(self.settings.db_path)
        trends = self.scorer.score(resolved, previous_counts)

        run_at = save_snapshot(self.settings.db_path, trends)

        return {
            "run_at": run_at,
            "mentions": len(mentions),
            "candidates": len(candidates),
            "trends": len(trends),
        }
