"""Research orchestration and reusable Research Brief construction."""

from __future__ import annotations

import logging
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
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
from app.repositories.catalog import CourseRepository
from app.repositories.discovery import (
    DiscoveryCycleRepository,
    TopicRepository,
    WorkflowRunRepository,
)
from app.repositories.research import ResearchRepository
from app.schemas.research import ResearchBriefDraft
from app.services.cancellation import WorkflowCancelled, ensure_not_cancelled
from app.services.topic_processing import normalize_text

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
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.search_provider = search_provider
        self.fetcher = fetcher or SafeWebFetcher(settings=self.settings)
        self.extractor = extractor or TrafilaturaExtractor()
        self.llm = StructuredLLMClient(llm_provider, max_attempts=2)
        self.sleep_between_queries = sleep_between_queries

        self.topics = TopicRepository(db)
        self.cycles = DiscoveryCycleRepository(db)
        self.research = ResearchRepository(db)
        self.courses = CourseRepository(db)
        self.workflows = WorkflowRunRepository(db)

    # ------------------------------------------------------------------ public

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
        workflow.extra_metadata = result.counts
        self.db.commit()
        return result

    def research_topic(self, topic: Topic, *, workflow: WorkflowRun, force: bool = False) -> ResearchTopicResult:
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
            evidence, source_rows = self._collect_sources(topic, run, workflow=workflow)
            run.extra_metadata = {
                "force": force,
                "sources_total": len(source_rows),
                "sources_extracted": sum(
                    1 for source in source_rows if source.extraction_status == ExtractionStatus.EXTRACTED.value
                ),
            }
            self.db.commit()

            evidence = self._select_evidence(evidence)
            if not evidence:
                raise ProviderError(
                    "No usable evidence could be collected from the topic sources",
                    details={"topic_id": str(topic.id), "sources": len(source_rows)},
                )

            course = self._find_course(topic)
            draft, response = self._build_brief(topic, evidence, course)
            self._validate_citations(draft, evidence)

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
                run.error_message = str(exc)[:2000]
            self.db.commit()
            logger.warning(
                "research_run_failed",
                extra={"topic_id": str(topic.id), "extra_fields": {"error": str(exc)}},
            )
            raise

    def progress(self, cycle_id: uuid.UUID) -> dict[str, Any]:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")
        approved = self.topics.list_approved(cycle_id)
        statuses: list[dict[str, Any]] = []
        counts = Counter()
        for topic in approved:
            brief = self.research.latest_brief_for_topic(topic.id)
            if brief is not None:
                status = ResearchRunStatus.COMPLETED.value
                version = brief.version
                source_count = len(brief.sources or [])
                error = None
            else:
                run = self.research.latest_run_for_topic(topic.id)
                status = run.status if run else "pending"
                version = None
                source_count = len(run.sources) if run else 0
                error = run.error_message if run and run.status == ResearchRunStatus.FAILED.value else None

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
    ) -> tuple[list[SourceEvidence], list[ResearchSource]]:
        candidates = self._gather_candidates(topic, workflow=workflow)
        evidence: list[SourceEvidence] = []
        source_rows: list[ResearchSource] = []
        seen_urls: set[str] = set()

        for candidate in candidates:
            ensure_not_cancelled(self.db, workflow.id)
            if candidate.url in seen_urls:
                continue
            seen_urls.add(candidate.url)
            if self.research.find_source(run.id, candidate.url) is not None:
                continue

            source_row = self.research.add_source(
                ResearchSource(
                    research_run_id=run.id,
                    url=candidate.url[:2048],
                    title=(candidate.title or "")[:500] or None,
                    snippet=candidate.snippet,
                    extraction_status=ExtractionStatus.PENDING.value,
                    source_metadata={
                        **candidate.metadata,
                        "provider": candidate.provider,
                        "domain_quality": self._domain_quality(candidate.url)[0],
                        "domain_quality_score": self._domain_quality(candidate.url)[1],
                    },
                )
            )
            self.db.commit()

            try:
                fetched = self.fetcher.fetch(candidate.url)
                extracted = self.extractor.extract(fetched.text, url=fetched.final_url)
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
        return evidence, source_rows

    def _gather_candidates(self, topic: Topic, *, workflow: WorkflowRun) -> list[SourceCandidate]:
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

        keyword = topic.original_keyword.keyword if topic.original_keyword else topic.title
        queries = [topic.title]
        if keyword.casefold() != topic.title.casefold():
            queries.append(keyword)

        for query in queries:
            ensure_not_cancelled(self.db, workflow.id)
            try:
                results = self.search_provider.search(
                    query,
                    max_results=self.settings.research_search_results_per_query,
                    language=topic.original_keyword.language if topic.original_keyword else None,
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

        deduped: list[SourceCandidate] = []
        seen: set[str] = set()
        for candidate in candidates:
            if not candidate.url.startswith(("http://", "https://")):
                continue
            if candidate.url in seen:
                continue
            seen.add(candidate.url)
            deduped.append(candidate)
        return deduped[: self.settings.research_sources_per_topic]

    def _select_evidence(self, evidence: list[SourceEvidence]) -> list[SourceEvidence]:
        extracted = [item for item in evidence if item.extraction_status == ExtractionStatus.EXTRACTED.value]
        if len(extracted) >= self.settings.research_min_extracted_sources:
            return extracted
        if self.settings.research_require_extracted_source:
            return []
        return evidence

    def _build_brief(
        self, topic: Topic, evidence: list[SourceEvidence], course: dict[str, Any] | None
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
        draft, response = self.llm.generate(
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
            max_output_tokens=2500,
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
