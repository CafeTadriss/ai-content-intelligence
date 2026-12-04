"""Research reliability: ad-link filtering, a fitting brief budget, error detail.

Production evidence behind these tests:

- DuckDuckGo surfaced sponsored ``bing.com/aclick`` links; 163 of them became
  research sources and 81 were even "extracted", flooding the prompt budget
  with marketing copy instead of evidence.
- The brief output contract allowed far more text than the output token
  budget, so the model truncated mid-JSON (``finish_reason=length``) and the
  whole run failed — reproduced live against the configured provider.
- ``research_runs.error_message`` stored only the exception message, so
  provider rejections (HTTP status/body) were undiagnosable.

All fakes are in-memory; no network anywhere.
"""

from __future__ import annotations

import json
import sys
import types
import unittest.mock as mock
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ProviderError
from app.models.discovery import DiscoveryCycle, Topic
from app.models.enums import DiscoveryCycleStatus, ExtractionStatus, TopicStatus, WorkflowStatus, WorkflowType
from app.models.research import ResearchRun, ResearchSource
from app.models.workflow import WorkflowRun
from app.providers.extraction.base import ExtractionResult
from app.providers.fetch.safe_http import FetchResult
from app.providers.llm.base import LLMRequest, LLMResponse
from app.providers.llm.mock import MockLLMProvider
from app.providers.search.base import SearchResult
from app.providers.search.duckduckgo import DuckDuckGoSearchProvider
from app.schemas.research import ResearchBriefDraft
from app.services.research import ResearchService, _is_ad_or_tracking_url
from app.services.topic_processing import normalize_text

# --------------------------------------------------------------------- fakes


class MixedSearch:
    """Returns one organic result plus the ad shapes seen in production."""

    name = "fake-mixed"

    def __init__(self) -> None:
        self.queries: list[str] = []

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list[SearchResult]:
        self.queries.append(query)
        return [
            SearchResult(
                title="Organic result",
                url="https://example.org/guide/study-methods",
                snippet="یک راهنمای واقعی.",
                provider=self.name,
                metadata={"search_provider": self.name},
            ),
            SearchResult(
                title="Sponsored",
                url="https://www.bing.com/aclick?ld=e8abc&u=aHR0&rlid=r1",
                snippet="Buy our course now.",
                provider=self.name,
                metadata={"search_provider": self.name},
            ),
            SearchResult(
                title="Ad network",
                url="https://www.googleadservices.com/pagead/aclk?sa=L",
                snippet="Sponsored link.",
                provider=self.name,
                metadata={"search_provider": self.name},
            ),
        ]


class FakeExtractor:
    name = "fake-extract"

    def extract(self, html: str, *, url: str | None = None) -> ExtractionResult:
        return ExtractionResult(
            success=True,
            text="Real extracted evidence about study methods and learning science.",
            title="Extracted page",
            method="fake",
        )


class FakeFetcher:
    name = "fake-fetch"

    def fetch(self, url: str) -> FetchResult:
        text = "<html><body><p>محتوای آزمایشی</p></body></html>"
        return FetchResult(
            url=url, final_url=url, status_code=200, content_type="text/html",
            text=text, size_bytes=len(text), metadata={},
        )


class FailingLLM:
    """Raises a ProviderError that carries diagnostic details."""

    name = "fake-failing"
    model = "fake-failing-v1"

    def __init__(self) -> None:
        self.calls = 0

    def generate_structured(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        raise ProviderError(
            "LLM provider rejected the request",
            details={"status": 413, "body": '{"error":{"message":"request too large"}}'},
        )


# -------------------------------------------------------------------- helpers


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {"environment": "test", "research_sources_per_topic": 5}
    values.update(overrides)
    return Settings(**values)


def _workflow(db: Session, cycle_id) -> WorkflowRun:
    workflow = WorkflowRun(
        workflow_type=WorkflowType.RESEARCH.value,
        discovery_cycle_id=cycle_id,
        status=WorkflowStatus.RUNNING.value,
        started_at=None,
    )
    db.add(workflow)
    db.commit()
    return workflow


def _approved_topic(db: Session) -> Topic:
    from app.models.catalog import Category

    category = db.scalar(select(Category).where(Category.slug == "ai"))
    assert category is not None
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.RUNNING.value,
        target_ai_count=1,
        target_academic_count=0,
        category_targets={},
    )
    db.add(cycle)
    db.flush()
    topic = Topic(
        discovery_cycle_id=cycle.id,
        category_id=category.id,
        title="موضوع آزمایشی پژوهش",
        normalized_title=normalize_text("موضوع آزمایشی پژوهش"),
        description="توضیح آزمایشی.",
        status=TopicStatus.APPROVED.value,
        source_metadata={},
        scores={},
    )
    db.add(topic)
    db.commit()
    return topic


