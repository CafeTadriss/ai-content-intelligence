"""OpenGraph/meta/JSON-LD metadata extraction for web pages.

Extraction is pure data processing: markup is never executed and any
instructions embedded in the page are ignored. Missing or ambiguous values stay
``None``; publication dates are never guessed.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

_TITLE_LIMIT = 500
_NAME_LIMIT = 255
_DESCRIPTION_LIMIT = 2000
_URL_LIMIT = 2048
_ARTICLE_TYPES = {"Article", "NewsArticle", "BlogPosting"}

_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class WebMetadata:
    title: str | None = None
    description: str | None = None
    author: str | None = None
    publisher: str | None = None
    published_at: datetime | None = None
    updated_at: datetime | None = None
    thumbnail_url: str | None = None
    canonical_url: str | None = None


def _clean(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text[:limit] if text else None


def parse_safe_datetime(value: Any) -> datetime | None:
    """Parse an ISO-8601 value, returning ``None`` when the result is ambiguous.

    A date-only value is treated as UTC midnight. A datetime without an explicit
    offset is ambiguous (the local timezone is unknown), so it is rejected
    instead of guessed.
    """
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if _DATE_ONLY.fullmatch(text):
        try:
            return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=UTC)
        except ValueError:
            return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


class WebMetadataExtractor:
    """Extract normalized page metadata without following or executing content."""

    def extract(self, html: str, *, url: str) -> WebMetadata:
        soup = BeautifulSoup(html or "", "html.parser")
        json_ld = self._json_ld_article(soup)

        title = (
            self._meta(soup, "og:title")
            or self._meta(soup, "twitter:title")
            or _clean(soup.title.string if soup.title and soup.title.string else None, _TITLE_LIMIT)
        )

        description = (
            self._meta(soup, "description")
            or self._meta(soup, "og:description")
            or self._meta(soup, "twitter:description")
        )

        author = self._meta(soup, "author") or self._meta(soup, "article:author") or self._json_ld_author(json_ld)

        publisher = self._meta(soup, "og:site_name") or self._json_ld_publisher(json_ld)

        published_at = (
            parse_safe_datetime(self._meta(soup, "article:published_time"))
            or parse_safe_datetime(self._json_ld_value(json_ld, "datePublished"))
            or parse_safe_datetime(self._meta(soup, "date"))
        )
        updated_at = parse_safe_datetime(self._meta(soup, "article:modified_time")) or parse_safe_datetime(
            self._json_ld_value(json_ld, "dateModified")
        )

        thumbnail_url = (
            self._meta(soup, "og:image") or self._meta(soup, "twitter:image") or self._meta(soup, "twitter:image:src")
        )
        if thumbnail_url:
            thumbnail_url = _clean(urljoin(url, thumbnail_url), _URL_LIMIT)

        canonical_url = None
        for link in soup.find_all("link"):
            rel = link.get("rel") or []
            rel_values = [str(value).lower() for value in rel] if isinstance(rel, list) else [str(rel).lower()]
            if "canonical" in rel_values and link.get("href"):
                canonical_url = _clean(urljoin(url, str(link["href"])), _URL_LIMIT)
                break

        return WebMetadata(
            title=_clean(title, _TITLE_LIMIT),
            description=_clean(description, _DESCRIPTION_LIMIT),
            author=_clean(author, _NAME_LIMIT),
            publisher=_clean(publisher, _NAME_LIMIT),
            published_at=published_at,
            updated_at=updated_at,
            thumbnail_url=thumbnail_url,
            canonical_url=canonical_url,
        )

    @staticmethod
    def _meta(soup: BeautifulSoup, key: str) -> str | None:
        target = key.lower()
        for meta in soup.find_all("meta"):
            name = meta.get("property") or meta.get("name") or ""
            if str(name).strip().lower() != target:
                continue
            content = meta.get("content")
            if content and str(content).strip():
                return str(content).strip()
        return None

    @staticmethod
    def _json_ld_nodes(soup: BeautifulSoup) -> list[dict[str, Any]]:
        nodes: list[dict[str, Any]] = []
        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            raw = script.string or script.get_text()
            if not raw:
                continue
            try:
                payload = json.loads(raw)
            except (ValueError, TypeError):
                continue
            nodes.extend(WebMetadataExtractor._flatten_json_ld(payload))
        return nodes

    @staticmethod
    def _flatten_json_ld(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            flattened: list[dict[str, Any]] = []
            for item in payload:
                flattened.extend(WebMetadataExtractor._flatten_json_ld(item))
            return flattened
        if not isinstance(payload, dict):
            return []
        nodes = [payload]
        graph = payload.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                nodes.extend(WebMetadataExtractor._flatten_json_ld(item))
        return nodes

    @staticmethod
    def _node_types(node: dict[str, Any]) -> set[str]:
        raw_type = node.get("@type")
        if isinstance(raw_type, list):
            return {str(value) for value in raw_type}
        if raw_type:
            return {str(raw_type)}
        return set()

    @classmethod
    def _json_ld_article(cls, soup: BeautifulSoup) -> dict[str, Any] | None:
        for node in cls._json_ld_nodes(soup):
            if cls._node_types(node) & _ARTICLE_TYPES:
                return node
        return None

    @staticmethod
    def _json_ld_value(node: dict[str, Any] | None, key: str) -> Any:
        return node.get(key) if node else None

    @staticmethod
    def _json_ld_author(node: dict[str, Any] | None) -> str | None:
        if not node:
            return None
        author = node.get("author")
        if isinstance(author, list):
            names = [WebMetadataExtractor._name_from(author_item) for author_item in author]
            joined = ", ".join(name for name in names if name)
            return joined or None
        return WebMetadataExtractor._name_from(author)

    @staticmethod
    def _json_ld_publisher(node: dict[str, Any] | None) -> str | None:
        if not node:
            return None
        return WebMetadataExtractor._name_from(node.get("publisher"))

    @staticmethod
    def _name_from(value: Any) -> str | None:
        if isinstance(value, str):
            return value.strip() or None
        if isinstance(value, dict):
            name = value.get("name")
            return str(name).strip() if name else None
        return None


__all__ = ["WebMetadata", "WebMetadataExtractor", "parse_safe_datetime"]
