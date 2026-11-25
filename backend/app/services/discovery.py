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
from app.domain.search_variants import PERSIAN_QUERY_VARIANTS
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
from app.providers.search.service import provider_stats
from app.repositories.catalog import CategoryRepository, CourseRepository, KeywordRepository
from app.repositories.discovery import (
    DiscoveryCycleRepository,
    TopicRepository,
    TopicSourceRepository,
    WorkflowRunRepository,
)
from app.repositories.sources import InputSourceRepository
from app.services.cancellation import CANCEL_MESSAGE, WorkflowCancelled, ensure_not_cancelled
from app.services.runtime_settings import RuntimeSettingsService
from app.services.source_registry import SourceRegistryService
from app.services.topic_processing import (
    ScoringInput,
    ScoringWeights,
    TopicScoringService,
    clean_title,
    normalize_title,
)
from app.tools.executions import ToolContext, ToolExecutionLogger

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class QueryTerm:
    """A keyword ready to be sent to the search provider.

    Persian variants are generated at runtime and therefore have no persisted
    keyword id; ``original_keyword_id`` is simply left empty for those topics.
    """

    keyword: str
    language: str
    id: uuid.UUID | None = None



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
    search: dict[str, Any] = field(default_factory=dict)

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
        payload: dict[str, Any] = {
            "categories": [category.as_dict() for category in self.categories],
            "total_discovered": self.total_discovered,
            "total_target": self.total_target,
            "topics_scored": self.topics_scored,
        }
        if self.search:
            payload["search"] = self.search
        return payload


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
        self.registry = SourceRegistryService(db)
        self.runtime = RuntimeSettingsService(db)
        self.tool_logger = ToolExecutionLogger()

    def _result_provider(self, results: list[SearchResult]) -> str | None:
        """Actual provider behind a search result (Tavily chain may fall back)."""
        if results:
            metadata = results[0].metadata or {}
            provider = metadata.get("search_provider")
            if isinstance(provider, str) and provider:
                return provider
        return getattr(self.search_provider, "name", None)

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
        active_categories = self.categories.list(active_only=True)
        category_by_slug = {category.slug: category for category in active_categories}
        target_by_slug = self._cycle_targets(cycle, active_categories)
        active_keywords = self.keywords.list_active(target_source="duckduckgo")
        keywords_by_category: dict[uuid.UUID, list[Keyword]] = defaultdict(list)
        for keyword in active_keywords:
            keywords_by_category[keyword.category_id].append(keyword)

        try:
            for category_slug, target in target_by_slug.items():
                ensure_not_cancelled(self.db, workflow.id)
                stats = self._discover_category(
                    cycle=cycle,
                    category=category_by_slug.get(category_slug),
                    target=target,
                    keywords=keywords_by_category,
                    result=result,
                    workflow=workflow,
                )
                result.categories.append(stats)

            # Score all newly discovered topics, including any left from a previous
            # partial run. Scoring never overwrites human approval decisions.
            result.topics_scored = self.score_cycle(cycle.id, workflow_id=workflow.id)

            # Topic Intelligence: group related topics into reviewable
            # opportunities. A clustering failure must not discard discovery,
            # so it is recorded without failing the whole run.
            try:
                from app.services.clustering import TopicClusteringService

                cluster_result = TopicClusteringService(self.db).rebuild(cycle.id, actor="discovery")
                logger.info(
                    "topic_clustering_completed",
                    extra={"cycle_id": str(cycle.id), "extra_fields": cluster_result.as_dict()},
                )
            except Exception:
                self.db.rollback()
                logger.exception("topic_clustering_failed", extra={"cycle_id": str(cycle.id)})

            if result.total_discovered == 0 and any(category.failed_queries for category in result.categories):
                result.status = DiscoveryCycleStatus.FAILED.value
                result.error = "No candidates were discovered; all provider queries failed."
            elif result.has_shortage:
                result.status = DiscoveryCycleStatus.PARTIAL.value
            else:
                result.status = DiscoveryCycleStatus.COMPLETED.value

            # Provider/fallback/credit summary for the run, visible in
            # monitoring. Plain providers (tests) simply produce no entry.
            result.search = provider_stats(self.search_provider)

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
        except WorkflowCancelled as exc:
            self.db.rollback()
            cycle = self.cycles.get(workflow.discovery_cycle_id)
            if cycle is not None:
                cycle.status = DiscoveryCycleStatus.CANCELLED.value
                cycle.completed_at = datetime.now(UTC)
                cycle.error_message = None
            workflow = self.workflows.get(workflow.id)
            if workflow is not None:
                workflow.status = WorkflowStatus.CANCELLED.value
                workflow.completed_at = datetime.now(UTC)
                workflow.error_message = None
                workflow.extra_metadata = {
                    **(workflow.extra_metadata or {}),
                    "cancelled": True,
                    "cancel_message": str(exc) or CANCEL_MESSAGE,
                    "categories": [category.as_dict() for category in result.categories],
                }
            self.db.commit()
            result.status = DiscoveryCycleStatus.CANCELLED.value
            logger.info(
                "discovery_cancelled",
                extra={
                    "workflow_id": str(workflow.id if workflow else None),
                    "cycle_id": str(cycle.id if cycle else None),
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

        ensure_not_cancelled(self.db, workflow.id)

        # Manual sources are priority 1 and are attached to the cycle before any
        # automated search runs, so they always get the first available slots.
        linked_sources = self._discover_input_sources(
            cycle=cycle,
            category=category,
            existing_by_normalized=existing_by_normalized,
            stats=stats,
            target=target,
            workflow=workflow,
        )
        if linked_sources:
            logger.info(
                "discovery_manual_sources_linked",
                extra={"cycle_id": str(cycle.id), "extra_fields": {"category": slug, "linked": linked_sources}},
            )

        category_keywords = keywords.get(category.id, [])
        limits = self.runtime.get_limits()
        # Persian variants are generated at runtime and interleaved with the
        # persisted keywords, so a tight per-category query budget still runs
        # Persian searches instead of dropping them behind English queries.
        query_terms = self._build_query_terms(slug, category_keywords)[
            : limits["discovery_max_queries_per_category"]
        ]

        for index, term in enumerate(query_terms):
            if stats.discovered >= target:
                break

            ensure_not_cancelled(self.db, workflow.id)

            try:
                # One structured log row per external search call (Phase 4).
                search_results = self.tool_logger.execute(
                    "web_search",
                    self.search_provider.search,
                    term.keyword,
                    max_results=limits["discovery_results_per_keyword"],
                    language=term.language,
                    context=ToolContext(
                        workflow_run_id=str(workflow.id),
                        discovery_cycle_id=str(cycle.id),
                        agent="discovery",
                    ),
                    provider=self._result_provider,
                    input_summary={
                        "query": term.keyword,
                        "max_results": limits["discovery_results_per_keyword"],
                        "language": term.language,
                    },
                    output_summary=lambda results: {"results": len(results)},
                )
                stats.queries += 1
            except Exception as exc:
                stats.failed_queries += 1
                logger.warning(
                    "discovery_query_failed",
                    extra={
                        "cycle_id": str(cycle.id),
                        "extra_fields": {"keyword": term.keyword, "error": str(exc)},
                    },
                )
                continue

            for search_result in search_results:
                if stats.discovered >= target:
                    break
                created = self._ingest_result(
                    cycle=cycle,
                    category=category,
                    term=term,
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
                "current_keyword": term.keyword,
                "current_language": term.language,
                "query_index": index + 1,
                "query_total": len(query_terms),
                "categories": [c.as_dict() for c in result.categories] + [stats.as_dict()],
            }
            self.db.commit()

            if (
                self.sleep_between_queries
                and index < len(query_terms) - 1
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

    def _cycle_targets(
        self, cycle: DiscoveryCycle, active_categories: list[Category] | None = None
    ) -> dict[str, int]:
        """Per-category targets for a cycle, falling back to current limits."""
        categories = active_categories or self.categories.list(active_only=True)
        configured = dict(cycle.category_targets or {})
        targets: dict[str, int] = {}
        if configured:
            # The cycle snapshot is authoritative: categories added later do
            # not silently expand a cycle that is already in progress.
            for category in categories:
                target = configured.get(category.slug)
                if target and target > 0:
                    targets[category.slug] = int(target)
        # Legacy cycles created before category_targets existed keep using the
        # two original target columns.
        if not targets:
            targets = {
                "ai": cycle.target_ai_count,
                "academic": cycle.target_academic_count,
            }
        return targets

    def _build_query_terms(self, category_slug: str, keywords: list[Keyword]) -> list[QueryTerm]:
        """Merge configured keywords with runtime Persian variants.

        Persian terms come first and alternate with the configured keywords so
        both languages stay inside a tight query cap. Exact duplicates are
        dropped to avoid paying for the same search twice.
        """

        persian = [
            QueryTerm(keyword=term, language="fa")
            for term in PERSIAN_QUERY_VARIANTS.get(category_slug, [])
        ]
        configured = [
            QueryTerm(keyword=keyword.keyword, language=keyword.language, id=keyword.id)
            for keyword in keywords
        ]
        terms: list[QueryTerm] = []
        seen: set[tuple[str, str]] = set()
        for index in range(max(len(persian), len(configured))):
            for candidate in (persian[index:index + 1], configured[index:index + 1]):
                for term in candidate:
                    key = (term.keyword.strip().lower(), term.language)
                    if not term.keyword.strip() or key in seen:
                        continue
                    seen.add(key)
                    terms.append(term)
        return terms

    def _discover_input_sources(
        self,
        *,
        cycle: DiscoveryCycle,
        category: Category,
        existing_by_normalized: dict[str, Topic],
        stats: CategoryDiscoveryStats,
        target: int,
        workflow: WorkflowRun,
    ) -> int:
        """Promote pending manual/auto input sources into cycle topics.

        Sources are ordered by ``priority`` (manual=1, automated=2) so manual
        submissions occupy the cycle before any provider result is considered.
        """
        pending: list[InputSource] = self.input_sources.list_pending_for_category(category.id, limit=target)
        linked = 0
        for source in pending:
            ensure_not_cancelled(self.db, workflow.id)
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
                        input_source_id=source.id,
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
        term: QueryTerm,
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
                    original_keyword_id=term.id,
                    description=(search_result.snippet or "")[:4000] or None,
                    source_metadata={
                        "provider": search_result.provider,
                        "keyword": term.keyword,
                        "keyword_language": term.language,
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
            # Every search result resolves to one registry row, so the same URL
            # found manually and automatically is the same source.
            registry_source, _ = self.registry.ensure_automated_result(
                category=category,
                url=search_result.url,
                title=title,
                snippet=(search_result.snippet or "")[:4000] or None,
                provider=search_result.provider,
                cycle_id=cycle.id,
                origin="cycle_search",
            )
            self.sources.add(
                TopicSource(
                    topic_id=topic.id,
                    input_source_id=registry_source.id,
                    url=search_result.url[:2048],
                    title=title,
                    snippet=(search_result.snippet or "")[:4000] or None,
                    provider=search_result.provider,
                    source_metadata={
                        **(search_result.metadata or {}),
                        "input_source_id": str(registry_source.id),
                    },
                )
            )
        return created

    def score_cycle(self, cycle_id: uuid.UUID, *, workflow_id: uuid.UUID | None = None) -> int:
        topics = self.topics.list_scorable(cycle_id)
        if not topics:
            return 0

        courses_by_category: dict[uuid.UUID, list[Course]] = defaultdict(list)
        for course in self.courses.list(is_active=True, limit=500)[0]:
            if course.category_id:
                courses_by_category[course.category_id].append(course)

        scored = 0
        for topic in topics:
            if workflow_id is not None:
                ensure_not_cancelled(self.db, workflow_id)
            keyword = topic.original_keyword.keyword if topic.original_keyword else topic.title
            data = ScoringInput(
                title=topic.title,
                description=topic.description or "",
                keyword=keyword,
                category_slug=topic.category.slug if topic.category else "",
                content_profile=topic.category.content_profile if topic.category else "",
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
        active_categories = self.categories.list(active_only=True)
        targets = self._cycle_targets(cycle, active_categories)
        categories = []
        for category in active_categories:
            target = targets.get(category.slug, 0)
            if target <= 0:
                continue
            discovered = counts.get(category.id, 0)
            categories.append(
                {
                    "slug": category.slug,
                    "name": category.name,
                    "category_id": category.id,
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
