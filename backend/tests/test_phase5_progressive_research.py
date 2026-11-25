"""Phase 5: progressive research — planner, gap analysis, supplementary round.

The pipeline is: gather → cache-first extraction → gap analysis → one bounded
supplementary search round → brief. Every supplementary query records the gap
``reason`` it targets; the round is capped by the runtime setting
``research_max_supplementary_queries`` (0 disables it) and by the remaining
search credit budget. All fakes are in-memory: no network anywhere.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.discovery import DiscoveryCycle, Topic
from app.models.enums import DiscoveryCycleStatus, TopicStatus, WorkflowStatus, WorkflowType
from app.models.research import ResearchRun
from app.models.workflow import WorkflowRun
from app.providers.extraction.base import ExtractionResult
from app.providers.fetch.safe_http import FetchResult
from app.providers.llm.mock import MockLLMProvider
from app.providers.search.base import SearchResult
from app.services.research import ResearchService
from app.services.research_planner import RESEARCH_STAGES, ResearchPlanner
from app.services.runtime_settings import RuntimeSettingsService

# --------------------------------------------------------------------- fakes


class RoundAwareSearch:
    """Returns distinct, query-tagged URLs so each round adds new candidates."""

    name = "fake-round"

    def __init__(self) -> None:
        self.queries: list[str] = []
        self._counter = 0

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list[SearchResult]:
        self.queries.append(query)
        results: list[SearchResult] = []
        for _ in range(min(max_results, 2)):
            self._counter += 1
            results.append(
                SearchResult(
                    title=f"نتیجه‌ی {query} {self._counter}",
                    url=f"https://host{self._counter}.example.com/page/{self._counter}",
                    snippet="منبع آزمایشی جست‌وجوی مکمل.",
                    provider=self.name,
                    metadata={"search_provider": self.name},
                )
            )
        return results


class ExhaustedBudgetSearch(RoundAwareSearch):
    def stats(self) -> dict[str, Any]:
        return {"credits_used": 20, "max_credits": 20}


class FakeExtractor:
    name = "fake-extract"

    def extract(self, html: str, *, url: str | None = None) -> ExtractionResult:
        return ExtractionResult(
            success=True,
            text="متن استخراج‌شده‌ی آزمایشی درباره‌ی موضوع پژوهش و روش یادگیری.",
            title="عنوان منبع پژوهش",
            method="fake",
        )


class FakeFetcher:
    name = "fake-fetch"

    def fetch(self, url: str) -> FetchResult:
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


# -------------------------------------------------------------------- helpers


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "research_sources_per_topic": 5,
    }
    values.update(overrides)
    return Settings(**values)


def _service(db: Session, search: RoundAwareSearch, *, settings: Settings | None = None) -> ResearchService:
    return ResearchService(
        db,
        search_provider=search,
        fetcher=FakeFetcher(),
        extractor=FakeExtractor(),
        llm_provider=MockLLMProvider(_settings()),
        settings=settings or _settings(),
        sleep_between_queries=False,
    )


def _research_workflow(db: Session, cycle_id) -> WorkflowRun:
    workflow = WorkflowRun(
        workflow_type=WorkflowType.RESEARCH.value,
        discovery_cycle_id=cycle_id,
        status=WorkflowStatus.RUNNING.value,
    )
    db.add(workflow)
    db.commit()
    return workflow


def _fresh_topic(db: Session, title: str = "موضوع پژوهش تدریجی") -> Topic:
    """A single approved topic (lighter than the 30-topic approved fixture)."""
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
    db.flush()  # materialise cycle.id before wiring the topic FK
    topic = Topic(
        discovery_cycle_id=cycle.id,
        category_id=category.id,
        title=title,
        normalized_title=normalize(title),
        description=f"توضیح آزمایشی برای {title}.",
        status=TopicStatus.APPROVED.value,
        source_metadata={},
        scores={},
    )
    db.add(topic)
    db.commit()
    return topic


def normalize(title: str) -> str:
    from app.services.topic_processing import normalize_text

    return normalize_text(title)


# ------------------------------------------------------------------- planner


def test_planner_builds_read_only_topic_plan(db: Session, seeded) -> None:
    topic = _fresh_topic(db)
    planner = ResearchPlanner(db, settings=_settings())

    plan = planner.build_topic_plan(topic)

    assert plan["topic_id"] == str(topic.id)
    assert plan["primary_sources"] == 0
    assert plan["youtube_enabled"] is False  # suite forces the key empty
    assert RESEARCH_STAGES[0]["key"] == "gather"
    caps = plan["caps"]
    assert caps["max_supplementary_queries"] == 4  # runtime default
    assert caps["sources_per_topic"] == 5
    assert plan["web_search_queries"] == [topic.title]
    assert plan["cache"]["enabled"] is True


def test_cycle_plan_lists_only_approved_topics(db: Session, seeded) -> None:
    topic = _fresh_topic(db)
    other = _fresh_topic(db, "نامزد تأییدنشده")
    # Move the second topic into the same cycle, then mark it pending.
    other.discovery_cycle_id = topic.discovery_cycle_id
    other.status = TopicStatus.PENDING_APPROVAL.value
    db.commit()

    plan = ResearchPlanner(db, settings=_settings()).build_cycle_plan(topic.discovery_cycle_id)

    assert plan["approved_topics"] == 1
    assert plan["total_topics"] == 2
    assert [row["topic_id"] for row in plan["topics"]] == [str(topic.id)]
    assert len(plan["stages"]) == len(RESEARCH_STAGES)


def test_gap_analysis_on_persisted_run(db: Session, seeded) -> None:
    from app.models.research import ResearchSource

    topic = _fresh_topic(db)
    run = ResearchRun(topic_id=topic.id, status="completed")
    db.add(run)
    db.flush()
    for index in range(1, 3):
        db.add(
            ResearchSource(
                research_run_id=run.id,
                url=f"https://site{index}.example.com/a",
                snippet=None,
                extraction_status="extracted",
                extracted_text="متن کافی برای تحلیل شکاف.",
            )
        )
    db.commit()

    analysis = ResearchPlanner(db, settings=_settings()).analyze_run_gaps(run)

    assert analysis["evidence"]["extracted"] == 2
    assert analysis["evidence"]["distinct_domains"] == 2
    kinds = {gap["kind"] for gap in analysis["gaps"]}
    assert "insufficient_extracted" not in kinds  # 1 extracted >= min 1
    assert "insufficient_domains" in kinds  # 2 < min 3
    assert "insufficient_evidence" in kinds  # 2 < target 5


# -------------------------------------------------------- supplementary round


def test_supplementary_round_runs_and_records_reasons(db: Session, seeded) -> None:
    topic = _fresh_topic(db)
    search = RoundAwareSearch()
    service = _service(db, search)
    workflow = _research_workflow(db, topic.discovery_cycle_id)

    service.research_topic(topic, workflow=workflow)

    # Initial pass searched the title; the supplementary round added the
    # category-narrowed variant with a recorded reason.
    assert len(search.queries) >= 2
    assert search.queries[0] == topic.title
    supplementary_query = search.queries[-1]
    assert supplementary_query != topic.title

    db.refresh(topic)
    run = db.scalar(select(ResearchRun).where(ResearchRun.topic_id == topic.id))
    assert run is not None
    research_meta = run.extra_metadata["research"]
    assert research_meta["gaps"], "a gap must trigger the supplementary round"
    logged = research_meta["supplementary"]["queries"]
    assert logged and logged[0]["query"] == supplementary_query
    assert logged[0]["reason"]  # gap kinds recorded per query
    assert set(research_meta["cache"]) == {"cached", "fresh"}
    assert research_meta["cache"]["cached"] + research_meta["cache"]["fresh"] == run.extra_metadata["sources_total"]


def test_supplementary_respects_runtime_cap(db: Session, seeded) -> None:
    from app.models.catalog import Keyword

    topic = _fresh_topic(db)
    # Two base stems (title + keyword) ⇒ two variants; the cap must limit them.
    keyword = Keyword(
        category_id=topic.category_id,
        keyword="یادگیری ماشین",
        language="fa",
        target_source="duckduckgo",
        is_active=True,
    )
    db.add(keyword)
    topic.original_keyword_id = keyword.id
    db.commit()

    RuntimeSettingsService(db).update_limits({"research_max_supplementary_queries": 1})
    search = RoundAwareSearch()
    service = _service(db, search)
    workflow = _research_workflow(db, topic.discovery_cycle_id)

    service.research_topic(topic, workflow=workflow)

    initial = {topic.title.casefold(), "یادگیری ماشین".casefold()}
    extra = [query for query in search.queries if query.casefold() not in initial]
    assert len(extra) == 1


def test_supplementary_disabled_when_cap_zero(db: Session, seeded) -> None:
    topic = _fresh_topic(db)
    RuntimeSettingsService(db).update_limits({"research_max_supplementary_queries": 0})
    search = RoundAwareSearch()
    service = _service(db, search)
    workflow = _research_workflow(db, topic.discovery_cycle_id)

    service.research_topic(topic, workflow=workflow)

    run = db.scalar(select(ResearchRun).where(ResearchRun.topic_id == topic.id))
    assert run is not None
    supplementary = run.extra_metadata["research"]["supplementary"]
    assert supplementary["skipped_reason"] == "supplementary_disabled"
    assert supplementary["queries"] == []
    assert len(search.queries) == 1  # only the initial title query


def test_no_gaps_skips_supplementary_round(db: Session, seeded) -> None:
    topic = _fresh_topic(db)
    search = RoundAwareSearch()
    # Targets met by the first pass: 1 evidence item, no minimums.
    light = _settings(
        research_sources_per_topic=1,
        research_min_extracted_sources=0,
        research_min_independent_sources=0,
    )
    service = _service(db, search, settings=light)
    workflow = _research_workflow(db, topic.discovery_cycle_id)

    service.research_topic(topic, workflow=workflow)

    run = db.scalar(select(ResearchRun).where(ResearchRun.topic_id == topic.id))
    assert run is not None
    research_meta = run.extra_metadata["research"]
    assert research_meta["gaps"] == []
    assert research_meta["supplementary"]["skipped_reason"] == "no_gaps"


def test_supplementary_honours_search_credit_budget(db: Session, seeded) -> None:
    topic = _fresh_topic(db)
    search = ExhaustedBudgetSearch()
    service = _service(db, search)
    workflow = _research_workflow(db, topic.discovery_cycle_id)

    service.research_topic(topic, workflow=workflow)

    run = db.scalar(select(ResearchRun).where(ResearchRun.topic_id == topic.id))
    assert run is not None
    supplementary = run.extra_metadata["research"]["supplementary"]
    assert supplementary["skipped_reason"] == "search_credit_budget_exhausted"
    assert len(search.queries) == 1


def test_brief_metadata_carries_progressive_provenance(db: Session, seeded) -> None:
    topic = _fresh_topic(db)
    service = _service(db, RoundAwareSearch())
    workflow = _research_workflow(db, topic.discovery_cycle_id)

    result = service.research_topic(topic, workflow=workflow)

    from app.repositories.research import ResearchRepository

    brief = ResearchRepository(db).latest_brief_for_topic(topic.id)
    assert brief is not None
    assert result.status in {"completed", "partial"}
    research_meta = brief.structured_data["research"]
    assert set(research_meta) >= {"cached_sources", "fresh_sources", "gaps", "supplementary_queries"}
    # validation semantics unchanged: a passing brief is still "validated"
    assert brief.validation_status in {"validated", "needs_review"}


# ------------------------------------------------------------------------ API


def test_research_plan_endpoint(db: Session, seeded, client) -> None:
    topic = _fresh_topic(db)
    response = client.get(f"/api/v1/cycles/{topic.discovery_cycle_id}/research/plan")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["approved_topics"] == 1
    assert payload["caps"]["max_supplementary_queries"] >= 0
    assert [stage["key"] for stage in payload["stages"]] == [stage["key"] for stage in RESEARCH_STAGES]
    assert payload["topics"][0]["topic_id"] == str(topic.id)


def test_research_plan_endpoint_unknown_cycle(client) -> None:
    import uuid as uuid_module

    response = client.get(f"/api/v1/cycles/{uuid_module.uuid4()}/research/plan")
    assert response.status_code == 404


def test_research_gaps_endpoint_reports_topic_without_run(db: Session, seeded, client) -> None:
    topic = _fresh_topic(db)
    response = client.post(f"/api/v1/cycles/{topic.discovery_cycle_id}/research/gaps")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["approved_topics"] == 1
    row = payload["topics"][0]
    assert row["has_run"] is False
    assert row["gaps"] == []


def test_research_gaps_endpoint_after_run(db: Session, seeded, client) -> None:
    topic = _fresh_topic(db)
    service = _service(db, RoundAwareSearch())
    workflow = _research_workflow(db, topic.discovery_cycle_id)
    service.research_topic(topic, workflow=workflow)

    response = client.post(f"/api/v1/cycles/{topic.discovery_cycle_id}/research/gaps")
    assert response.status_code == 200, response.text
    row = response.json()["topics"][0]
    assert row["has_run"] is True
    assert row["evidence"]["total_sources"] >= 1
    assert isinstance(row["gaps"], list)
