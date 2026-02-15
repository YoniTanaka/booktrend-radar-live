from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from ..http import http_get_json
from ..models import BookCandidate, CanonicalBook


class BookCanonicalizer:
    def __init__(self) -> None:
        self._cache: dict[str, CanonicalBook] = {}

    @staticmethod
    def _norm(text: str) -> str:
        txt = unicodedata.normalize("NFKD", text)
        txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
        txt = re.sub(r"[^A-Za-z0-9\s]", " ", txt.lower())
        return re.sub(r"\s+", " ", txt).strip()

    def _fallback(self, candidate: BookCandidate) -> CanonicalBook:
        title_key = self._norm(candidate.title)
        author_key = self._norm(candidate.author) if candidate.author else "unknown"
        return CanonicalBook(
            key=f"fallback:{title_key}:{author_key}",
            title=candidate.title,
            author=candidate.author,
            genre=candidate.genre_hint,
            resolver="fallback",
        )

    def _from_google_books(self, candidate: BookCandidate) -> CanonicalBook | None:
        title = candidate.title
        author = candidate.author
        query = f"intitle:{title}"
        if author:
            query += f"+inauthor:{author}"

        payload = http_get_json(
            "https://www.googleapis.com/books/v1/volumes",
            params={"q": query, "maxResults": 5, "printType": "books"},
            timeout=15,
        )
        items = payload.get("items", [])
        if not items:
            return None

        best_item: dict[str, Any] | None = None
        best_score = -1.0
        for item in items:
            volume = item.get("volumeInfo", {})
            raw_title = str(volume.get("title", "")).strip()
            raw_author = ", ".join(volume.get("authors", []) or [])
            if not raw_title:
                continue

            title_score = self._ratio(self._norm(candidate.title), self._norm(raw_title))
            author_score = 100.0
            if candidate.author and raw_author:
                author_score = self._ratio(self._norm(candidate.author), self._norm(raw_author))

            score = (0.75 * title_score) + (0.25 * author_score)
            if score > best_score:
                best_score = score
                best_item = item

        if not best_item or best_score < 70:
            return None

        volume = best_item.get("volumeInfo", {})
        volume_id = best_item.get("id")
        categories = volume.get("categories", []) or []
        genre = categories[0] if categories else candidate.genre_hint

        return CanonicalBook(
            key=f"google:{volume_id}" if volume_id else self._norm(candidate.title),
            title=volume.get("title", candidate.title),
            author=", ".join(volume.get("authors", []) or []) or candidate.author,
            genre=genre,
            resolver="google_books",
        )

    def resolve(self, candidate: BookCandidate) -> CanonicalBook:
        cache_key = f"{self._norm(candidate.title)}::{self._norm(candidate.author or '')}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        resolved: CanonicalBook | None = None
        try:
            resolved = self._from_google_books(candidate)
        except Exception:
            resolved = None

        book = resolved or self._fallback(candidate)
        self._cache[cache_key] = book
        return book
    @staticmethod
    def _ratio(a: str, b: str) -> float:
        return SequenceMatcher(a=a, b=b).ratio() * 100.0
