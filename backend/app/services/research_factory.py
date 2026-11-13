"""Factories for read-only and execution research services."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.providers.extraction.trafilatura import TrafilaturaExtractor
from app.providers.fetch.safe_http import SafeWebFetcher
from app.providers.llm.mock import MockLLMProvider
from app.providers.search.base import SearchProvider, SearchResult
from app.services.research import ResearchService


class _UnavailableSearchProvider:
    name = "unavailable"

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list[SearchResult]:
        return []


def build_progress_research_service(db: Session) -> ResearchService:
    """Read-only progress queries never call providers until a workflow runs."""

    return ResearchService(
        db,
        search_provider=_UnavailableSearchProvider(),
        fetcher=SafeWebFetcher(),
        extractor=TrafilaturaExtractor(),
        llm_provider=MockLLMProvider(),
        sleep_between_queries=False,
    )


__all__ = ["SearchProvider", "build_progress_research_service"]
