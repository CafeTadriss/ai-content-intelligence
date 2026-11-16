"""Discovery orchestration: search, normalization, persistence and scoring."""

from __future__ import annotations

import logging
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.catalog import Category, Course, Keyword
from app.models.discovery import DiscoveryCycle, Topic, TopicSource
from app.models.enums import (
    DiscoveryCycleStatus,
    InputMethod,
    SourceProcessingStatus,
    TopicStatus,
    WorkflowStatus,
    WorkflowType,
)
from app.models.sources import InputSource
from app.models.workflow import WorkflowRun
from app.providers.search.base import SearchProvider, SearchResult
from app.repositories.catalog import CategoryRepository, CourseRepository, KeywordRepository
from app.repositories.discovery import (
    DiscoveryCycleRepository,
    TopicRepository,
    TopicSourceRepository,
    WorkflowRunRepository,
)
from app.repositories.sources import InputSourceRepository
from app.services.runtime_settings import RuntimeSettingsService
from app.services.topic_processing import (
    ScoringInput,
    ScoringWeights,
    TopicScoringService,
    clean_title,
    normalize_title,
)

logger = logging.getLogger(__name__)

CATEGORY_ORDER = ("ai", "academic")


@dataclass
class CategoryDiscoveryStats:
    slug: str
    name: str
    category_id: uuid.UUID | None
    target: int = 0
    discovered: int = 0
    queries: int = 0
    failed_queries: int = 0

    @property
    def shortage(self) -> int:
        return max(0, self.target - self.discovered)

    def as_dict(self) -> dict[str, Any]:
        return {
            "slug": self.slug,
            "name": self.name,
            "category_id": str(self.category_id) if self.category_id else None,
            "target": self.target,
            "discovered": self.discovered,
            "shortage": self.shortage,
            "queries": self.queries,
            "failed_queries": self.failed_queries,
        }


@dataclass
class DiscoveryResult:
    cycle_id: uuid.UUID
    status: str
    categories: list[CategoryDiscoveryStats] = field(default_factory=list)
    topics_scored: int = 0
    error: str | None = None

    @property
    def total_discovered(self) -> int:
        return sum(category.discovered for category in self.categories)

    @property
    def total_target(self) -> int:
        return sum(category.target for category in self.categories)

    @property
    def has_shortage(self) -> bool:
        return any(category.shortage > 0 for category in self.categories)

    def as_metadata(self) -> dict[str, Any]:
        return {
            "categories": [category.as_dict() for category in self.categories],
            "total_discovered": self.total_discovered,
            "total_target": self.total_target,
            "topics_scored": self.topics_scored,
        }


