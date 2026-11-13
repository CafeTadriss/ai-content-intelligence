"""Read-only helpers for discovery progress endpoints."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.providers.search.base import SearchProvider, SearchResult
from app.services.discovery import DiscoveryService


class _UnavailableSearchProvider:
    name = "unavailable"

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list[SearchResult]:
        return []


def build_progress_service(db: Session) -> DiscoveryService:
    return DiscoveryService(db, _UnavailableSearchProvider(), sleep_between_queries=False)


__all__ = ["SearchProvider", "build_progress_service"]
