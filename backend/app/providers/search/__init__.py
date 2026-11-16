"""Search provider factory."""

from __future__ import annotations

from app.core.config import Settings
from app.providers.search.base import SearchProvider, SearchResult
from app.providers.search.duckduckgo import DuckDuckGoSearchProvider


def build_search_provider(settings: Settings) -> SearchProvider:
    if settings.discovery_provider == "duckduckgo":
        return DuckDuckGoSearchProvider(
            timeout_seconds=settings.search_timeout_seconds,
            region=settings.search_region,
            safesearch=settings.search_safesearch,
            user_agent=settings.fetch_user_agent,
            proxy_url=settings.search_proxy_url,
        )
    raise ValueError(f"Unsupported discovery provider: {settings.discovery_provider}")


__all__ = ["DuckDuckGoSearchProvider", "SearchProvider", "SearchResult", "build_search_provider"]
