from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


@dataclass
class Mention:
    source: str
    platform: str
    text: str
    url: str
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    author_handle: Optional[str] = None
    likes: int = 0
    comments: int = 0
    shares: int = 0
    views: int = 0
    hashtags: list[str] = field(default_factory=list)

    @property
    def engagement(self) -> float:
        # Weighted engagement; views are discounted because they are high-volume.
        return float(self.likes + (1.2 * self.comments) + (1.5 * self.shares) + (0.02 * self.views))


@dataclass
class BookCandidate:
    title: str
    author: Optional[str]
    mention: Mention
    confidence: float
    genre_hint: Optional[str] = None


@dataclass
class CanonicalBook:
    key: str
    title: str
    author: Optional[str]
    genre: Optional[str]
    resolver: str


@dataclass
class BookTrend:
    book: CanonicalBook
    score: float
    mention_count: int
    engagement_total: float
    platforms: set[str]
    velocity: float
    sources: list[str]
