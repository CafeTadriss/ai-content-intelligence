"""Ordered search-provider chain (primary, then optional fallback).

The system must never fan out to every provider for a single query: the
primary provider runs first, and the fallback runs only when the primary
fails, returns no results, or the per-run credit budget is exhausted. The
reason is recorded on the service and on every returned result so monitoring
can explain what happened without guessing.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any

from app.core.errors import ProviderError
from app.providers.search.base import SearchProvider, SearchResult

logger = logging.getLogger(__name__)

DEFAULT_FALLBACK_REASONS = {
    "timeout",
    "connection_error",
    "rate_limited",
    "plan_limit",
    "auth_failed",
    "invalid_request",
    "upstream_error",
    "http_error",
    "invalid_response",
    "empty_results",
    "credit_budget_exhausted",
    "provider_error",
}


def _reason_for(exc: Exception) -> str:
    reason = getattr(exc, "reason", None)
    if isinstance(reason, str) and reason in DEFAULT_FALLBACK_REASONS:
        return reason
    return "provider_error"


class SearchService:
    """A ``SearchProvider`` that runs an ordered chain of providers."""

    def __init__(
        self,
        primary: SearchProvider,
        fallback: SearchProvider | None = None,
        *,
        strategy: str = "primary_then_fallback",
        max_credits: int = 20,
    ) -> None:
        self.primary = primary
        self.fallback = fallback
        self.strategy = strategy
        self.max_credits = max(0, int(max_credits))

        self.credits_used = 0
        self.fallback_count = 0
        self.last_fallback_reason: str | None = None
        self.last_provider: str | None = None

    @property
    def name(self) -> str:
        return self.primary.name

    def _chain(self) -> list[SearchProvider]:
        chain = [self.primary]
        if (
            self.strategy == "primary_then_fallback"
            and self.fallback is not None
            and self.fallback.name != self.primary.name
        ):
            chain.append(self.fallback)
        return chain

    def _budget_exhausted(self) -> bool:
        return self.credits_used >= self.max_credits

    def _record_fallback(self, reason: str) -> None:
        self.fallback_count += 1
        self.last_fallback_reason = reason

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        language: str | None = None,
    ) -> list[SearchResult]:
        chain = self._chain()
        reason: str | None = None
        primary_name = self.primary.name

        for index, provider in enumerate(chain):
            if provider.name == "tavily" and self._budget_exhausted():
                reason = "credit_budget_exhausted"
                self._record_fallback(reason)
                logger.warning(
                    "search_credit_budget_exhausted",
                    extra={
                        "extra_fields": {
                            "provider": provider.name,
                            "credits_used": self.credits_used,
                            "max_credits": self.max_credits,
                            "query": query,
                        }
                    },
                )
                continue

            try:
                results = provider.search(query, max_results=max_results, language=language)
            except Exception as exc:
                reason = _reason_for(exc)
                self._record_fallback(reason)
                logger.warning(
                    "search_provider_failed",
                    extra={
                        "extra_fields": {
                            "provider": provider.name,
                            "reason": reason,
                            "query": query,
                            "error": str(exc)[:300],
                        }
                    },
                )
                continue

            if provider.name == "tavily":
                # A completed Tavily request consumes one credit, even when it
                # returns no rows.
                self.credits_used += 1

            if not results:
                reason = "empty_results"
                self._record_fallback(reason)
                continue

            self.last_provider = provider.name
            fallback_used = index > 0
            if fallback_used:
                logger.info(
                    "search_fallback_used",
                    extra={
                        "extra_fields": {
                            "provider": provider.name,
                            "primary": primary_name,
                            "reason": reason,
                            "query": query,
                        }
                    },
                )
            return [
                replace(
                    result,
                    metadata={
                        **dict(result.metadata or {}),
                        "search_provider": provider.name,
                        "search_primary_provider": primary_name,
                        "search_fallback": fallback_used,
                        "search_fallback_reason": reason if fallback_used else None,
                    },
                )
                for result in results
            ]

        raise ProviderError(
            "All configured search providers failed",
            details={
                "primary": primary_name,
                "strategy": self.strategy,
                "reason": reason,
                "credits_used": self.credits_used,
            },
        )

    def stats(self) -> dict[str, Any]:
        """Per-run summary for workflow metadata and monitoring."""
        return {
            "primary_provider": self.primary.name,
            "fallback_provider": self.fallback.name if self.fallback is not None else None,
            "strategy": self.strategy,
            "credits_used": self.credits_used,
            "max_credits": self.max_credits,
            "fallback_count": self.fallback_count,
            "last_fallback_reason": self.last_fallback_reason,
            "last_provider": self.last_provider,
        }


def provider_stats(provider: Any) -> dict[str, Any]:
    """Return ``SearchService`` stats when available, else an empty dict.

    Tests and custom callers inject plain providers, so this never assumes the
    richer service shape.
    """
    stats = getattr(provider, "stats", None)
    if callable(stats):
        try:
            value = stats()
        except Exception:  # pragma: no cover - defensive
            return {}
        return value if isinstance(value, dict) else {}
    return {}


__all__ = ["SearchService", "provider_stats"]