class DiscoveryService:
    def __init__(
        self,
        db: Session,
        search_provider: SearchProvider,
        *,
        settings: Settings | None = None,
        scoring_service: TopicScoringService | None = None,
        sleep_between_queries: bool = True,
    ) -> None:
        self.db = db
        self.search_provider = search_provider
        self.settings = settings or get_settings()
        self.scoring_service = scoring_service or self._build_scoring_service()
        self.sleep_between_queries = sleep_between_queries

        self.cycles = DiscoveryCycleRepository(db)
        self.topics = TopicRepository(db)
        self.sources = TopicSourceRepository(db)
        self.keywords = KeywordRepository(db)
        self.categories = CategoryRepository(db)
        self.courses = CourseRepository(db)
        self.workflows = WorkflowRunRepository(db)
        self.input_sources = InputSourceRepository(db)
        self.runtime = RuntimeSettingsService(db)

    def _build_scoring_service(self) -> TopicScoringService:
        weights = ScoringWeights(**self.settings.scoring_weights)
        return TopicScoringService(weights)

    def execute(self, workflow: WorkflowRun) -> DiscoveryResult:
        assert workflow.discovery_cycle_id is not None
        cycle = self.cycles.get(workflow.discovery_cycle_id)
        if cycle is None:
            raise ValueError("Discovery cycle not found")

        cycle.status = DiscoveryCycleStatus.RUNNING.value
        cycle.started_at = cycle.started_at or datetime.now(UTC)
        cycle.completed_at = None
        cycle.error_message = None
        self.db.commit()

        result = DiscoveryResult(cycle_id=cycle.id, status=DiscoveryCycleStatus.RUNNING.value)
        category_by_slug = {category.slug: category for category in self.categories.list(active_only=True)}
        target_by_slug = {
            "ai": cycle.target_ai_count,
            "academic": cycle.target_academic_count,
        }
        active_keywords = self.keywords.list_active(target_source="duckduckgo")
        keywords_by_category: dict[uuid.UUID, list[Keyword]] = defaultdict(list)
        for keyword in active_keywords:
            keywords_by_category[keyword.category_id].append(keyword)

        try:
            for category_slug in CATEGORY_ORDER:
                stats = self._discover_category(
                    cycle=cycle,
                    category=category_by_slug.get(category_slug),
                    target=target_by_slug[category_slug],
                    keywords=keywords_by_category,
                    result=result,
                    workflow=workflow,
                )
                result.categories.append(stats)

            # Score all newly discovered topics, including any left from a previous
            # partial run. Scoring never overwrites human approval decisions.
            result.topics_scored = self.score_cycle(cycle.id)

            if result.total_discovered == 0 and any(category.failed_queries for category in result.categories):
                result.status = DiscoveryCycleStatus.FAILED.value
                result.error = "No candidates were discovered; all provider queries failed."
            elif result.has_shortage:
                result.status = DiscoveryCycleStatus.PARTIAL.value
            else:
                result.status = DiscoveryCycleStatus.COMPLETED.value

            cycle.status = result.status
            cycle.completed_at = datetime.now(UTC)
            cycle.error_message = result.error
            cycle.extra_metadata = result.as_metadata()

            workflow.status = (
                WorkflowStatus.FAILED.value
                if result.status == DiscoveryCycleStatus.FAILED.value
                else WorkflowStatus.COMPLETED.value
            )
            workflow.progress = 100
            workflow.completed_at = datetime.now(UTC)
            workflow.error_message = result.error
            workflow.extra_metadata = result.as_metadata()
            self.db.commit()

            logger.info(
                "discovery_completed",
                extra={
                    "workflow_id": str(workflow.id),
                    "cycle_id": str(cycle.id),
                    "extra_fields": result.as_metadata(),
                },
            )
            return result
        except Exception as exc:
            self.db.rollback()
            cycle = self.cycles.get(workflow.discovery_cycle_id)
            if cycle is not None:
                cycle.status = DiscoveryCycleStatus.FAILED.value
                cycle.completed_at = datetime.now(UTC)
                cycle.error_message = str(exc)[:2000]
            workflow = self.workflows.get(workflow.id)
            if workflow is not None:
                workflow.status = WorkflowStatus.FAILED.value
                workflow.completed_at = datetime.now(UTC)
                workflow.error_message = str(exc)[:2000]
            self.db.commit()
            logger.exception("discovery_failed")
            raise

    def _discover_category(
        self,
        *,
        cycle: DiscoveryCycle,
        category: Category | None,
        target: int,
        keywords: dict[uuid.UUID, list[Keyword]],
        result: DiscoveryResult,
        workflow: WorkflowRun,
    ) -> CategoryDiscoveryStats:
        slug = category.slug if category else "unknown"
        stats = CategoryDiscoveryStats(
            slug=slug,
            name=category.name if category else slug,
            category_id=category.id if category else None,
            target=target,
        )
        if category is None:
            logger.warning("discovery_category_missing", extra={"extra_fields": {"slug": slug}})
            return stats

        existing_topics = self.topics.list_for_cycle(cycle.id, with_sources=True)
        existing_by_normalized = {
            topic.normalized_title: topic for topic in existing_topics if topic.category_id == category.id
        }
        stats.discovered = len(existing_by_normalized)
        category_courses = [course for course in self.courses.list(category_id=category.id, is_active=True)[0]]

        # Manual sources are priority 1 and are attached to the cycle before any
        # automated search runs, so they always get the first available slots.
        linked_sources = self._discover_input_sources(
            cycle=cycle,
            category=category,
            existing_by_normalized=existing_by_normalized,
            stats=stats,
            target=target,
        )
        if linked_sources:
            logger.info(
                "discovery_manual_sources_linked",
                extra={"cycle_id": str(cycle.id), "extra_fields": {"category": slug, "linked": linked_sources}},
            )

        category_keywords = keywords.get(category.id, [])
        limits = self.runtime.get_limits()
        category_keywords = category_keywords[: limits["discovery_max_queries_per_category"]]

        for index, keyword in enumerate(category_keywords):
            if stats.discovered >= target:
                break

            try:
                search_results = self.search_provider.search(
                    keyword.keyword,
                    max_results=limits["discovery_results_per_keyword"],
                    language=keyword.language,
                )
                stats.queries += 1
            except Exception as exc:
                stats.failed_queries += 1
                logger.warning(
                    "discovery_query_failed",
                    extra={
                        "cycle_id": str(cycle.id),
                        "extra_fields": {"keyword": keyword.keyword, "error": str(exc)},
                    },
                )
                continue

            for search_result in search_results:
                if stats.discovered >= target:
                    break
                created = self._ingest_result(
                    cycle=cycle,
                    category=category,
                    keyword=keyword,
                    search_result=search_result,
                    existing_by_normalized=existing_by_normalized,
                )
                if created:
                    stats.discovered += 1

            stats.discovered = sum(
                1
                for topic in existing_by_normalized.values()
                if topic.category_id == category.id and topic.discovery_cycle_id == cycle.id
            )
            total_discovered = sum(c.discovered for c in result.categories) + stats.discovered
            total_target = sum(c.target for c in result.categories) + target
            workflow.progress = min(80, int(80 * total_discovered / max(1, total_target)))
            workflow.extra_metadata = {
                "current_category": slug,
                "current_keyword": keyword.keyword,
                "query_index": index + 1,
                "query_total": len(category_keywords),
                "categories": [c.as_dict() for c in result.categories] + [stats.as_dict()],
            }
            self.db.commit()

            if (
                self.sleep_between_queries
                and index < len(category_keywords) - 1
                and self.settings.discovery_request_delay_seconds > 0
                and stats.discovered < target
            ):
                time.sleep(self.settings.discovery_request_delay_seconds)

        logger.info(
            "discovery_category_finished",
            extra={
                "cycle_id": str(cycle.id),
                "extra_fields": {
                    **stats.as_dict(),
                    "courses_considered": len(category_courses),
                },
            },
        )
        return stats

    def _discover_input_sources(
        self,
        *,
        cycle: DiscoveryCycle,
        category: Category,
        existing_by_normalized: dict[str, Topic],
        stats: CategoryDiscoveryStats,
        target: int,
    ) -> int:
        """Promote pending manual/auto input sources into cycle topics.

        Sources are ordered by ``priority`` (manual=1, automated=2) so manual
        submissions occupy the cycle before any provider result is considered.
        """
        pending: list[InputSource] = self.input_sources.list_pending_for_category(category.id, limit=target)
        linked = 0
        for source in pending:
            if stats.discovered >= target:
                break
            title = clean_title(
                source.title
                or next((line.strip() for line in (source.description or "").splitlines() if line.strip()), "")
            )
            if len(title) < 8:
                continue
            normalized = normalize_title(title)
            if len(normalized) < 8:
                continue

            topic = existing_by_normalized.get(normalized)
            if topic is None:
                topic = self.topics.add(
                    Topic(
                        discovery_cycle_id=cycle.id,
                        category_id=category.id,
                        title=title[:500],
                        normalized_title=normalized[:512],
                        original_keyword_id=None,
                        description=(source.description or "")[:4000] or None,
                        source_metadata={
                            "provider": source.source_type,
                            "input_method": source.input_method,
                            "input_priority": source.priority,
                            "input_source_id": str(source.id),
                        },
                        scores={},
                        overall_score=0.0,
                        long_form_suitability="medium",
                        status=TopicStatus.DISCOVERED.value,
                    )
                )
                existing_by_normalized[normalized] = topic
                stats.discovered += 1
                linked += 1

            url = source.canonical_url or source.original_url or f"manual://input/{source.id}"
            if self.sources.get_by_url(topic.id, url) is None:
                self.sources.add(
                    TopicSource(
                        topic_id=topic.id,
                        url=url[:2048],
                        title=(source.title or title)[:500],
                        snippet=(source.description or "")[:4000] or None,
                        provider=source.source_type,
                        source_metadata={
                            "input_source_id": str(source.id),
                            "input_method": source.input_method,
                            "input_priority": source.priority,
                        },
                    )
                )

            source.processing_status = SourceProcessingStatus.PROCESSING.value
            source.discovery = {
                **dict(source.discovery or {}),
                "cycle_id": str(cycle.id),
                "linked_at": datetime.now(UTC).isoformat(),
            }
            source.raw_metadata = {**dict(source.raw_metadata or {}), "cycle_id": str(cycle.id)}

        self.db.commit()
        return linked

    def _ingest_result(
        self,
        *,
        cycle: DiscoveryCycle,
        category: Category,
        keyword: Keyword,
        search_result: SearchResult,
        existing_by_normalized: dict[str, Topic],
    ) -> bool:
        title = clean_title(search_result.title)
        normalized = normalize_title(title)
        if len(normalized) < 8 or len(title) < 8:
            return False
        if not search_result.url.startswith(("http://", "https://")):
            return False

        topic = existing_by_normalized.get(normalized)
        created = False
        if topic is None:
            topic = self.topics.add(
                Topic(
                    discovery_cycle_id=cycle.id,
                    category_id=category.id,
                    title=title,
                    normalized_title=normalized[:512],
                    original_keyword_id=keyword.id,
                    description=(search_result.snippet or "")[:4000] or None,
                    source_metadata={
                        "provider": search_result.provider,
                        "keyword": keyword.keyword,
                        "keyword_language": keyword.language,
                        "input_method": InputMethod.AUTOMATED.value,
                        "input_priority": 2,
                    },
                    scores={},
                    overall_score=0.0,
                    long_form_suitability="medium",
                    status=TopicStatus.DISCOVERED.value,
                )
            )
            existing_by_normalized[normalized] = topic
            created = True

        if self.sources.get_by_url(topic.id, search_result.url) is None:
            self.sources.add(
                TopicSource(
                    topic_id=topic.id,
                    url=search_result.url[:2048],
                    title=title,
                    snippet=(search_result.snippet or "")[:4000] or None,
                    provider=search_result.provider,
                    source_metadata=search_result.metadata or {},
                )
            )
        return created

    def score_cycle(self, cycle_id: uuid.UUID) -> int:
        topics = self.topics.list_scorable(cycle_id)
        if not topics:
            return 0

        courses_by_category: dict[uuid.UUID, list[Course]] = defaultdict(list)
        for course in self.courses.list(is_active=True, limit=500)[0]:
            if course.category_id:
                courses_by_category[course.category_id].append(course)

        scored = 0
        for topic in topics:
            keyword = topic.original_keyword.keyword if topic.original_keyword else topic.title
            data = ScoringInput(
                title=topic.title,
                description=topic.description or "",
                keyword=keyword,
                category_slug=topic.category.slug if topic.category else "",
                sources=list(topic.sources),
                courses=courses_by_category.get(topic.category_id, []),
                reference_date=datetime.now(UTC),
            )
            score = self.scoring_service.score(data)
            topic.scores = score.as_scores()
            topic.overall_score = score.overall
            topic.long_form_score = score.long_form_score
            topic.long_form_suitability = score.long_form_suitability
            topic.recommendation_reason = score.recommendation_reason
            topic.content_angle = score.content_angle
            topic.status = TopicStatus.PENDING_APPROVAL.value
            scored += 1
        self.db.commit()
        return scored

    def progress(self, cycle_id: uuid.UUID) -> dict[str, Any]:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise ValueError("Discovery cycle not found")
        counts = self.cycles.count_topics_by_category(cycle_id)
        categories = []
        for slug, target in (
            ("ai", cycle.target_ai_count),
            ("academic", cycle.target_academic_count),
        ):
            category = self.categories.get_by_slug(slug)
            discovered = counts.get(category.id, 0) if category else 0
            categories.append(
                {
                    "slug": slug,
                    "name": category.name if category else slug,
                    "category_id": category.id if category else None,
                    "target": target,
                    "discovered": discovered,
                    "shortage": max(0, target - discovered),
                }
            )
        return {
            "cycle_id": cycle.id,
            "status": cycle.status,
            "started_at": cycle.started_at,
            "completed_at": cycle.completed_at,
            "error_message": cycle.error_message,
            "categories": categories,
            "total_discovered": sum(item["discovered"] for item in categories),
            "total_target": sum(item["target"] for item in categories),
            "workflow": self.workflows.active_for(workflow_type=WorkflowType.DISCOVERY.value, cycle_id=cycle_id),
        }


__all__ = [
    "Category",
    "CategoryDiscoveryStats",
    "DiscoveryResult",
    "DiscoveryService",
    "select",
]
