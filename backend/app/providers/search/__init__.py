"""Search provider factory.

Tavily is the primary provider when configured; DuckDuckGo remains the
fallback and the only option when no Tavily key exists. The factory returns a
:class:`SearchService`, so callers keep using the ``SearchProvider`` contract
while provider selection, fallback reasons and the per-run credit budget stay
in one place.
"""

from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.providers.search.base import SearchProvider, SearchResult
from app.providers.search.duckduckgo import DuckDuckGoSearchProvider
from app.providers.search.service import SearchService, provider_stats
from app.providers.search.tavily import TavilySearchProvider


def _secret_value(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "get_secret_value"):
        return str(value.get_secret_value())
    return str(value)


def tavily_configured(settings: Settings) -> bool:
    return bool(_secret_value(getattr(settings, "tavily_api_key", None)).strip())


def _build_duckduckgo(settings: Settings) -> DuckDuckGoSearchProvider:
    return DuckDuckGoSearchProvider(
        timeout_seconds=settings.search_timeout_seconds,
        region=settings.search_region,
        safesearch=settings.search_safesearch,
        user_agent=settings.fetch_user_agent,
        proxy_url=settings.search_proxy_url,
    )


def _build_tavily(settings: Settings) -> TavilySearchProvider:
    return TavilySearchProvider(
        api_key=_secret_value(settings.tavily_api_key),
        base_url=settings.tavily_base_url,
        timeout_seconds=settings.tavily_timeout_seconds,
        search_depth=settings.tavily_search_depth,
    )


def build_search_provider(settings: Settings, *, max_credits: int | None = None) -> SearchProvider:
    """Build the composite search service.

    ``max_credits`` overrides the per-run budget when given (Phase 9: the
    runtime ``search_max_credits_per_run`` setting); otherwise the
    deployment's configured default applies. ``0`` disables search spending.
    """
    primary_name = settings.search_primary_provider
    fallback_name = settings.search_fallback_provider
    strategy = settings.search_provider_strategy

    has_tavily = tavily_configured(settings)

    # A missing key must never break discovery: the chain degrades to the
    # free provider instead of raising or making a doomed paid request.
    if primary_name == "tavily" and not has_tavily:
        primary_name = "duckduckgo"
        if fallback_name == "tavily":
            fallback_name = "none"

    primary: SearchProvider = _build_tavily(settings) if primary_name == "tavily" else _build_duckduckgo(settings)

    fallback: SearchProvider | None = None
    if strategy == "primary_then_fallback" and fallback_name not in {"none", primary_name}:
        if fallback_name == "tavily":
            if has_tavily:
                fallback = _build_tavily(settings)
        elif fallback_name == "duckduckgo":
            fallback = _build_duckduckgo(settings)

    return SearchService(
        primary,
        fallback,
        strategy=strategy,
        max_credits=settings.search_max_credits_per_run if max_credits is None else max_credits,
    )


__all__ = [
    "DuckDuckGoSearchProvider",
    "SearchProvider",
    "SearchResult",
    "SearchService",
    "TavilySearchProvider",
    "build_search_provider",
    "provider_stats",
    "tavily_configured",
]
