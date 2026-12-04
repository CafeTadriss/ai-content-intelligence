"""Research orchestration and reusable Research Brief construction."""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError, NotFoundError, ProviderError
from app.models.catalog import Course
from app.models.discovery import Topic
from app.models.enums import (
    ExtractionStatus,
    ResearchRunStatus,
    TopicStatus,
    WorkflowStatus,
)
from app.models.research import ResearchBrief, ResearchRun, ResearchSource
from app.models.workflow import LLMUsage, WorkflowRun
from app.prompts import render_prompt_file
from app.providers.extraction.base import ContentExtractor
from app.providers.extraction.trafilatura import TrafilaturaExtractor
from app.providers.fetch.safe_http import FetchError, SafeWebFetcher
from app.providers.llm.base import LLMProvider
from app.providers.llm.client import StructuredLLMClient
from app.providers.rss.reader import HttpFeedReader
from app.providers.search.service import provider_stats
from app.providers.youtube.data_api import YouTubeDataApiProvider
from app.repositories.catalog import CourseRepository
from app.repositories.discovery import (
    DiscoveryCycleRepository,
    TopicRepository,
    WorkflowRunRepository,
)
from app.repositories.research import ResearchRepository
from app.repositories.source_cache import SourceCacheRepository
from app.repositories.sources import RssFeedRepository
from app.schemas.research import ResearchBriefDraft
from app.services.cancellation import WorkflowCancelled, ensure_not_cancelled
from app.services.runtime_settings import RuntimeSettingsService
from app.services.source_registry import SourceRegistryService
from app.services.topic_processing import normalize_text
from app.shared.urls import normalize_url, sha256_hex
from app.tools.executions import ToolContext, ToolExecutionLogger

logger = logging.getLogger(__name__)

RESEARCH_PROMPT_NAME = "research_brief"
RESEARCH_PROMPT_VERSION = 2

_HIGH_QUALITY_DOMAINS = (
    ".gov",
    ".edu",
    ".ac.ir",
    "openai.com",
    "anthropic.com",
    "ai.google",
    "deepmind.google",
    "microsoft.com",
    "meta.com",
    "nih.gov",
    "who.int",
    "nature.com",
    "science.org",
    "sciencedirect.com",
    "springer.com",
    "apa.org",
    "pubmed.ncbi.nlm.nih.gov",
    "arxiv.org",
)
_MEDIUM_QUALITY_DOMAINS = (
    "bbc.",
    "reuters.com",
    "nytimes.com",
    "theguardian.com",
    "wikipedia.org",
    "harvard.edu",
    "mit.edu",
    "stanford.edu",
    "hbr.org",
    "mckinsey.com",
)

# Tokens too generic to make an RSS item relevant to a specific topic.
_RESEARCH_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "about",
        "into",
        "your",
        "how",
        "what",
        "why",
        "does",
        "ada",
        # Persian / Arabic common words (already normalized by normalize_text)
        "این",
        "که",
        "را",
        "با",
        "برای",
        "از",
        "به",
        "در",
        "است",
        "می",
        "شود",
        "های",
        "تا",
        "هم",
        "یک",
        "شده",
        "کند",
        "بود",
    }
)

# Sponsored/ad/tracking links observed in organic search results. They are not
# evidence: extraction of those pages returns marketing copy that floods the
# research prompt budget and degrades brief quality.
_AD_URL_MARKERS = (
    "/aclick?",
    "msclkid=",
    "googleadservices.com",
    "doubleclick.net",
    "googlesyndication.com",
)


def _is_ad_or_tracking_url(url: str) -> bool:
    lowered = url.lower()
    return any(marker in lowered for marker in _AD_URL_MARKERS)


@dataclass
class SourceCandidate:
    url: str
    title: str | None
    snippet: str | None
    provider: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SourceEvidence:
    index: int
    url: str
    title: str
    text: str
    quality: str
    quality_score: int
    extraction_status: str
    provider: str = "unknown"


@dataclass
class ResearchTopicResult:
    topic_id: uuid.UUID
    status: str
    brief_version: int | None = None
    source_count: int = 0
    error: str | None = None


@dataclass
class ResearchCycleResult:
    cycle_id: uuid.UUID
    status: str
    topic_results: list[ResearchTopicResult] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        counter = Counter(result.status for result in self.topic_results)
        return {
            "completed": counter.get(ResearchRunStatus.COMPLETED.value, 0),
            "partial": counter.get(ResearchRunStatus.PARTIAL.value, 0),
            "failed": counter.get(ResearchRunStatus.FAILED.value, 0),
            "skipped": counter.get("skipped", 0),
            "total": len(self.topic_results),
        }


