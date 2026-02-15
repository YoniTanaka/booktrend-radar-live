from __future__ import annotations

import re
from collections.abc import Iterable

from ..models import BookCandidate, Mention

BY_PATTERN = re.compile(
    r'\b(?P<title>[A-Z][A-Za-z0-9\'":&\-]+(?:\s+[A-Z][A-Za-z0-9\'":&\-]+){0,7})\s+by\s+(?P<author>[A-Z][A-Za-z\'.\-]+(?:\s+[A-Z][A-Za-z\'.\-]+){0,3})\b'
)
QUOTED_PATTERN = re.compile(r"[\"“](?P<title>[^\"”]{2,80})[\"”]")
HASHTAG_TITLE_PATTERN = re.compile(r"#([A-Z][a-z]+(?:[A-Z][a-z]+){1,5})")

GENRE_HINTS = {
    "ya": ["ya", "young adult", "high school", "teen", "booktok ya"],
    "new adult": ["new adult", "college romance", "na romance", "twenty-something"],
    "romantasy": ["romantasy", "fantasy romance", "fae", "dragon rider"],
}

STOP_TITLES = {
    "BookTok",
    "TikTok",
    "Amazon",
    "Goodreads",
    "New Adult",
    "Young Adult",
}


class BookExtractor:
    def __init__(self, target_segments: Iterable[str] | None = None) -> None:
        self.target_segments = [seg.lower() for seg in (target_segments or [])]

    @staticmethod
    def _clean_title(raw: str) -> str:
        title = re.sub(r"\s+", " ", raw).strip(" .,!?:;#")
        return title

    @staticmethod
    def _camel_to_title(tag_body: str) -> str:
        words = re.findall(r"[A-Z][a-z]*|[0-9]+", tag_body)
        return " ".join(words)

    def _infer_genre_hint(self, text: str, hashtags: list[str]) -> str | None:
        bucket = f"{text.lower()} {' '.join(h.lower() for h in hashtags)}"
        for genre, terms in GENRE_HINTS.items():
            if any(term in bucket for term in terms):
                return genre
        return None

    def _from_by_pattern(self, mention: Mention) -> list[BookCandidate]:
        out: list[BookCandidate] = []
        for match in BY_PATTERN.finditer(mention.text):
            title = self._clean_title(match.group("title"))
            author = self._clean_title(match.group("author"))
            if title in STOP_TITLES or len(title.split()) < 2:
                continue
            out.append(
                BookCandidate(
                    title=title,
                    author=author,
                    mention=mention,
                    confidence=0.92,
                    genre_hint=self._infer_genre_hint(mention.text, mention.hashtags),
                )
            )
        return out

    def _from_quotes(self, mention: Mention) -> list[BookCandidate]:
        out: list[BookCandidate] = []
        for match in QUOTED_PATTERN.finditer(mention.text):
            title = self._clean_title(match.group("title"))
            if title in STOP_TITLES or len(title) < 3:
                continue
            out.append(
                BookCandidate(
                    title=title,
                    author=None,
                    mention=mention,
                    confidence=0.66,
                    genre_hint=self._infer_genre_hint(mention.text, mention.hashtags),
                )
            )
        return out

    def _from_hashtags(self, mention: Mention) -> list[BookCandidate]:
        out: list[BookCandidate] = []

        tags = set(mention.hashtags)
        tags.update(tag_match.group(1) for tag_match in HASHTAG_TITLE_PATTERN.finditer(mention.text))

        for tag in tags:
            if not tag:
                continue
            title = self._camel_to_title(tag)
            if len(title.split()) < 2 or title in STOP_TITLES:
                continue
            out.append(
                BookCandidate(
                    title=title,
                    author=None,
                    mention=mention,
                    confidence=0.52,
                    genre_hint=self._infer_genre_hint(mention.text, mention.hashtags),
                )
            )

        return out

    def extract(self, mentions: list[Mention]) -> list[BookCandidate]:
        candidates: list[BookCandidate] = []

        for mention in mentions:
            candidates.extend(self._from_by_pattern(mention))
            candidates.extend(self._from_quotes(mention))
            candidates.extend(self._from_hashtags(mention))

        # Deduplicate same title+author inside a single mention.
        seen: set[tuple[str, str, str]] = set()
        deduped: list[BookCandidate] = []
        for candidate in candidates:
            key = (
                candidate.title.lower(),
                (candidate.author or "").lower(),
                candidate.mention.url,
            )
            if key in seen:
                continue
            seen.add(key)
            deduped.append(candidate)

        return deduped
