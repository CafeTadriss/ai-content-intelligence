"""Phase 5: read-only research plans and gap analysis.

The planner turns a topic's existing data (discovery sources, category feeds,
registry cache, configured tools and runtime caps) into a deterministic plan
*before* any network call happens. It never performs side effects: the same
class also evaluates evidence after a run so the UI can show what is missing
and what a supplementary round would target.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.discovery import Topic
from app.models.enums import TopicStatus
from app.models.research import ResearchRun, ResearchSource
from app.repositories.research import ResearchRepository
from app.repositories.source_cache import SourceCacheRepository
from app.repositories.sources import RssFeedRepository
from app.services.runtime_settings import RuntimeSettingsService
from app.shared.urls import normalize_url

logger = logging.getLogger(__name__)

# Ordered pipeline stages. ``conditional`` stages are skipped at runtime when
# their trigger does not fire (documented in the ``detail``).
RESEARCH_STAGES: list[dict[str, str]] = [
    {
        "key": "gather",
        "label": "Gather candidates",
        "detail": "Topic discovery sources, then category RSS feeds, then YouTube (if configured), then web search.",
    },
    {
        "key": "cache_first",
        "label": "Cache-first extraction",
        "detail": "URLs present in the shared extraction cache are reused without fetching.",
    },
    {
        "key": "select",
        "label": "Select evidence",
        "detail": "Score and trim evidence to the prompt budget.",
    },
    {
        "key": "gap_analysis",
        "label": "Gap analysis",
        "detail": "Compare evidence against the minimum extracted sources, independent domains and evidence count.",
    },
    {
        "key": "supplementary",
        "label": "Supplementary search (conditional)",
        "detail": "Only when gaps remain and the supplementary-query cap is above zero.",
    },
    {
        "key": "brief",
        "label": "Generate brief",
        "detail": "Structured brief from selected evidence via the LLM.",
    },
    {
        "key": "validate",
        "label": "Validate citations",
        "detail": "Citation checks and limitations; the brief is never auto-approved.",
    },
]


class ResearchPlanner:
    def __init__(self, db: Session, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.research = ResearchRepository(db)

    # ------------------------------------------------------------------ plan

    def build_cycle_plan(self, cycle_id: uuid.UUID) -> dict[str, Any]:
        topics = [t for t in self.db.query(Topic).filter(Topic.discovery_cycle_id == cycle_id).all()]
        approved = [t for t in topics if t.status == TopicStatus.APPROVED.value]
        return {
            "cycle_id": str(cycle_id),
            "approved_topics": len(approved),
            "total_topics": len(topics),
            "caps": self._caps(),
            "stages": [dict(stage) for stage in RESEARCH_STAGES],
            "topics": [self.build_topic_plan(topic) for topic in approved],
        }

    def build_topic_plan(self, topic: Topic) -> dict[str, Any]:
        feeds, _total = RssFeedRepository(self.db).list(
            category_id=topic.category_id, limit=50
        )
        enabled_feeds = [feed for feed in feeds if feed.enabled]
        primary = list(topic.sources or [])
        cache_enabled = self.settings.source_cache_enabled
        cache_available = 0
        if cache_enabled:
            cache = SourceCacheRepository(self.db)
            for source in primary:
                canonical = normalize_url(source.url) or source.url
                try:
                    if cache.find_valid(canonical[:2048]) is not None:
                        cache_available += 1
                except Exception:  # planner is read-only and never blocks research
                    logger.debug("planner_cache_probe_failed", extra={"extra_fields": {"url": source.url}})
        queries = self._planned_queries(topic)
        return {
            "topic_id": str(topic.id),
            "title": topic.title,
            "category_slug": topic.category.slug if topic.category else "",
            "brief_version": self.research.max_brief_version(topic.id),
            "primary_sources": len(primary),
            "rss_feeds_enabled": len(enabled_feeds),
            "youtube_enabled": bool(self.settings.youtube_api_key),
            "web_search_queries": queries,
            "cache": {
                "enabled": cache_enabled,
                "available_hits": cache_available,
                "ttl_days": self._runtime.get("source_cache_ttl_days"),
            },
            "caps": self._caps(),
        }

    def _caps(self) -> dict[str, Any]:
        runtime = self._runtime
        return {
            "sources_per_topic": self.settings.research_sources_per_topic,
            "rss_sources_per_topic": self.settings.research_rss_sources_per_topic,
            "youtube_sources_per_topic": self.settings.research_youtube_sources_per_topic,
            "search_max_credits_per_run": runtime.get("search_max_credits_per_run"),
            "max_supplementary_queries": runtime.get("research_max_supplementary_queries"),
            "min_extracted_sources": self.settings.research_min_extracted_sources,
            "min_independent_sources": self.settings.research_min_independent_sources,
        }

    @property
    def _runtime(self) -> RuntimeSettingsService:
        return RuntimeSettingsService(self.db)

    def _planned_queries(self, topic: Topic) -> list[str]:
        keyword = topic.original_keyword.keyword if topic.original_keyword else None
        queries = [topic.title]
        if keyword and keyword.casefold() != topic.title.casefold():
            queries.append(keyword)
        return queries

    # ------------------------------------------------------------------ gaps

    def analyze_run_gaps(
        self,
        run: ResearchRun,
        *,
        sources: list[ResearchSource] | None = None,
    ) -> dict[str, Any]:
        """Evaluate a run's stored sources against the brief requirements.

        No network calls: the analysis reads the persisted source rows so the
        UI can show gaps after (or without) a supplementary round.
        """
        rows = sources if sources is not None else list(run.sources or [])
        extracted = [row for row in rows if row.extraction_status == "extracted" and (row.extracted_text or "").strip()]
        domains = {(urlsplit_hostname(row.url) or "").lower() for row in extracted}
        snippet_only = [row for row in rows if row.extraction_status != "extracted"]
        usable = len(extracted) + (len(snippet_only) if not self.settings.research_require_extracted_source else 0)
        gaps = self._gap_dicts(
            extracted_count=len(extracted),
            distinct_domains=len(domains),
            evidence_count=usable,
        )
        return {
            "research_run_id": str(run.id),
            "status": run.status,
            "evidence": {
                "total_sources": len(rows),
                "extracted": len(extracted),
                "snippet_only": len(snippet_only),
                "distinct_domains": len(domains),
            },
            "gaps": gaps,
            "supplementary_cap": self._caps()["max_supplementary_queries"],
        }

    def _gap_dicts(self, *, extracted_count: int, distinct_domains: int, evidence_count: int) -> list[dict[str, str]]:
        gaps: list[dict[str, str]] = []
        if extracted_count < self.settings.research_min_extracted_sources:
            gaps.append(
                {
                    "kind": "insufficient_extracted",
                    "reason": "Fewer fully extracted pages than the configured minimum.",
                    "detail": f"extracted={extracted_count} < min={self.settings.research_min_extracted_sources}",
                }
            )
        if distinct_domains < self.settings.research_min_independent_sources:
            gaps.append(
                {
                    "kind": "insufficient_domains",
                    "reason": "Fewer independent source domains than the configured minimum.",
                    "detail": f"domains={distinct_domains} < min={self.settings.research_min_independent_sources}",
                }
            )
        if evidence_count < self.settings.research_sources_per_topic:
            gaps.append(
                {
                    "kind": "insufficient_evidence",
                    "reason": "Not enough usable evidence items for a well-grounded brief.",
                    "detail": f"evidence={evidence_count} < target={self.settings.research_sources_per_topic}",
                }
            )
        return gaps


def urlsplit_hostname(url: str) -> str | None:
    from urllib.parse import urlsplit

    try:
        return urlsplit(url).hostname
    except ValueError:
        return None
