"""Phase 2: manual and automated sources resolve to one registry row.

The registry is ``input_sources``. These tests cover the three convergence
paths that used to create parallel truths:

* a manual submission and a keyword-search result for the same URL;
* a manual submission and a cycle tool result for the same URL;
* keyword-search results that must be registered without re-entering the
  pending-ingestion queue on the next cycle.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.catalog import Category
from app.models.discovery import DiscoveryCycle, TopicSource
from app.models.enums import DiscoveryCycleStatus, InputMethod, SourceProcessingStatus, SourceType
from app.models.sources import InputSource
from app.providers.search.base import SearchResult
from app.services.cycle_sources import CycleSourceService
from app.services.discovery import DiscoveryService, QueryTerm
from app.services.input_sources import InputSourceService
from app.shared.urls import canonical_dedupe_key, normalize_url


class EmptySearch:
    name = "empty"

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list[SearchResult]:
        return []


def _category(db: Session, slug: str = "ai") -> Category:
    category = db.scalar(select(Category).where(Category.slug == slug))
    assert category is not None
    return category


def _cycle(db: Session, category: Category) -> DiscoveryCycle:
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.RUNNING.value,
        target_ai_count=2,
        target_academic_count=0,
        category_targets={category.slug: 2},
    )
    db.add(cycle)
    db.commit()
    return cycle


def _manual_web(db: Session, category: Category, url: str, *, title: str = "منبع دستی آزمایشی") -> InputSource:
    canonical = normalize_url(url)
    outcome = InputSourceService(db).ingest(
        source_type=SourceType.WEB.value,
        input_method=InputMethod.MANUAL.value,
        category=category,
        dedupe_key=canonical_dedupe_key(SourceType.WEB.value, url=canonical),
        original_url=url,
        canonical_url=canonical,
        title=title,
        description="توضیح منبع دستی برای آزمون رجیستری.",
    )
    return outcome.source


def _search(db: Session, cycle: DiscoveryCycle, category: Category, *, url: str, title: str) -> bool:
    service = DiscoveryService(db, search_provider=EmptySearch(), sleep_between_queries=False)
    created = service._ingest_result(
        cycle=cycle,
        category=category,
        term=QueryTerm(keyword="هوش مصنوعی", language="fa"),
        search_result=SearchResult(
            title=title,
            url=url,
            snippet="خلاصه‌ی نتیجه‌ی جست‌وجو برای آزمون رجیستری.",
            provider="fake",
        ),
        existing_by_normalized={},
    )
    db.commit()
    return created


def test_manual_and_search_result_share_one_registry_row(db: Session, seeded) -> None:
    category = _category(db)
    cycle = _cycle(db, category)
    url = "https://example.com/shared-article?utm_source=newsletter"
    manual = _manual_web(db, category, url)

    assert _search(db, cycle, category, url=url, title="عنوان موضوع مشترک برای آزمون") is True

    dedupe_key = canonical_dedupe_key(SourceType.WEB.value, url=normalize_url(url))
    rows = list(db.scalars(select(InputSource).where(InputSource.dedupe_key == dedupe_key)))
    assert len(rows) == 1
    assert rows[0].id == manual.id
    # The manual submission keeps priority 1; discovery only links to it.
    assert rows[0].input_method == InputMethod.MANUAL.value
    assert rows[0].priority == 1

    topic_source = db.scalar(select(TopicSource))
    assert topic_source is not None
    assert topic_source.input_source_id == manual.id
    assert topic_source.source_metadata["input_source_id"] == str(manual.id)


def test_cycle_tool_result_reuses_manual_registry_row(db: Session, seeded) -> None:
    category = _category(db)
    cycle = _cycle(db, category)
    url = "https://example.com/tool-shared"
    manual = _manual_web(db, category, url)

    created = CycleSourceService(db).ingest_tool_results(
        cycle_id=cycle.id,
        category_id=category.id,
        results=[{"url": url, "title": "منبع ابزار", "snippet": "خلاصه‌ی ابزار"}],
        provider="web",
        limit=5,
    )
    db.commit()

    assert created == 0
    assert db.scalar(select(func.count()).select_from(InputSource)) == 1
    refreshed = db.get(InputSource, manual.id)
    assert refreshed is not None
    assert refreshed.input_method == InputMethod.MANUAL.value
    assert refreshed.discovery["cycle_id"] == str(cycle.id)
    assert refreshed.discovery["tool_origin"] is True


def test_search_result_registers_automated_source_without_reenqueueing(db: Session, seeded) -> None:
    category = _category(db)
    cycle = _cycle(db, category)
    url = "https://example.com/auto-only"

    assert _search(db, cycle, category, url=url, title="عنوان نتیجه‌ی خودکار برای آزمون") is True

    row = db.scalar(select(InputSource))
    assert row is not None
    assert row.input_method == InputMethod.AUTOMATED.value
    assert row.priority == 2
    # Already consumed by this cycle: it must not be promoted again next week.
    assert row.processing_status == SourceProcessingStatus.SUCCESS.value
    assert row.discovery["origin_cycle_id"] == str(cycle.id)
    assert "cycle_id" not in row.discovery
    assert row.discovery["origin"] == "cycle_search"

    topic_source = db.scalar(select(TopicSource))
    assert topic_source is not None
    assert topic_source.input_source_id == row.id


def test_sources_api_lists_and_attaches_registry_rows(client, db: Session, seeded) -> None:
    category = _category(db)
    first = _manual_web(db, category, "https://example.com/api-one", title="منبع اول API")
    second = _manual_web(db, category, "https://example.com/api-two", title="منبع دوم API")
    target_cycle = _cycle(db, category)

    listing = client.get("/api/v1/sources", params={"input_method": "manual"})
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 2

    attach = client.post(
        "/api/v1/sources/attach",
        json={"cycle_id": str(target_cycle.id), "source_ids": [str(first.id), str(second.id)]},
    )
    assert attach.status_code == 200, attach.text
    assert attach.json()["attached"] == 2

    filtered = client.get("/api/v1/sources", params={"cycle_id": str(target_cycle.id)})
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total"] == 2
    assert {item["source_id"] for item in filtered.json()["items"]} == {str(first.id), str(second.id)}