class ResearchService:
    def __init__(
        self,
        db: Session,
        *,
        search_provider,  # type: ignore[no-untyped-def]
        fetcher: SafeWebFetcher | None = None,
        extractor: ContentExtractor | None = None,
        llm_provider: LLMProvider,
        settings: Settings | None = None,
        sleep_between_queries: bool = True,
        feed_reader: HttpFeedReader | None = None,
        youtube_provider=None,  # type: ignore[no-untyped-def]
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.search_provider = search_provider
        self.fetcher = fetcher or SafeWebFetcher(settings=self.settings)
        self.extractor = extractor or TrafilaturaExtractor()
        self.llm = StructuredLLMClient(llm_provider, max_attempts=2)
        self.sleep_between_queries = sleep_between_queries
        self.feed_reader = feed_reader or HttpFeedReader(settings=self.settings)
        self.youtube_provider = youtube_provider

        self.topics = TopicRepository(db)
        self.cycles = DiscoveryCycleRepository(db)
        self.research = ResearchRepository(db)
        self.courses = CourseRepository(db)
        self.workflows = WorkflowRunRepository(db)
        self.registry = SourceRegistryService(db)
        self.cache = SourceCacheRepository(db)
        self.tool_logger = ToolExecutionLogger()

    # ------------------------------------------------------------------ public

    def _tool_context(self, topic: Topic | None, workflow: WorkflowRun) -> ToolContext:
        """Attribution for research tool calls (Phase 4 execution log)."""
        return ToolContext(
            workflow_run_id=str(workflow.id),
            discovery_cycle_id=str(topic.discovery_cycle_id) if topic.discovery_cycle_id else None,
            topic_id=str(topic.id) if topic is not None else None,
            agent="research",
        )

    def ensure_cycle_research(
        self, cycle_id: uuid.UUID, workflow: WorkflowRun, *, force: bool = False
    ) -> ResearchCycleResult:
        approved = self.topics.list_approved(cycle_id)
        if not approved:
            raise BusinessRuleError(
                "No approved topics are available for research. Submit the approvals first."
            )

        result = ResearchCycleResult(cycle_id=cycle_id, status=ResearchRunStatus.RUNNING.value)
        total = len(approved)
        for index, topic in enumerate(approved):
            ensure_not_cancelled(self.db, workflow.id)
            try:
                topic_result = self.research_topic(topic, workflow=workflow, force=force)
            except WorkflowCancelled:
                raise
            except Exception as exc:
                logger.exception(
                    "research_topic_failed",
                    extra={"topic_id": str(topic.id), "cycle_id": str(cycle_id)},
                )
                topic_result = ResearchTopicResult(
                    topic_id=topic.id,
                    status=ResearchRunStatus.FAILED.value,
                    error=str(exc)[:2000],
                )
            result.topic_results.append(topic_result)
            workflow.progress = min(95, int(80 * (index + 1) / max(1, total)))
            workflow.extra_metadata = {
                "completed": result.counts["completed"],
                "partial": result.counts["partial"],
                "failed": result.counts["failed"],
                "total": total,
            }
            self.db.commit()

        counts = result.counts
        if counts["completed"] + counts["partial"] + counts["skipped"] == 0:
            result.status = ResearchRunStatus.FAILED.value
        elif counts["failed"] > 0 or counts["partial"] > 0:
            result.status = ResearchRunStatus.PARTIAL.value
        else:
            result.status = ResearchRunStatus.COMPLETED.value

        workflow.status = (
            WorkflowStatus.FAILED.value
            if result.status == ResearchRunStatus.FAILED.value
            else (
                WorkflowStatus.PARTIAL.value
                if result.status == ResearchRunStatus.PARTIAL.value
                else WorkflowStatus.COMPLETED.value
            )
        )
        workflow.progress = 100
        workflow.completed_at = datetime.now(UTC)
        metadata: dict[str, Any] = dict(result.counts)
        search_stats = provider_stats(self.search_provider)
        if search_stats:
            metadata["search"] = search_stats
        workflow.extra_metadata = metadata
        self.db.commit()
        return result

    def research_topic(self, topic: Topic, *, workflow: WorkflowRun, force: bool = False) -> ResearchTopicResult:
        # Defense in depth: Deep Research is only ever allowed for topics a human
        # explicitly approved, regardless of how this method is reached.
        if topic.status != TopicStatus.APPROVED.value:
            raise BusinessRuleError(
                "Deep Research cannot start for a topic that has not passed human approval.",
                details={"topic_id": str(topic.id), "status": topic.status},
            )
        existing = self.research.latest_brief_for_topic(topic.id)
        if existing is not None and not force:
            return ResearchTopicResult(
                topic_id=topic.id,
                status="skipped",
                brief_version=existing.version,
                source_count=len(existing.sources or []),
            )

        run = self.research.add_run(
            ResearchRun(
                topic_id=topic.id,
                status=ResearchRunStatus.RUNNING.value,
                started_at=datetime.now(UTC),
                extra_metadata={"force": force},
            )
        )
        self.db.commit()

        try:
            evidence, source_rows, progressive = self._collect_sources(topic, run, workflow=workflow)
            run.extra_metadata = {
                "force": force,
                "sources_total": len(source_rows),
                "sources_extracted": sum(
                    1 for source in source_rows if source.extraction_status == ExtractionStatus.EXTRACTED.value
                ),
                # Phase 5: cache-first counters, gap analysis and the
                # supplementary round log with per-query reasons.
                "research": progressive,
            }
            self.db.commit()

            evidence = self._select_evidence(evidence)
            if not evidence:
                raise ProviderError(
                    "No usable evidence could be collected from the topic sources",
                    details={"topic_id": str(topic.id), "sources": len(source_rows)},
                )

            course = self._find_course(topic)
            draft, response = self._build_brief(topic, evidence, course, workflow=workflow)
            self._validate_citations(draft, evidence)

            # Source independence is measured by distinct hostname, not by the
            # number of URLs: several pages on one site are one independent
            # source for fact-checking purposes.
            domains = {
                (urlsplit(item.url).hostname or "").lower()
                for item in evidence
                if item.extraction_status == ExtractionStatus.EXTRACTED.value
            }
            limitations: list[str] = []
            if len(domains) < self.settings.research_min_independent_sources:
                limitations.append(
                    f"Only {len(domains)} independent source domain(s) were available; "
                    f"the target is {self.settings.research_min_independent_sources}."
                )
            snippet_only = [
                item for item in evidence if item.extraction_status != ExtractionStatus.EXTRACTED.value
            ]
            if snippet_only:
                limitations.append(
                    f"{len(snippet_only)} source(s) were search snippets only and were not fully verified."
                )
            validation_status = "validated" if not limitations else "needs_review"

            version = self.research.max_brief_version(topic.id) + 1
            sources_snapshot = [
                {
                    "index": item.index,
                    "title": item.title,
                    "url": item.url,
                    "provider": item.provider,
                    "quality": item.quality,
                    "quality_score": item.quality_score,
                    "extraction_status": item.extraction_status,
                }
                for item in evidence
            ]
            brief = self.research.add_brief(
                ResearchBrief(
                    topic_id=topic.id,
                    research_run_id=run.id,
                    version=version,
                    summary=draft.summary,
                    why_matters=draft.why_matters,
                    key_facts=[item.model_dump() for item in draft.key_facts],
                    claims=[item.model_dump() for item in draft.claims],
                    evidence=[item.model_dump() for item in draft.evidence],
                    examples=[item.statement for item in draft.examples],
                    statistics=[item.model_dump() for item in draft.statistics],
                    audience_questions=draft.audience_questions,
                    content_angle=draft.content_angle,
                    course_reference=course,
                    sources=sources_snapshot,
                    validation_status=validation_status,
                    limitations=limitations,
                    structured_data={
                        "suggested_cta": draft.suggested_cta,
                        "evidence_mode": "extracted"
                        if any(item.extraction_status == ExtractionStatus.EXTRACTED.value for item in evidence)
                        else "snippet_fallback",
                        "source_quality": min((item.quality_score for item in evidence), default=0),
                        "prompt_name": RESEARCH_PROMPT_NAME,
                        "prompt_version": RESEARCH_PROMPT_VERSION,
                        "model": response.model,
                        "provider": response.provider,
                        # Phase 5: progressive-research provenance on the brief.
                        "research": {
                            "cached_sources": progressive["cache"]["cached"],
                            "fresh_sources": progressive["cache"]["fresh"],
                            "gaps": progressive["gaps"],
                            "gaps_after": progressive.get("gaps_after", []),
                            "supplementary_queries": progressive["supplementary"].get("queries", []),
                        },
                    },
                )
            )
            self._record_usage(run.id, response, workflow.id, None)

            extracted_count = sum(
                1 for source in source_rows if source.extraction_status == ExtractionStatus.EXTRACTED.value
            )
            run.status = (
                ResearchRunStatus.COMPLETED.value
                if extracted_count >= self.settings.research_min_extracted_sources
                else ResearchRunStatus.PARTIAL.value
            )
            run.completed_at = datetime.now(UTC)
            run.error_message = (
                None
                if run.status == ResearchRunStatus.COMPLETED.value
                else "Research used search snippets because page extraction was unavailable."
            )
            self.db.commit()
            return ResearchTopicResult(
                topic_id=topic.id,
                status=run.status,
                brief_version=brief.version,
                source_count=len(evidence),
            )
        except WorkflowCancelled:
            self.db.rollback()
            run = self.research.get_run(run.id)
            if run is not None and run.status == ResearchRunStatus.RUNNING.value:
                run.status = ResearchRunStatus.FAILED.value
                run.completed_at = datetime.now(UTC)
                run.error_message = "Research cancelled by user."
                self.db.commit()
            raise
        except Exception as exc:
            self.db.rollback()
            run = self.research.get_run(run.id)
            if run is not None:
                run.status = ResearchRunStatus.FAILED.value
                run.completed_at = datetime.now(UTC)
                # ProviderError carries diagnostic details (HTTP status, body
                # excerpt, validation issues). Persist them with the message so
                # a failed run is diagnosable from the workspace alone.
                details = getattr(exc, "details", None)
                run.error_message = (
                    f"{exc} | details: {json.dumps(details, ensure_ascii=False, default=str)[:1800]}"
                    if details
                    else str(exc)[:2000]
                )
            self.db.commit()
            logger.warning(
                "research_run_failed",
                extra={
                    "topic_id": str(topic.id),
                    "extra_fields": {"error": str(exc), "details": getattr(exc, "details", None)},
                },
            )
            raise

    def progress(
        self,
        cycle_id: uuid.UUID,
        *,
        category_ids: list[uuid.UUID] | None = None,
    ) -> dict[str, Any]:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")
        approved = self.topics.list_approved(cycle_id, category_ids=category_ids)
        statuses: list[dict[str, Any]] = []
        counts = Counter()
        for topic in approved:
            brief = self.research.latest_brief_for_topic(topic.id)
            if brief is not None:
                status = ResearchRunStatus.COMPLETED.value
                version = brief.version
                source_count = len(brief.sources or [])
                error = None
                validation_status = brief.validation_status
                limitations = list(brief.limitations or [])
            else:
                run = self.research.latest_run_for_topic(topic.id)
                status = run.status if run else "pending"
                version = None
                source_count = len(run.sources) if run else 0
                error = run.error_message if run and run.status == ResearchRunStatus.FAILED.value else None
                validation_status = "unvalidated"
                limitations = []

            key = status if status in {"completed", "partial", "failed"} else "pending"
            counts[key] += 1
            statuses.append(
                {
                    "topic_id": topic.id,
                    "topic_title": topic.title,
                    "category_slug": topic.category.slug if topic.category else "",
                    "status": status,
                    "brief_version": version,
                    "source_count": source_count,
                    "error_message": error,
                    "validation_status": validation_status,
                    "limitations": limitations,
                }
            )

        workflow = self.workflows.latest_for(workflow_type="research", cycle_id=cycle_id)
        return {
            "cycle_id": cycle_id,
            "total_approved": len(approved),
            "completed": counts.get("completed", 0),
            "partial": counts.get("partial", 0),
            "failed": counts.get("failed", 0),
            "pending": counts.get("pending", 0),
            "topics": statuses,
            "workflow": workflow,
        }

    # ----------------------------------------------------------------- private

    def _collect_sources(
        self, topic: Topic, run: ResearchRun, *, workflow: WorkflowRun
    ) -> tuple[list[SourceEvidence], list[ResearchSource], dict[str, Any]]:
        """Progressive evidence collection (Phase 5).

        1. Gather candidates (topic sources → RSS → YouTube → web search).
        2. Process them cache-first (Phase 2 cache, Phase 4 tool logging).
        3. Analyse gaps against the brief requirements.
        4. Run one bounded supplementary search round when gaps remain.

        Returns the evidence, the persisted source rows and a ``research``
        metadata dict for the run/brief (cache counters, gaps, supplementary
        log with a recorded reason for every attempted query).
        """
        evidence: list[SourceEvidence] = []
        source_rows: list[ResearchSource] = []
        seen_urls: set[str] = set()

        candidates = self._gather_candidates(topic, workflow=workflow)
        self._process_candidates(
            topic, run, candidates, workflow=workflow, seen_urls=seen_urls, evidence=evidence, source_rows=source_rows
        )

        progressive: dict[str, Any] = {"cache": self._cache_summary(source_rows), "gaps": [], "supplementary": {}}
        gaps = self._analyze_gaps(evidence)
        progressive["gaps"] = gaps
        supplementary = self._run_supplementary_round(topic, gaps, workflow=workflow)
        progressive["supplementary"] = supplementary["log"]
        if supplementary["candidates"]:
            self._process_candidates(
                topic,
                run,
                supplementary["candidates"],
                workflow=workflow,
                seen_urls=seen_urls,
                evidence=evidence,
                source_rows=source_rows,
            )
            progressive["cache"] = self._cache_summary(source_rows)
            progressive["gaps_after"] = self._analyze_gaps(evidence)
        return evidence, source_rows, progressive

    def _process_candidates(
        self,
        topic: Topic,
        run: ResearchRun,
        candidates: list[SourceCandidate],
        *,
        workflow: WorkflowRun,
        seen_urls: set[str],
        evidence: list[SourceEvidence],
        source_rows: list[ResearchSource],
    ) -> None:
        """Fetch/extract candidates into the run; append evidence in place.

        Shared by the initial gather and the supplementary round. Evidence
        indexes continue from ``len(evidence)`` so citation numbers stay
        stable across rounds.
        """
        for candidate in candidates:
            ensure_not_cancelled(self.db, workflow.id)
            if candidate.url in seen_urls:
                continue
            seen_urls.add(candidate.url)
            # Single chokepoint for every candidate path (initial gather and
            # the supplementary round): sponsored ad/tracking links are not
            # evidence and one of them can flood the prompt budget with junk.
            if _is_ad_or_tracking_url(candidate.url):
                continue
            if self.research.find_source(run.id, candidate.url) is not None:
                continue

            canonical_url = normalize_url(candidate.url) or candidate.url
            registry_source = self.registry.find_by_url(canonical_url) or self.registry.find_by_url(candidate.url)
            source_metadata: dict[str, Any] = {
                **candidate.metadata,
                "provider": candidate.provider,
                "domain_quality": self._domain_quality(candidate.url)[0],
                "domain_quality_score": self._domain_quality(candidate.url)[1],
            }
            if registry_source is not None:
                source_metadata["input_source_id"] = str(registry_source.id)

            source_row = self.research.add_source(
                ResearchSource(
                    research_run_id=run.id,
                    input_source_id=registry_source.id if registry_source is not None else None,
                    url=candidate.url[:2048],
                    title=(candidate.title or "")[:500] or None,
                    snippet=candidate.snippet,
                    extraction_status=ExtractionStatus.PENDING.value,
                    source_metadata=source_metadata,
                )
            )
            self.db.commit()

            cached = (
                self.cache.find_valid(canonical_url)
                if self.settings.source_cache_enabled and canonical_url.startswith(("http://", "https://"))
                else None
            )
            if cached is not None:
                # Cache hit: reuse the previous extraction instead of fetching
                # the page again. The run still records its own source row and
                # the reviewer sees when the text was originally fetched.
                text = (cached.extracted_text or "").strip()[: self.settings.research_max_source_chars]
                source_row.extracted_text = text
                source_row.extraction_status = ExtractionStatus.EXTRACTED.value
                source_row.http_status = cached.http_status
                source_row.title = (cached.title or source_row.title or "")[:500] or None
                quality, score = self._domain_quality(candidate.url)
                source_row.source_metadata = {
                    **(source_row.source_metadata or {}),
                    "cache_hit": True,
                    "cache_fetched_at": cached.fetched_at.isoformat(),
                    "cache_expires_at": cached.expires_at.isoformat(),
                    "final_url": (cached.raw_metadata or {}).get("final_url", candidate.url),
                    "extraction_method": cached.extraction_method,
                    "domain_quality": quality,
                    "domain_quality_score": score,
                }
            else:
                try:
                    # One structured log row per fetch and per extraction
                    # (Phase 4). The cache path above bypasses both.
                    fetched = self.tool_logger.execute(
                        "web_fetch",
                        self.fetcher.fetch,
                        candidate.url,
                        context=self._tool_context(topic, workflow),
                        provider="safe_http",
                        input_summary={"url": candidate.url},
                        output_summary=lambda result: {
                            "status_code": result.status_code,
                            "bytes": result.size_bytes,
                        },
                    )
                    extracted = self.tool_logger.execute(
                        "content_extract",
                        self.extractor.extract,
                        fetched.text,
                        url=fetched.final_url,
                        context=self._tool_context(topic, workflow),
                        provider=getattr(self.extractor, "name", "trafilatura"),
                        input_summary={"url": fetched.final_url, "html_bytes": len(fetched.text)},
                        output_summary=lambda result: {
                            "success": result.success,
                            "method": result.method,
                            "chars": len(result.text or ""),
                        },
                    )
                    if extracted.success and extracted.text.strip():
                        text = extracted.text.strip()[: self.settings.research_max_source_chars]
                        source_row.extracted_text = text
                        source_row.extraction_status = ExtractionStatus.EXTRACTED.value
                        source_row.http_status = fetched.status_code
                        source_row.title = (extracted.title or source_row.title or "")[:500] or None
                        quality, score = self._domain_quality(fetched.final_url)
                        source_row.source_metadata = {
                            **(source_row.source_metadata or {}),
                            "final_url": fetched.final_url,
                            "extraction_method": extracted.method,
                            "content_type": fetched.content_type,
                            "domain_quality": quality,
                            "domain_quality_score": score,
                        }
                        if canonical_url.startswith(("http://", "https://")):
                            now = datetime.now(UTC)
                            self.cache.upsert(
                                canonical_url=canonical_url,
                                content_hash=sha256_hex(text),
                                title=source_row.title,
                                extracted_text=text,
                                http_status=fetched.status_code,
                                provider=candidate.provider,
                                extraction_method=extracted.method,
                                fetched_at=now,
                                expires_at=now + timedelta(days=self._cache_ttl_days()),
                                raw_metadata={"final_url": fetched.final_url},
                            )
                    else:
                        source_row.extraction_status = ExtractionStatus.FAILED.value
                        source_row.http_status = fetched.status_code
                        source_row.source_metadata = {
                            **(source_row.source_metadata or {}),
                            "extraction_error": extracted.error or "No usable text",
                            "final_url": fetched.final_url,
                        }
                except FetchError as exc:
                    source_row.extraction_status = ExtractionStatus.FAILED.value
                    source_row.source_metadata = {
                        **(source_row.source_metadata or {}),
                        "fetch_error": str(exc)[:500],
                    }
                except Exception as exc:
                    source_row.extraction_status = ExtractionStatus.FAILED.value
                    source_row.source_metadata = {
                        **(source_row.source_metadata or {}),
                        "unexpected_error": str(exc)[:500],
                    }
            self.db.commit()
            source_rows.append(source_row)

            quality, score = self._domain_quality(source_row.url)
            text = source_row.extracted_text or ""
            status = source_row.extraction_status
            if status == ExtractionStatus.EXTRACTED.value and text:
                evidence.append(
                    SourceEvidence(
                        index=len(evidence) + 1,
                        url=source_row.url,
                        title=source_row.title or source_row.url,
                        text=text,
                        quality=quality,
                        quality_score=score,
                        extraction_status=status,
                        provider=(source_row.source_metadata or {}).get("provider", "unknown"),
                    )
                )
            elif source_row.snippet and not self.settings.research_require_extracted_source:
                evidence.append(
                    SourceEvidence(
                        index=len(evidence) + 1,
                        url=source_row.url,
                        title=source_row.title or source_row.url,
                        text=source_row.snippet[: self.settings.research_max_source_chars],
                        quality=quality,
                        quality_score=score,
                        extraction_status=ExtractionStatus.SKIPPED.value,
                        provider=(source_row.source_metadata or {}).get("provider", "unknown"),
                    )
                )

    # ------------------------------------------------------- gap analysis (5)

    def _analyze_gaps(self, evidence: list[SourceEvidence]) -> list[dict[str, str]]:
        """Compare the collected evidence against the brief requirements.

        Mirrors the persisted-run analysis in ``ResearchPlanner`` so the UI
        sees identical gap kinds before and after a run.
        """
        extracted = [item for item in evidence if item.extraction_status == ExtractionStatus.EXTRACTED.value]
        domains = {(urlsplit(item.url).hostname or "").lower() for item in extracted}
        gaps: list[dict[str, str]] = []
        if len(extracted) < self.settings.research_min_extracted_sources:
            gaps.append(
                {
                    "kind": "insufficient_extracted",
                    "reason": "Fewer fully extracted pages than the configured minimum.",
                    "detail": f"extracted={len(extracted)} < min={self.settings.research_min_extracted_sources}",
                }
            )
        if len(domains) < self.settings.research_min_independent_sources:
            gaps.append(
                {
                    "kind": "insufficient_domains",
                    "reason": "Fewer independent source domains than the configured minimum.",
                    "detail": f"domains={len(domains)} < min={self.settings.research_min_independent_sources}",
                }
            )
        if len(evidence) < self.settings.research_sources_per_topic:
            gaps.append(
                {
                    "kind": "insufficient_evidence",
                    "reason": "Not enough usable evidence items for a well-grounded brief.",
                    "detail": f"evidence={len(evidence)} < target={self.settings.research_sources_per_topic}",
                }
            )
        return gaps

    def _run_supplementary_round(
        self, topic: Topic, gaps: list[dict[str, str]], *, workflow: WorkflowRun
    ) -> dict[str, Any]:
        """One bounded supplementary search round that closes recorded gaps.

        Every query carries the gap ``reason`` it targets; the round is capped
        by the runtime setting ``research_max_supplementary_queries`` (0
        disables it) and by the remaining search credit budget.
        """
        log: dict[str, Any] = {"enabled": True, "queries": [], "candidates": 0, "skipped_reason": None}
        if not gaps:
            log["skipped_reason"] = "no_gaps"
            return {"candidates": [], "log": log}

        cap = RuntimeSettingsService(self.db).get("research_max_supplementary_queries")
        if cap <= 0:
            log["skipped_reason"] = "supplementary_disabled"
            return {"candidates": [], "log": log}

        stats = provider_stats(self.search_provider)
        credits_used, max_credits = stats.get("credits_used"), stats.get("max_credits")
        if isinstance(credits_used, int) and isinstance(max_credits, int) and credits_used >= max_credits:
            log["skipped_reason"] = "search_credit_budget_exhausted"
            return {"candidates": [], "log": log}

        candidates: list[SourceCandidate] = []
        for item in self._supplementary_queries(topic, gaps)[:cap]:
            ensure_not_cancelled(self.db, workflow.id)
            try:
                results = self.tool_logger.execute(
                    "web_search",
                    self.search_provider.search,
                    item["query"],
                    max_results=self.settings.research_search_results_per_query,
                    language=topic.original_keyword.language if topic.original_keyword else None,
                    context=self._tool_context(topic, workflow),
                    provider=self._search_result_provider,
                    input_summary={"query": item["query"], "reason": item["reason"], "phase": "supplementary"},
                    output_summary=lambda items: {"results": len(items)},
                )
            except Exception as exc:
                logger.warning(
                    "research_supplementary_search_failed",
                    extra={
                        "topic_id": str(topic.id),
                        "extra_fields": {"query": item["query"], "error": str(exc)},
                    },
                )
                log["queries"].append({**item, "results": 0, "error": str(exc)[:200]})
                continue
            log["queries"].append({**item, "results": len(results)})
            for result in results:
                candidates.append(
                    SourceCandidate(
                        url=result.url,
                        title=result.title,
                        snippet=result.snippet,
                        provider=result.provider,
                        metadata={
                            **(result.metadata or {}),
                            "origin": "supplementary_search",
                            "gap_kinds": item["reason"],
                        },
                    )
                )
        log["candidates"] = len(candidates)
        return {"candidates": candidates, "log": log}

    def _supplementary_queries(self, topic: Topic, gaps: list[dict[str, str]]) -> list[dict[str, str]]:
        """Deterministic query variants for the supplementary round.

        The initial pass already searched the topic title and the raw keyword;
        variants narrow them by the category display name so the queries are
        meaningfully different instead of repeating the same search.
        """
        keyword = topic.original_keyword.keyword if topic.original_keyword else None
        category_name = (topic.category.name if topic.category else "").strip()
        kinds = ",".join(gap["kind"] for gap in gaps) or "insufficient_evidence"
        base = [topic.title]
        if keyword and keyword.casefold() != topic.title.casefold():
            base.append(keyword)

        variants: list[dict[str, str]] = []
        seen: set[str] = {query.casefold() for query in base}
        for stem in base:
            if not category_name:
                break
            variant = f"{stem} {category_name}".strip()
            if variant.casefold() in seen:
                continue
            seen.add(variant.casefold())
            variants.append({"query": variant, "reason": kinds})
        return variants

    def _cache_ttl_days(self) -> int:
        """Phase 9: cache TTL is runtime-editable (`source_cache_ttl_days`)."""
        return RuntimeSettingsService(self.db).get("source_cache_ttl_days")

    @staticmethod
    def _cache_summary(source_rows: list[ResearchSource]) -> dict[str, int]:
        """Cache-first counters reported on the run/brief (Phase 5)."""
        cached = sum(1 for row in source_rows if (row.source_metadata or {}).get("cache_hit"))
        return {"cached": cached, "fresh": len(source_rows) - cached}

    def _gather_candidates(self, topic: Topic, *, workflow: WorkflowRun) -> list[SourceCandidate]:
        """Collect candidate sources from every configured research tool.

        The order encodes priority: the topic's own discovery sources first,
        then the category's enabled RSS feeds, then YouTube search (only when
        an API key is configured), and finally the general web search provider.
        Every origin is deduplicated by URL and the total is capped by
        ``research_sources_per_topic`` so one chatty tool cannot starve the
        others.
        """

        candidates: list[SourceCandidate] = []
        for source in topic.sources:
            candidates.append(
                SourceCandidate(
                    url=source.url,
                    title=source.title,
                    snippet=source.snippet,
                    provider=source.provider,
                    metadata={"origin": "topic_discovery"},
                )
            )

        candidates.extend(self._candidates_from_rss_feeds(topic, workflow=workflow))
        candidates.extend(self._candidates_from_youtube(topic, workflow=workflow))
        candidates.extend(self._candidates_from_web_search(topic, workflow=workflow))

        deduped: list[SourceCandidate] = []
        seen: set[str] = set()
        for candidate in candidates:
            if not candidate.url.startswith(("http://", "https://")):
                continue
            # Defense in depth: search providers can still surface sponsored
            # ad/tracking links (observed as bing.com/aclick redirects). Their
            # pages are marketing content, not evidence, and one of them can
            # consume most of the prompt budget with junk text.
            if _is_ad_or_tracking_url(candidate.url):
                continue
            if candidate.url in seen:
                continue
            seen.add(candidate.url)
            deduped.append(candidate)
        return deduped[: self.settings.research_sources_per_topic]

    def _candidates_from_web_search(self, topic: Topic, *, workflow: WorkflowRun) -> list[SourceCandidate]:
        keyword = topic.original_keyword.keyword if topic.original_keyword else topic.title
        queries = [topic.title]
        if keyword.casefold() != topic.title.casefold():
            queries.append(keyword)

        candidates: list[SourceCandidate] = []
        for query in queries:
            ensure_not_cancelled(self.db, workflow.id)
            try:
                # One structured log row per external search call (Phase 4).
                results = self.tool_logger.execute(
                    "web_search",
                    self.search_provider.search,
                    query,
                    max_results=self.settings.research_search_results_per_query,
                    language=topic.original_keyword.language if topic.original_keyword else None,
                    context=self._tool_context(topic, workflow),
                    provider=self._search_result_provider,
                    input_summary={
                        "query": query,
                        "max_results": self.settings.research_search_results_per_query,
                    },
                    output_summary=lambda items: {"results": len(items)},
                )
            except Exception as exc:
                logger.warning(
                    "research_search_failed",
                    extra={
                        "topic_id": str(topic.id),
                        "extra_fields": {"query": query, "error": str(exc)},
                    },
                )
                continue
            for item in results:
                candidates.append(
                    SourceCandidate(
                        url=item.url,
                        title=item.title,
                        snippet=item.snippet,
                        provider=item.provider,
                        metadata={**(item.metadata or {}), "origin": "research_search"},
                    )
                )
        return candidates

    def _search_result_provider(self, results: list[Any]) -> str | None:
        if results:
            metadata = getattr(results[0], "metadata", None) or {}
            provider = metadata.get("search_provider") if isinstance(metadata, dict) else None
            if isinstance(provider, str) and provider:
                return provider
        return getattr(self.search_provider, "name", None)

    def _candidates_from_rss_feeds(self, topic: Topic, *, workflow: WorkflowRun) -> list[SourceCandidate]:
        """Relevance-filtered candidates from the category's enabled RSS feeds.

        Feed entries are recent articles of the whole category, so every entry
        is scored against the topic's title/keyword tokens and only entries
        that actually share a significant token become research candidates.
        """

        if topic.category_id is None:
            return []
        feeds, _total = RssFeedRepository(self.db).list(category_id=topic.category_id, limit=20)
        enabled = [feed for feed in feeds if feed.enabled]
        if not enabled:
            return []

        topic_tokens = self._topic_tokens(topic)
        cap = self.settings.research_rss_sources_per_topic
        scored: list[tuple[int, int, SourceCandidate]] = []
        for feed in enabled[:5]:
            ensure_not_cancelled(self.db, workflow.id)
            try:
                # One structured log row per feed fetch (Phase 4).
                fetched = self.tool_logger.execute(
                    "rss_fetch",
                    self.feed_reader.fetch,
                    feed.feed_url,
                    max_items=feed.max_items,
                    context=self._tool_context(topic, workflow),
                    provider="rss",
                    input_summary={"feed_url": feed.feed_url, "max_items": feed.max_items},
                    output_summary=lambda result: {"items": len(result.items), "error": bool(result.error)},
                )
            except Exception as exc:
                logger.warning(
                    "research_rss_fetch_failed",
                    extra={"extra_fields": {"feed": feed.feed_url[:200], "error": str(exc)[:200]}},
                )
                continue
            if fetched.error:
                logger.warning(
                    "research_rss_fetch_error",
                    extra={"extra_fields": {"feed": feed.feed_url[:200], "error": fetched.error[:200]}},
                )
                continue
            for item in fetched.items:
                if not item.link or not item.link.startswith(("http://", "https://")):
                    continue
                haystack = f"{item.title or ''} {item.summary or ''}"
                score = len(topic_tokens & self._text_tokens(haystack))
                if score <= 0:
                    continue
                scored.append(
                    (
                        score,
                        len(scored),  # stable tie-breaker keeps feed order deterministic
                        SourceCandidate(
                            url=item.link[:2048],
                            title=(item.title or "")[:500] or None,
                            snippet=(item.summary or "")[:1500] or None,
                            provider="rss",
                            metadata={
                                "origin": "research_rss",
                                "feed_name": feed.source_name,
                                "feed_url": feed.feed_url[:2048],
                            },
                        ),
                    )
                )
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [candidate for _score, _tie, candidate in scored[:cap]]

    def _candidates_from_youtube(self, topic: Topic, *, workflow: WorkflowRun) -> list[SourceCandidate]:
        """YouTube video candidates via the Data API.

        Only runs when ``YOUTUBE_API_KEY`` is configured; failures are isolated
        and never block the remaining research sources.
        """

        api_key = self.settings.youtube_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            return []
        query = topic.original_keyword.keyword if topic.original_keyword else topic.title
        cap = self.settings.research_youtube_sources_per_topic
        try:
            provider = self.youtube_provider or YouTubeDataApiProvider(
                api_key=api_key,
                base_url=self.settings.youtube_api_base_url,
                timeout_seconds=self.settings.youtube_timeout_seconds,
                proxy_url=self.settings.youtube_proxy_url or None,
            )

            def _youtube_call() -> tuple[list[str], dict[str, Any]]:
                ids = provider.search_video_ids(
                    query,
                    order="relevance",
                    max_results=cap,
                    relevance_language=topic.original_keyword.language if topic.original_keyword else None,
                )
                return ids, (provider.get_videos(ids) if ids else {})

            # One structured log row per YouTube Data API call (Phase 4).
            video_ids, videos = self.tool_logger.execute(
                "youtube_search",
                _youtube_call,
                context=self._tool_context(topic, workflow),
                provider="youtube_data_api",
                input_summary={"query": query, "max_results": cap},
                output_summary=lambda pair: {"videos": len(pair[1])},
            )
        except Exception as exc:
            logger.warning(
                "research_youtube_search_failed",
                extra={"topic_id": str(topic.id), "extra_fields": {"error": str(exc)[:200]}},
            )
            return []

        candidates: list[SourceCandidate] = []
        for video_id in video_ids:
            video = videos.get(video_id)
            if video is None:
                continue
            candidates.append(
                SourceCandidate(
                    url=f"https://www.youtube.com/watch?v={video_id}",
                    title=(video.title or "")[:500] or None,
                    snippet=(video.description or "")[:1500] or None,
                    provider="youtube",
                    metadata={
                        "origin": "research_youtube",
                        "video_id": video_id,
                        "channel_title": video.channel_title,
                    },
                )
            )
            if len(candidates) >= cap:
                break
        return candidates

    @staticmethod
    def _topic_tokens(topic: Topic) -> set[str]:
        keyword = topic.original_keyword.keyword if topic.original_keyword else ""
        return ResearchService._text_tokens(f"{topic.title} {keyword}")

    @staticmethod
    def _text_tokens(value: str) -> set[str]:
        normalized = normalize_text(value or "")
        return {
            token
            for token in re.split(r"\W+", normalized, flags=re.UNICODE)
            if len(token) >= 3 and token not in _RESEARCH_STOPWORDS
        }

    def _select_evidence(self, evidence: list[SourceEvidence]) -> list[SourceEvidence]:
        extracted = [item for item in evidence if item.extraction_status == ExtractionStatus.EXTRACTED.value]
        if len(extracted) >= self.settings.research_min_extracted_sources:
            return extracted
        if self.settings.research_require_extracted_source:
            return []
        return evidence

    def _build_brief(
        self, topic: Topic, evidence: list[SourceEvidence], course: dict[str, Any] | None, *, workflow: WorkflowRun
    ) -> tuple[ResearchBriefDraft, Any]:
        source_blocks = []
        budget = self.settings.research_prompt_max_chars
        used = 0
        for item in evidence:
            label = (
                "EXTRACTED PAGE CONTENT"
                if item.extraction_status == ExtractionStatus.EXTRACTED.value
                else "SEARCH SNIPPET ONLY — UNVERIFIED"
            )
            text = item.text[: self.settings.research_max_source_chars]
            remaining = max(0, budget - used)
            text = text[:remaining]
            used += len(text)
            source_blocks.append(
                f"[SOURCE {item.index}]\n"
                f"Title: {item.title}\n"
                f"URL: {item.url}\n"
                f"Quality: {item.quality} ({item.quality_score}/100)\n"
                f"Evidence type: {label}\n"
                f"Content:\n{text}\n"
                f"[/SOURCE {item.index}]"
            )
            if used >= budget:
                break

        course_block = "No specific course matched this topic; do not invent one."
        if course:
            course_block = (
                f"- Title: {course['title']}\n"
                f"- Department: {course['department']}\n"
                f"- URL: {course.get('url') or 'No URL supplied; do not invent one.'}"
            )

        category_slug = topic.category.slug if topic.category else ""
        system_prompt = render_prompt_file("research_brief/system_v2.md")
        user_prompt = render_prompt_file(
            "research_brief/user_v2.md",
            topic=topic.title,
            category=category_slug,
            keyword=topic.original_keyword.keyword if topic.original_keyword else topic.title,
            content_angle=topic.content_angle or "",
            course_block=course_block,
            source_count=str(len(source_blocks)),
            source_blocks="\n\n".join(source_blocks),
        )
        draft, response = self.tool_logger.execute(
            "llm_generate",
            lambda: self.llm.generate(
                ResearchBriefDraft,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                prompt_name=RESEARCH_PROMPT_NAME,
                prompt_version=RESEARCH_PROMPT_VERSION,
                metadata={
                    "task": "research_brief",
                    "context": {
                        "topic": topic.title,
                        "category_slug": category_slug,
                        "content_angle": topic.content_angle,
                        "sources": [
                            {
                                "index": item.index,
                                "title": item.title,
                                "url": item.url,
                                "text": item.text,
                                "snippet": item.text,
                            }
                            for item in evidence
                        ],
                    },
                },
                temperature=0.2,
                max_output_tokens=self.settings.research_brief_max_output_tokens,
            ),
            context=self._tool_context(topic, workflow),
            provider=lambda pair: getattr(pair[1], "provider", None),
            input_summary={
                "task": "research_brief",
                "prompt": RESEARCH_PROMPT_NAME,
                "prompt_version": RESEARCH_PROMPT_VERSION,
                "sources": len(evidence),
            },
            output_summary=lambda pair: {
                "model": getattr(pair[1], "model", None),
                "input_tokens": getattr(pair[1], "input_tokens", None),
                "output_tokens": getattr(pair[1], "output_tokens", None),
            },
        )
        return draft, response

    @staticmethod
    def _validate_citations(draft: ResearchBriefDraft, evidence: list[SourceEvidence]) -> None:
        valid = {item.index for item in evidence}
        groups = (
            draft.key_facts,
            draft.claims,
            draft.evidence,
            draft.examples,
            draft.statistics,
        )
        for group in groups:
            for item in group:
                invalid = set(item.source_indexes) - valid
                if invalid:
                    raise ProviderError(
                        "Research brief cited sources that were not supplied",
                        details={"invalid_indexes": sorted(invalid)},
                    )

    def _find_course(self, topic: Topic) -> dict[str, Any] | None:
        if not topic.category_id:
            return None
        courses = self.courses.list(category_id=topic.category_id, is_active=True)[0]
        keyword = normalize_text(topic.original_keyword.keyword if topic.original_keyword else topic.title)
        title = normalize_text(topic.title)
        best: Course | None = None
        best_score = 0
        for course in courses:
            for related in course.related_keywords or []:
                related_norm = normalize_text(related)
                if not related_norm:
                    continue
                if related_norm in keyword or related_norm in title:
                    score = len(related_norm)
                    if score > best_score:
                        best_score = score
                        best = course
        if best is None:
            return None
        return {
            "id": str(best.id),
            "title": best.title,
            "department": best.department,
            "url": best.url,  # Never invented; may be null.
        }

    @staticmethod
    def _domain_quality(url: str) -> tuple[str, int]:
        hostname = (urlsplit(url).hostname or "").lower()
        if any(hostname.endswith(domain) or domain in hostname for domain in _HIGH_QUALITY_DOMAINS):
            return "high", 90
        if any(domain in hostname for domain in _MEDIUM_QUALITY_DOMAINS):
            return "medium", 65
        if hostname.endswith(".org"):
            return "medium", 55
        return "unknown", 40

    def _record_usage(
        self,
        run_id: uuid.UUID,
        response,  # type: ignore[no-untyped-def]
        workflow_id: uuid.UUID | None,
        content_item_id: uuid.UUID | None,
    ) -> None:
        self.db.add(
            LLMUsage(
                workflow_run_id=workflow_id,
                content_item_id=content_item_id,
                research_run_id=run_id,
                provider=response.provider,
                model=response.model,
                prompt_name=RESEARCH_PROMPT_NAME,
                prompt_version=RESEARCH_PROMPT_VERSION,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                request_duration_ms=response.request_duration_ms,
                estimated_cost_usd=response.estimated_cost_usd,
            )
        )


__all__ = ["ResearchCycleResult", "ResearchService", "ResearchTopicResult", "TopicStatus"]
