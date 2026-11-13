"""Shared validation helpers for writer outputs and quality control."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

PERSIAN_LETTER = re.compile(r"[\u0600-\u06FF]")
LATIN_LETTER = re.compile(r"[A-Za-z]")
URL_RE = re.compile(r"https?://[^\s<>\"')]+")
WORD_RE = re.compile(r"\S+")


def persian_letter_ratio(text: str) -> float:
    persian = len(PERSIAN_LETTER.findall(text))
    latin = len(LATIN_LETTER.findall(text))
    total = persian + latin
    return persian / total if total else 0.0


def word_count(text: str) -> int:
    return len(WORD_RE.findall(text or ""))


def character_count(text: str) -> int:
    return len(text or "")


def extract_urls(text: str) -> list[str]:
    return URL_RE.findall(text or "")


def is_valid_http_url(url: str) -> bool:
    parsed = urlsplit(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.hostname)


def unexpected_urls(urls: list[str], allowed_urls: list[str]) -> list[str]:
    """Return URLs not present in the Research Brief source list."""

    normalized_allowed = {url.rstrip("/") for url in allowed_urls if url}
    return [url for url in urls if url.rstrip("/") not in normalized_allowed]


def contains_any(text: str, terms: tuple[str, ...]) -> bool:
    lowered = text.casefold()
    return any(term.casefold() in lowered for term in terms)


def contains_emoji_marker(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)
