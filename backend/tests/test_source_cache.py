"""Phase 2: shared extraction cache and registry provenance in research.

The cache stores one extraction per canonical URL. A valid row is reused
without a network call; an expired row re-fetches. Every ``ResearchSource``
points back at the registry entry for its URL.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.catalog import Category
from app.models.discovery import DiscoveryCycle, Topic, TopicSource
from app.models.enums import (
    DiscoveryCycleStatus,
    InputMethod,
    ResearchRunStatus,
    SourceProcessingStatus,
    SourceType,
    TopicStatus,
    WorkflowStatus,
)
from app.models.research import ResearchRun
from app.models.sources import InputSource, SourceCacheEntry
from app.models.workflow import WorkflowRun
from app.providers.extraction.base import ExtractionResult
from app.providers.fetch.safe_http import FetchResult
from app.providers.llm.mock import MockLLMProvider
from app.providers.search.base import SearchResult
from app.services.research import ResearchService
from app.shared.urls import canonical_dedupe_key, normalize_url

URL = "https://example.com/research-cache"


class EmptySearch:
    name = "empty"

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list[SearchResult]:
        return []


class CountingFetcher:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def fetch(self, url: str) -> FetchResult:
        self.calls.append(url)
        text = "<html><body><p>محتوای آزمایشی</p></body></html>"
        return FetchResult(
            url=url,
            final_url=url,
            status_code=200,
            content_type="text/html",
            text=text,
            size_bytes=len(text),
            metadata={},
        )


class FakeExtractor:
    def extract(self, html: str, *, url: str | None = None) -> ExtractionResult:
        return ExtractionResult(
            success=True,
            text="متن استخراج‌شده‌ی آزمایشی درباره‌ی موضوع پژوهش و روش یادگیری.",
            title="عنوان منبع پژوهش",
            method="fake",
        )


def _settings() -> Settings:
    return Settings(
        environment="test",
        source_cache_enabled=True,
        source_cache_ttl_days=30,
        research_sources_per_topic=5,
    )


def _setup(db: Session) -> tuple[Category, DiscoveryCycle, Topic, WorkflowRun]:
    category = db.scalar(select(Category).where(Category.slug == "ai"))
    assert category is not None
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.RUNNING.value,
        target_ai_count=1,
        target_academic_count=0,
        category_targets={category.slug: 1},
    )
    db.add(cycle)
    db.commit()

    topic = Topic(
        discovery_cycle_id=cycle.id,
        category_id=category.id,
        title="موضوع پژوهش آزمایشی برای کش",
        normalized_title="موضوع پژوهش آزمایشی برای کش",
        status=TopicStatus.APPROVED.value,
        source_metadata={},
        scores={},
    )
    db.add(topic)
    db.flush()
    db.add(
        TopicSource(
            topic_id=topic.id,
            url=URL,
            title="منبع پژوهش",
            snippet="خلاصه‌ی منبع پژوهش.",
            provider="fake",
            source_metadata={},
        )
    )
    workflow = WorkflowRun(
        workflow_type="research",
        discovery_cycle_id=cycle.id,
        status=WorkflowStatus.RUNNING.value,
    )
    db.add(workflow)
    db.commit()
    return category, cycle, topic, workflow


def _registry_row(db: Session, category: Category) -> InputSource:
    canonical = normalize_url(URL)
    row = InputSource(
        source_type=SourceType.WEB.value,
        input_method=InputMethod.MANUAL.value,
        priority=1,
        category_id=category.id,
        original_url=URL,
        canonical_url=canonical,
        title="منبع رجیستری",
        dedupe_key=canonical_dedupe_key(SourceType.WEB.value, url=canonical),
        processing_status=SourceProcessingStatus.SUCCESS.value,
    )
    db.add(row)
    db.commit()
    return row


def _run(db: Session, topic: Topic) -> ResearchRun:
    run = ResearchRun(topic_id=topic.id, status=ResearchRunStatus.RUNNING.value)
    db.add(run)
    db.commit()
    return run


def _service(db: Session, fetcher: CountingFetcher) -> ResearchService:
    return ResearchService(
        db,
        search_provider=EmptySearch(),
        fetcher=fetcher,
        extractor=FakeExtractor(),
        llm_provider=MockLLMProvider(_settings()),
        settings=_settings(),
        sleep_between_queries=False,
    )


def test_research_reuses_cached_extraction_and_links_registry(db: Session, seeded) -> None:
    category, _cycle, topic, workflow = _setup(db)
    registry = _registry_row(db, category)
    fetcher = CountingFetcher()
    service = _service(db, fetcher)

    evidence, rows, _progressive = service._collect_sources(topic, _run(db, topic), workflow=workflow)
    assert len(rows) == 1
    assert rows[0].input_source_id == registry.id
    assert rows[0].source_metadata["input_source_id"] == str(registry.id)
    assert fetcher.calls == [URL]
    assert evidence and evidence[0].text

    cache = db.scalar(select(SourceCacheEntry))
    assert cache is not None
    assert cache.canonical_url == normalize_url(URL)
    assert cache.extracted_text
    assert cache.content_hash
    assert cache.expires_at > datetime.now(UTC)

    # A second run for the same URL must not hit the network again.
    second_evidence, second_rows, _second = service._collect_sources(topic, _run(db, topic), workflow=workflow)
    assert fetcher.calls == [URL]
    assert len(second_rows) == 1
    assert second_rows[0].source_metadata["cache_hit"] is True
    assert second_rows[0].input_source_id == registry.id
    assert second_evidence and second_evidence[0].text


def test_expired_cache_entry_refetches(db: Session, seeded) -> None:
    _category, _cycle, topic, workflow = _setup(db)
    fetcher = CountingFetcher()
    service = _service(db, fetcher)

    service._collect_sources(topic, _run(db, topic), workflow=workflow)
    assert fetcher.calls == [URL]

    cache = db.scalar(select(SourceCacheEntry))
    assert cache is not None
    cache.expires_at = datetime.now(UTC) - timedelta(days=1)
    db.commit()

    _, rows, _ = service._collect_sources(topic, _run(db, topic), workflow=workflow)
    assert fetcher.calls == [URL, URL]
    assert rows[0].source_metadata.get("cache_hit") is not True
