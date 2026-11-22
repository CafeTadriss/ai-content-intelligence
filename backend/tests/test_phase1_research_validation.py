"""Phase 1: research brief validation status and limitations.

A brief that could not reach the configured independent-source target is
persisted as ``needs_review`` with explicit limitations, never silently
accepted.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.models.enums import WorkflowStatus
from app.models.research import ResearchBrief
from app.models.workflow import WorkflowRun
from app.providers.llm.mock import MockLLMProvider
from app.providers.search.base import SearchResult
from app.schemas.research import ResearchBriefRead
from app.services.research import ResearchService


class MultiDomainSearchProvider:
    """Search results spread over distinct hostnames (independent sources)."""

    name = "multi-domain"

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list[SearchResult]:
        snippet = (
            "منبع آزمایشی درباره‌ی این موضوع توضیح می‌دهد که یک تمرین کوچک، معیار روشن و "
            "بازبینی منظم می‌تواند نتیجه را قابل اندازه‌گیری کند."
        )
        return [
            SearchResult(
                title=f"منبع {index} برای {query}",
                url=f"https://source{index}.example.org/article-{index}",
                snippet=snippet,
                provider=self.name,
                metadata={"index": index},
            )
            for index in range(1, 4)
        ]


def _brief_payload() -> dict:
    now = datetime.now(UTC)
    return {
        "id": uuid.uuid4(),
        "topic_id": uuid.uuid4(),
        "topic_title": "عنوان",
        "category_slug": "ai",
        "research_run_id": uuid.uuid4(),
        "version": 1,
        "summary": "خلاصه",
        "why_matters": None,
        "key_facts": [],
        "claims": [],
        "evidence": [],
        "examples": [],
        "statistics": [],
        "audience_questions": [],
        "content_angle": None,
        "course_reference": None,
        "sources": [],
        "structured_data": {},
        "created_at": now,
        "updated_at": now,
    }


def test_brief_read_schema_defaults_to_unvalidated() -> None:
    payload = ResearchBriefRead.model_validate(_brief_payload())
    assert payload.validation_status == "unvalidated"
    assert payload.limitations == []


def test_brief_read_schema_carries_review_state() -> None:
    data = _brief_payload() | {
        "validation_status": "needs_review",
        "limitations": ["Only 1 independent source domain(s) were available; the target is 3."],
    }
    payload = ResearchBriefRead.model_validate(data)
    assert payload.validation_status == "needs_review"
    assert payload.limitations and "independent source" in payload.limitations[0]


def test_research_progress_exposes_validation_fields(client, db, approved_cycle) -> None:
    cycle_id = approved_cycle.cycle.id
    response = client.get(f"/api/v1/cycles/{cycle_id}/research")
    assert response.status_code == 200
    body = response.json()
    assert body["topics"], "approved topics must be present in progress"
    for topic in body["topics"]:
        assert "validation_status" in topic
        assert "limitations" in topic


# ------------------------------------------------------- real research flow


def _workflow(db, cycle_id) -> WorkflowRun:
    run = WorkflowRun(
        workflow_type="research",
        discovery_cycle_id=cycle_id,
        status=WorkflowStatus.RUNNING.value,
        progress=0,
        extra_metadata={"fixture": True},
    )
    db.add(run)
    db.commit()
    return run


def _run_research(db, topic, cycle_id, search_provider, fake_fetcher, fake_extractor):
    service = ResearchService(
        db,
        search_provider=search_provider,
        fetcher=fake_fetcher,
        extractor=fake_extractor,
        llm_provider=MockLLMProvider(),
        sleep_between_queries=False,
    )
    result = service.research_topic(topic, workflow=_workflow(db, cycle_id), force=True)
    assert result.status in {"completed", "partial"}
    return db.scalars(
        select(ResearchBrief)
        .where(ResearchBrief.topic_id == topic.id)
        .order_by(ResearchBrief.version.desc())
    ).first()


def test_single_domain_brief_is_flagged_needs_review(
    db, approved_cycle, fake_search, fake_fetcher, fake_extractor
) -> None:
    topic = approved_cycle.approved[0]
    # FakeSearchProvider serves every result from example.com: one domain only.
    brief = _run_research(db, topic, approved_cycle.cycle.id, fake_search, fake_fetcher, fake_extractor)
    assert brief is not None
    assert brief.validation_status == "needs_review"
    assert any("independent source" in limitation for limitation in brief.limitations)


def test_multi_domain_brief_is_validated(db, approved_cycle, fake_fetcher, fake_extractor) -> None:
    topic = approved_cycle.approved[0]
    brief = _run_research(
        db,
        topic,
        approved_cycle.cycle.id,
        MultiDomainSearchProvider(),
        fake_fetcher,
        fake_extractor,
    )
    assert brief is not None
    assert brief.validation_status == "validated", brief.limitations
    assert brief.limitations == []
