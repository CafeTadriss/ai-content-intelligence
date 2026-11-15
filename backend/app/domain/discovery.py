"""Shared automated-discovery vocabulary.

The source keys are part of the API contract and are referenced by schemas,
services and tests. Keeping them in the domain layer avoids importing a service
from a schema.
"""

from __future__ import annotations

SOURCE_KEYS: tuple[str, ...] = ("youtube_latest", "youtube_popular", "web_search", "rss")

FREQUENCY_HOURS: dict[str, int] = {"daily": 24, "weekly": 168, "monthly": 720}

YOUTUBE_TARGET_SOURCES: frozenset[str] = frozenset({"youtube", "youtube_latest", "youtube_popular"})
WEB_TARGET_SOURCES: frozenset[str] = frozenset({"duckduckgo", "web", "web_search"})

__all__ = [
    "FREQUENCY_HOURS",
    "SOURCE_KEYS",
    "WEB_TARGET_SOURCES",
    "YOUTUBE_TARGET_SOURCES",
]
