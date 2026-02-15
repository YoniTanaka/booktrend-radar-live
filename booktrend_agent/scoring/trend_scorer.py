from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..models import BookCandidate, BookTrend, CanonicalBook


@dataclass
class _Agg:
    book: CanonicalBook
    mention_count: int = 0
    engagement_total: float = 0.0
    platforms: set[str] = field(default_factory=set)
    sources: set[str] = field(default_factory=set)
    genre_hits: int = 0


class TrendScorer:
    def __init__(self, target_segments: list[str]) -> None:
        self.target_segments = [seg.lower().strip() for seg in target_segments if seg.strip()]

    def _segment_boost(self, genre_text: str | None) -> float:
        if not genre_text:
            return 0.0
        lowered = genre_text.lower()
        if any(seg in lowered for seg in self.target_segments):
            return 4.0
        if "young adult" in lowered or lowered.strip() == "ya":
            return 4.0
        return 0.0

    def score(
        self,
        resolved_candidates: list[tuple[BookCandidate, CanonicalBook]],
        previous_counts: dict[str, int],
    ) -> list[BookTrend]:
        by_book: dict[str, _Agg] = {}

        for candidate, canonical in resolved_candidates:
            agg = by_book.setdefault(canonical.key, _Agg(book=canonical))
            agg.mention_count += 1
            agg.engagement_total += candidate.mention.engagement
            agg.platforms.add(candidate.mention.platform)
            agg.sources.add(candidate.mention.source)
            if candidate.genre_hint:
                agg.genre_hits += 1
            if not agg.book.genre and candidate.genre_hint:
                agg.book.genre = candidate.genre_hint

        trends: list[BookTrend] = []
        for book_key, agg in by_book.items():
            prev = previous_counts.get(book_key, 0)
            velocity = (agg.mention_count - prev) / max(1, prev)

            volume_component = math.log1p(agg.mention_count) * 14.0
            engagement_component = math.log1p(agg.engagement_total) * 2.3
            spread_component = len(agg.platforms) * 3.5
            velocity_component = max(-4.0, min(velocity, 10.0)) * 2.2
            genre_component = self._segment_boost(agg.book.genre) + min(3.0, agg.genre_hits * 0.25)

            score = volume_component + engagement_component + spread_component + velocity_component + genre_component

            trends.append(
                BookTrend(
                    book=agg.book,
                    score=round(score, 3),
                    mention_count=agg.mention_count,
                    engagement_total=round(agg.engagement_total, 3),
                    platforms=agg.platforms,
                    velocity=round(velocity, 3),
                    sources=sorted(agg.sources),
                )
            )

        trends.sort(key=lambda item: (item.score, item.mention_count, item.engagement_total), reverse=True)
        return trends
