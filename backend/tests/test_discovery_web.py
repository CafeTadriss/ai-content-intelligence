"""Web-search discovery tests: domains, canonical dedupe and enrichment."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ProviderError
from app.models.catalog import Category, Keyword
from app.models.sources import InputSource
from app.providers.fetch.safe_http import FetchError
from app.providers.search.base import SearchResult
from app.schemas.source_discovery import DiscoverySettingsUpdate
from app.services.discovery_settings import DiscoverySettingsService
from app.services.source_discovery import SourceDiscoveryService
from tests.discovery_fakes import (
    FakeDiscoveryFetcher,
    FakeDiscoverySearchProvider,
    FakeFeedReader,
    FakeWebMetadataExtractor,
)


def _category(db: Session, keywords: tuple[str, ...] = ("alpha", "beta", "gamma")) -> Category:
    category = Category(name="Web Tests", slug="web-tests", is_active=True)
    db.add(category)
    db.flush()
    for keyword in keywords:
        db.add(
            Keyword(
                category_id=category.id,
                keyword=keyword,
                language="en",
                target_source="duckduckgo",
                is_active=True,
            )
        )
    db.commit()
    return category


def _service(
    db: Session,
    provider: FakeDiscoverySearchProvider,
    *,
    fetcher: FakeDiscoveryFetcher | None = None,
    web_metadata: FakeWebMetadataExtractor | None = None,
    **overrides: object,
) -> SourceDiscoveryService:
    values: dict[str, object] = {
        "environment": "test",
        "youtube_api_key": None,
        "web_discovery_max_queries_per_run": 10,
        "web_discovery_enrich_limit": 0,
    }
    values.update(overrides)
    return SourceDiscoveryService(
        db,
        settings=Settings(**values),
        youtube=None,
        search=provider,
        feed_reader=FakeFeedReader(),
        fetcher=fetcher or FakeDiscoveryFetcher(),
        web_metadata=web_metadata or FakeWebMetadataExtractor(),
    )


def _run(service: SourceDiscoveryService, category: Category):
    run = service.create_run(category_ids=[category.id], sources=["web_search"], trigger="manual")
    return service.execute(run.id)


def _sources(db: Session) -> list[InputSource]:
    return list(db.scalars(select(InputSource).order_by(InputSource.created_at, InputSource.dedupe_key)))


def _result(url: str, title: str = "Result", snippet: str = "Snippet for the result in English.") -> SearchResult:
    return SearchResult(title=title, url=url, snippet=snippet, provider="fake")


def test_domains_are_applied_round_robin_with_site_restrictions(db: Session) -> None:
    category = _category(db)
    DiscoverySettingsService(db).update(
        category,
        DiscoverySettingsUpdate(domains=["example.com", "news.example.org"]),
    )
    provider = FakeDiscoverySearchProvider(
        results={
            "alpha site:example.com": [_result("https://example.com/a", "A")],
            "beta site:news.example.org": [_result("https://news.example.org/b", "B")],
            "gamma site:example.com": [_result("https://example.com/c", "C")],
        }
    )
    service = _service(db, provider)

    result = _run(service, category)

    assert result.status == "completed"
    assert [call["query"] for call in provider.calls] == [
        "alpha site:example.com",
        "beta site:news.example.org",
        "gamma site:example.com",
    ]
    assert [call["language"] for call in provider.calls] == ["en", "en", "en"]
    assert [call["max_results"] for call in provider.calls] == [20, 20, 20]

    rows = _sources(db)
    assert len(rows) == 3
    assert {row.raw_metadata["search_domain"] for row in rows} == {"example.com", "news.example.org"}
    assert {row.discovery["search_domain"] for row in rows} == {"example.com", "news.example.org"}
    assert {row.discovery["discovery_method"] for row in rows} == {"web_search"}


def test_canonical_dedupe_across_keywords_and_tracking_parameters(db: Session) -> None:
    category = _category(db, ("alpha", "beta"))
    provider = FakeDiscoverySearchProvider(
        results={
            "alpha": [_result("https://example.com/a?utm_source=feed", "First")],
            "beta": [
                _result("https://EXAMPLE.com/a#section", "Duplicate"),
                _result("https://example.com/b", "Second"),
            ],
        }
    )
    service = _service(db, provider)

    result = _run(service, category)

    assert result.status == "completed"
    assert result.stats["web_search"] == {
        "found": 3,
        "created": 2,
        "duplicates": 1,
        "failed": 0,
    }
    rows = _sources(db)
    assert len(rows) == 2
    assert {row.dedupe_key for row in rows} == {
        "web:https://example.com/a",
        "web:https://example.com/b",
    }
    first = next(row for row in rows if row.dedupe_key == "web:https://example.com/a")
    assert first.original_url == "https://example.com/a?utm_source=feed"
    assert first.canonical_url == "https://example.com/a"
    assert first.discovery["matched_keywords"] == ["alpha"]
    assert first.raw_metadata["snippet"] == "Snippet for the result in English."

    rerun = _run(service, category)
    assert rerun.stats["web_search"] == {
        "found": 3,
        "created": 0,
        "duplicates": 3,
        "failed": 0,
    }
    assert len(_sources(db)) == 2


def test_enrichment_is_capped_per_run(db: Session) -> None:
    category = _category(db, ("alpha", "beta"))
    provider = FakeDiscoverySearchProvider(
        results={
            "alpha": [_result("https://example.com/one", "Plain one")],
            "beta": [_result("https://example.com/two", "Plain two")],
        }
    )
    fetcher = FakeDiscoveryFetcher(
        pages={
            "https://example.com/one": "<html><head><title>One</title></head><body>One</body></html>",
        }
    )
    service = _service(
        db,
        provider,
        fetcher=fetcher,
        web_metadata=FakeWebMetadataExtractor(),
        web_discovery_enrich_limit=1,
    )

    result = _run(service, category)

    assert len(fetcher.calls) == 1
    assert fetcher.calls[0]["url"] == "https://example.com/one"
    assert result.stats["enrichment_used"] == 1
    assert result.stats["enrichment_failed"] == 0

    rows = _sources(db)
    enriched = next(row for row in rows if row.dedupe_key == "web:https://example.com/one")
    plain = next(row for row in rows if row.dedupe_key == "web:https://example.com/two")
    assert enriched.title == "Plain one"
    assert enriched.description == "Enriched description in English."
    assert enriched.author == "Enriched Author"
    assert enriched.publisher == "Enriched Publisher"
    assert enriched.thumbnail_url == "https://cdn.example.com/image.jpg"
    assert enriched.raw_metadata["enrichment"] is not None
    assert plain.title == "Plain two"
    assert plain.raw_metadata["enrichment"] is None


def test_enrichment_failure_does_not_block_ingestion(db: Session) -> None:
    category = _category(db, ("alpha", "beta"))
    provider = FakeDiscoverySearchProvider(
        results={
            "alpha": [_result("https://example.com/one", "Plain one")],
            "beta": [_result("https://example.com/two", "Plain two")],
        }
    )
    fetcher = FakeDiscoveryFetcher(error=FetchError("blocked"))
    service = _service(
        db,
        provider,
        fetcher=fetcher,
        web_discovery_enrich_limit=2,
    )

    result = _run(service, category)

    assert result.status == "completed"
    assert result.stats["enrichment_used"] == 0
    assert result.stats["enrichment_failed"] == 2
    rows = _sources(db)
    assert len(rows) == 2
    assert all(row.raw_metadata["enrichment"] is None for row in rows)


def test_enrichment_budget_is_consumed_per_attempt(db: Session) -> None:
    category = _category(db, ("alpha",))
    provider = FakeDiscoverySearchProvider(
        results={
            "alpha": [
                _result("https://example.com/one", "One"),
                _result("https://example.com/two", "Two"),
                _result("https://example.com/three", "Three"),
                _result("https://example.com/four", "Four"),
            ]
        }
    )
    fetcher = FakeDiscoveryFetcher(error=FetchError("blocked"))
    service = _service(
        db,
        provider,
        fetcher=fetcher,
        web_discovery_enrich_limit=2,
    )

    result = _run(service, category)

    # Two attempts consume the whole budget even though both fail; the
    # remaining results are persisted without any further fetch.
    assert len(fetcher.calls) == 2
    assert result.status == "completed"
    assert result.stats["enrichment_used"] == 0
    assert result.stats["enrichment_failed"] == 2
    assert len(_sources(db)) == 4


def test_search_failure_is_isolated_per_keyword(db: Session) -> None:
    category = _category(db, ("alpha", "beta"))
    provider = FakeDiscoverySearchProvider(
        results={"beta": [_result("https://example.com/ok", "OK")]},
        errors={"alpha": ProviderError("Search is unavailable", code="search_unavailable")},
    )
    service = _service(db, provider)

    result = _run(service, category)

    assert [call["query"] for call in provider.calls] == ["alpha", "beta"]
    assert result.status == "partial"
    assert [error["code"] for error in result.errors] == ["search_failed"]
    assert result.errors[0]["retryable"] is True
    assert len(_sources(db)) == 1


def test_all_search_failures_mark_the_run_failed(db: Session) -> None:
    category = _category(db, ("alpha", "beta"))
    provider = FakeDiscoverySearchProvider(
        errors={
            "alpha": ProviderError("Search is unavailable", code="search_unavailable"),
            "beta": ProviderError("Search is unavailable", code="search_unavailable"),
        }
    )
    service = _service(db, provider)

    result = _run(service, category)

    assert result.status == "failed"
    assert len(result.errors) == 2
    assert _sources(db) == []


def test_non_http_results_are_dropped(db: Session) -> None:
    category = _category(db, ("alpha",))
    provider = FakeDiscoverySearchProvider(
        results={
            "alpha": [
                _result("ftp://example.com/file"),
                _result("javascript:alert(1)"),
                _result("mailto:someone@example.com"),
                _result("https://example.com/valid"),
            ]
        }
    )
    service = _service(db, provider)

    result = _run(service, category)

    assert result.stats["web_search"] == {
        "found": 1,
        "created": 1,
        "duplicates": 0,
        "failed": 0,
    }
    rows = _sources(db)
    assert [row.original_url for row in rows] == ["https://example.com/valid"]


def test_malformed_urls_are_skipped_without_failing_the_source(db: Session) -> None:
    category = _category(db, ("alpha",))
    provider = FakeDiscoverySearchProvider(
        results={
            "alpha": [
                _result("http://[::1"),
                _result("https://example.com/valid"),
            ]
        }
    )
    service = _service(db, provider)

    result = _run(service, category)

    assert result.status == "completed"
    assert result.errors == []
    assert result.stats["web_search"] == {
        "found": 1,
        "created": 1,
        "duplicates": 0,
        "failed": 0,
    }
    assert [row.original_url for row in _sources(db)] == ["https://example.com/valid"]


def test_discovery_never_extracts_full_article_text(db: Session) -> None:
    category = _category(db, ("alpha",))
    provider = FakeDiscoverySearchProvider(
        results={"alpha": [_result("https://example.com/article", "Article")]},
    )
    fetcher = FakeDiscoveryFetcher(
        pages={"https://example.com/article": "<html><body><p>Full article body</p></body></html>"}
    )
    service = _service(
        db,
        provider,
        fetcher=fetcher,
        web_discovery_enrich_limit=1,
    )

    result = _run(service, category)

    assert result.status == "completed"
    rows = _sources(db)
    assert len(rows) == 1
    row = rows[0]
    assert row.raw_content == {
        "text": None,
        "content_available": False,
        "extraction_method": None,
    }
    assert row.raw_metadata["snippet"] == "Snippet for the result in English."
    assert row.description == "Enriched description in English."


def test_existing_urls_skip_enrichment_on_rerun(db: Session) -> None:
    category = _category(db, ("alpha",))
    provider = FakeDiscoverySearchProvider(
        results={"alpha": [_result("https://example.com/reuse", "Reuse")]},
    )
    fetcher = FakeDiscoveryFetcher()
    service = _service(
        db,
        provider,
        fetcher=fetcher,
        web_discovery_enrich_limit=1,
    )

    first = _run(service, category)
    assert first.stats["web_search"]["created"] == 1
    assert len(fetcher.calls) == 1

    second = _run(service, category)

    assert second.stats["web_search"] == {
        "found": 1,
        "created": 0,
        "duplicates": 1,
        "failed": 0,
    }
    assert len(fetcher.calls) == 1
    assert len(_sources(db)) == 1