# --------------------------------------------------------------------- tests


def test_duckduckgo_provider_drops_ad_results() -> None:
    provider = DuckDuckGoSearchProvider(
        timeout_seconds=1.0, region="wt-wt", safesearch="moderate", user_agent="test", proxy_url="",
    )

    raw = [
        {"href": "https://example.org/organic", "title": "Organic", "body": "real"},
        {"href": "https://www.bing.com/aclick?ld=x&u=y", "title": "Sponsored", "body": "ad"},
        {"href": "https://track.example/click?msclkid=abc", "title": "Tracked", "body": "ad"},
    ]
    fake_ddgs = mock.MagicMock()
    fake_ddgs.return_value.__enter__.return_value.text.return_value = raw
    fake_module = types.ModuleType("ddgs")
    fake_module.DDGS = fake_ddgs
    with mock.patch.dict(sys.modules, {"ddgs": fake_module}):
        results = provider.search("anything", max_results=5)
    assert [item.url for item in results] == ["https://example.org/organic"]


def test_is_ad_or_tracking_url_shapes() -> None:
    assert _is_ad_or_tracking_url("https://www.bing.com/aclick?ld=x")
    assert _is_ad_or_tracking_url("https://x.example/page?msclkid=abc")
    assert _is_ad_or_tracking_url("https://www.googleadservices.com/pagead/aclk")
    assert not _is_ad_or_tracking_url("https://example.org/article")


def test_research_run_never_persists_ad_sources(db: Session, seeded) -> None:
    topic = _approved_topic(db)
    workflow = _workflow(db, topic.discovery_cycle_id)
    service = ResearchService(
        db,
        search_provider=MixedSearch(),
        fetcher=FakeFetcher(),
        extractor=FakeExtractor(),
        llm_provider=MockLLMProvider(_settings()),
        settings=_settings(),
        sleep_between_queries=False,
    )

    result = service.research_topic(topic, workflow=workflow)
    assert result.status in {"completed", "partial"}
    assert result.brief_version == 1

    urls = set(db.scalars(select(ResearchSource.url)).all())
    assert urls, "organic candidate must be persisted"
    assert all(not _is_ad_or_tracking_url(url) for url in urls)


def test_provider_error_details_are_persisted(db: Session, seeded) -> None:
    topic = _approved_topic(db)
    workflow = _workflow(db, topic.discovery_cycle_id)
    service = ResearchService(
        db,
        search_provider=MixedSearch(),
        fetcher=FakeFetcher(),
        extractor=FakeExtractor(),
        llm_provider=FailingLLM(),
        settings=_settings(),
        sleep_between_queries=False,
    )

    with pytest.raises(ProviderError):
        service.research_topic(topic, workflow=workflow)

    run = db.scalar(select(ResearchRun).order_by(ResearchRun.started_at.desc()))
    assert run is not None and run.status == "failed"
    assert run.error_message is not None
    assert "LLM provider rejected the request" in run.error_message
    assert "413" in run.error_message
    assert "request too large" in run.error_message


def test_worst_case_brief_fits_output_budget() -> None:
    """A draft at every schema cap must fit ``research_brief_max_output_tokens``."""
    settings = _settings()
    statement = "x" * 400
    worst = ResearchBriefDraft(
        summary="s" * 2000,
        why_matters="w" * 1200,
        key_facts=[{"statement": statement, "source_indexes": [1]} for _ in range(8)],
        claims=[{"statement": statement, "source_indexes": [1]} for _ in range(6)],
        evidence=[{"statement": statement, "source_indexes": [1]} for _ in range(6)],
        examples=[{"statement": statement, "source_indexes": [1]} for _ in range(4)],
        statistics=[{"statement": statement, "value": "v" * 200, "source_indexes": [1]} for _ in range(6)],
        audience_questions=["question " * 15 for _ in range(6)],
        content_angle="a" * 600,
        suggested_cta="c" * 300,
    )
    payload = json.dumps(worst.model_dump(), ensure_ascii=False)
    # Pessimistic tokenisation (3 characters per token) must stay inside the
    # budget, otherwise the model truncates mid-JSON again.
    assert len(payload) / 3 < settings.research_brief_max_output_tokens


def test_extracted_sources_still_drive_run_status(db: Session, seeded) -> None:
    topic = _approved_topic(db)
    workflow = _workflow(db, topic.discovery_cycle_id)
    service = ResearchService(
        db,
        search_provider=MixedSearch(),
        fetcher=FakeFetcher(),
        extractor=FakeExtractor(),
        llm_provider=MockLLMProvider(_settings()),
        settings=_settings(),
        sleep_between_queries=False,
    )
    service.research_topic(topic, workflow=workflow)
    statuses = db.scalars(select(ResearchSource.extraction_status)).all()
    assert ExtractionStatus.EXTRACTED.value in statuses
