"""YouTube Latest/Popular discovery tests using an offline provider double."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ProviderError
from app.models.catalog import Category, Keyword
from app.models.sources import InputSource
from app.providers.youtube.base import YouTubeChannel
from app.services.source_discovery import SourceDiscoveryService
from tests.discovery_fakes import (
    FakeDiscoveryFetcher,
    FakeDiscoverySearchProvider,
    FakeFeedReader,
    FakeWebMetadataExtractor,
    FakeYouTubeDiscoveryProvider,
    make_video,
)


def _category(db: Session, keywords: tuple[str, ...] = ("alpha", "beta")) -> Category:
    category = Category(name="YouTube Tests", slug="yt-tests", is_active=True)
    db.add(category)
    db.flush()
    for keyword in keywords:
        db.add(
            Keyword(
                category_id=category.id,
                keyword=keyword,
                language="en",
                target_source="youtube",
                is_active=True,
            )
        )
    db.commit()
    return category


def _service(
    db: Session,
    provider: FakeYouTubeDiscoveryProvider | None = None,
    **overrides: object,
) -> SourceDiscoveryService:
    values: dict[str, object] = {
        "environment": "test",
        "youtube_api_key": None,
        "youtube_daily_quota_units": 10_000,
        "youtube_max_search_calls_per_run": 5,
        "web_discovery_enrich_limit": 0,
        "web_discovery_max_queries_per_run": 0,
    }
    values.update(overrides)
    return SourceDiscoveryService(
        db,
        settings=Settings(**values),
        youtube=provider,
        search=FakeDiscoverySearchProvider(),
        feed_reader=FakeFeedReader(),
        fetcher=FakeDiscoveryFetcher(),
        web_metadata=FakeWebMetadataExtractor(),
    )


def _run(service: SourceDiscoveryService, category: Category, sources: list[str]):
    run = service.create_run(category_ids=[category.id], sources=sources, trigger="manual")
    return service.execute(run.id)


def _sources(db: Session) -> list[InputSource]:
    return list(db.scalars(select(InputSource).order_by(InputSource.dedupe_key)))


def test_latest_searches_by_date_and_persists_video_metadata(db: Session) -> None:
    category = _category(db)
    now = datetime.now(UTC)
    provider = FakeYouTubeDiscoveryProvider(
        searches={
            ("alpha", "date"): ["v1", "v2"],
            ("beta", "date"): ["v2", "v3"],
        },
        videos={
            "v1": make_video("v1", published_at=now - timedelta(days=1)),
            "v2": make_video("v2", published_at=now - timedelta(days=2)),
            "v3": make_video("v3", published_at=now - timedelta(days=3)),
        },
        channels={
            "channel-1": YouTubeChannel(
                channel_id="channel-1",
                title="Channel One",
                custom_url="@channel-one",
                subscriber_count=1234,
            )
        },
    )
    service = _service(db, provider)

    result = _run(service, category, ["youtube_latest"])

    assert result.status == "completed"
    assert len(provider.search_calls) == 2
    for call in provider.search_calls:
        assert call["order"] == "date"
        assert call["max_results"] == 20
        assert call["relevance_language"] == "en"
        assert call["published_after"] is not None
        expected = datetime.now(UTC) - timedelta(days=30)
        assert abs((call["published_after"] - expected).total_seconds()) < 120

    assert result.stats["youtube_latest"] == {
        "found": 3,
        "created": 3,
        "duplicates": 0,
        "failed": 0,
    }
    # Two searches (100 each) plus videos.list and channels.list (1 each).
    assert result.stats["quota_units_estimated"] == 202

    rows = _sources(db)
    assert len(rows) == 3
    assert {row.dedupe_key for row in rows} == {"youtube:v1", "youtube:v2", "youtube:v3"}

    v2 = next(row for row in rows if row.dedupe_key == "youtube:v2")
    assert v2.source_type == "youtube"
    assert v2.input_method == "automated"
    assert v2.priority == 2
    assert v2.processing_status == "pending"
    assert v2.discovery["discovery_method"] == "latest"
    assert v2.discovery["discovery_methods"] == ["latest"]
    assert v2.discovery["discovery_run_id"] == result.label
    assert v2.discovery["matched_keywords"] == ["alpha", "beta"]
    assert v2.raw_metadata["video_id"] == "v2"
    assert v2.raw_metadata["metadata_source"] == "youtube_data_api"
    assert v2.raw_metadata["channel"]["title"] == "Channel One"
    assert v2.raw_metadata["channel"]["subscriber_count"] == 1234
    assert v2.raw_content["content_available"] is True
    assert v2.raw_content["extraction_method"] == "youtube_metadata"


def test_same_video_from_two_keywords_keeps_all_keywords(db: Session) -> None:
    category = _category(db)
    provider = FakeYouTubeDiscoveryProvider(
        searches={("alpha", "date"): ["v1"], ("beta", "date"): ["v1"]},
        videos={"v1": make_video("v1")},
        channels={},
    )
    service = _service(db, provider)

    result = _run(service, category, ["youtube_latest"])

    rows = _sources(db)
    assert len(rows) == 1
    assert rows[0].discovery["matched_keywords"] == ["alpha", "beta"]
    assert result.stats["youtube_latest"] == {
        "found": 1,
        "created": 1,
        "duplicates": 0,
        "failed": 0,
    }


def test_latest_and_popular_overlap_merges_discovery_methods(db: Session) -> None:
    category = _category(db, ("alpha",))
    now = datetime.now(UTC)
    provider = FakeYouTubeDiscoveryProvider(
        searches={
            ("alpha", "date"): ["v1"],
            ("alpha", "viewCount"): ["v1", "v2"],
        },
        videos={
            "v1": make_video("v1", published_at=now - timedelta(days=1)),
            "v2": make_video("v2", published_at=now - timedelta(days=2)),
        },
        channels={},
    )
    service = _service(db, provider)

    result = _run(service, category, ["youtube_latest", "youtube_popular"])

    assert result.status == "completed"
    rows = _sources(db)
    assert len(rows) == 2

    v1 = next(row for row in rows if row.dedupe_key == "youtube:v1")
    assert v1.discovery["discovery_method"] == "latest"
    assert v1.discovery["discovery_methods"] == ["latest", "popular"]

    v2 = next(row for row in rows if row.dedupe_key == "youtube:v2")
    assert v2.discovery["discovery_method"] == "popular"
    assert v2.discovery["discovery_methods"] == ["popular"]

    assert result.stats["youtube_latest"] == {
        "found": 1,
        "created": 1,
        "duplicates": 0,
        "failed": 0,
    }
    assert result.stats["youtube_popular"] == {
        "found": 2,
        "created": 1,
        "duplicates": 1,
        "failed": 0,
    }


def test_missing_video_metadata_is_isolated(db: Session) -> None:
    category = _category(db, ("alpha",))
    provider = FakeYouTubeDiscoveryProvider(
        searches={("alpha", "date"): ["v1", "gone"]},
        videos={"v1": make_video("v1")},
        channels={},
    )
    service = _service(db, provider)

    result = _run(service, category, ["youtube_latest"])

    assert result.status == "partial"
    assert result.stats["youtube_latest"] == {
        "found": 2,
        "created": 1,
        "duplicates": 0,
        "failed": 1,
    }
    errors = [error for error in result.errors if error["code"] == "youtube_video_unavailable"]
    assert len(errors) == 1
    assert errors[0]["retryable"] is False
    assert len(_sources(db)) == 1


def test_quota_budget_stops_before_the_next_search(db: Session) -> None:
    category = _category(db)
    provider = FakeYouTubeDiscoveryProvider(
        searches={("alpha", "date"): ["v1"], ("beta", "date"): ["v2"]},
        videos={"v1": make_video("v1"), "v2": make_video("v2")},
        channels={},
    )
    service = _service(db, provider, youtube_daily_quota_units=100)

    result = _run(service, category, ["youtube_latest"])

    assert provider.search_calls[0]["query"] == "alpha"
    assert len(provider.search_calls) == 1
    assert result.stats["quota_units_estimated"] == 102
    assert any(error["code"] == "quota_exceeded" for error in result.errors)
    assert result.status == "partial"


def test_provider_quota_error_is_fatal_for_the_source(db: Session) -> None:
    category = _category(db)
    provider = FakeYouTubeDiscoveryProvider(
        searches={("alpha", "date"): ["v1"], ("beta", "date"): ["v2"]},
        videos={"v1": make_video("v1"), "v2": make_video("v2")},
        search_errors={"alpha": ProviderError("Quota exhausted", code="youtube_quota_exceeded")},
    )
    service = _service(db, provider)

    result = _run(service, category, ["youtube_latest"])

    assert len(provider.search_calls) == 1
    assert result.status == "failed"
    assert any(error["code"] == "youtube_quota_exceeded" for error in result.errors)
    assert _sources(db) == []


def test_search_call_cap_limits_keywords(db: Session) -> None:
    category = _category(db)
    provider = FakeYouTubeDiscoveryProvider(
        searches={("alpha", "date"): ["v1"], ("beta", "date"): ["v2"]},
        videos={"v1": make_video("v1"), "v2": make_video("v2")},
        channels={},
    )
    service = _service(db, provider, youtube_max_search_calls_per_run=1)

    result = _run(service, category, ["youtube_latest"])

    assert [call["query"] for call in provider.search_calls] == ["alpha"]
    assert result.stats["youtube_latest"] == {
        "found": 1,
        "created": 1,
        "duplicates": 0,
        "failed": 0,
    }


def test_missing_api_key_records_a_non_retryable_error(db: Session) -> None:
    category = _category(db, ("alpha",))
    service = _service(db, None)

    result = _run(service, category, ["youtube_latest"])

    # Nothing was produced and the error is not merely informational.
    assert result.status == "failed"
    assert result.stats["youtube_latest"]["found"] == 0
    assert [error["code"] for error in result.errors] == ["youtube_not_configured"]
    assert result.errors[0]["retryable"] is False
    assert _sources(db) == []


def test_missing_youtube_keywords_marks_the_run_failed(db: Session) -> None:
    category = _category(db, ())
    service = _service(db, FakeYouTubeDiscoveryProvider())

    result = _run(service, category, ["youtube_latest"])

    assert result.status == "failed"
    assert [error["code"] for error in result.errors] == ["no_keywords"]
    assert result.errors[0]["retryable"] is False
    assert _sources(db) == []


def test_popular_applies_the_lookback_window_locally(db: Session) -> None:
    category = _category(db, ("alpha",))
    now = datetime.now(UTC)
    provider = FakeYouTubeDiscoveryProvider(
        searches={("alpha", "viewCount"): ["old", "new"]},
        videos={
            "old": make_video("old", published_at=now - timedelta(days=40)),
            "new": make_video("new", published_at=now - timedelta(days=5)),
        },
        channels={},
    )
    service = _service(db, provider)

    result = _run(service, category, ["youtube_popular"])

    assert result.status == "completed"
    assert provider.search_calls[0]["order"] == "viewCount"
    assert provider.search_calls[0]["published_after"] is None
    assert result.stats["youtube_popular"] == {
        "found": 2,
        "created": 1,
        "duplicates": 0,
        "failed": 0,
    }
    rows = _sources(db)
    assert [row.dedupe_key for row in rows] == ["youtube:new"]
    assert rows[0].discovery["discovery_method"] == "popular"


def test_cross_run_duplicate_keeps_the_original_run_label(db: Session) -> None:
    category = _category(db, ("alpha",))
    provider = FakeYouTubeDiscoveryProvider(
        searches={("alpha", "date"): ["v1"]},
        videos={"v1": make_video("v1")},
        channels={},
    )
    service = _service(db, provider)

    first = _run(service, category, ["youtube_latest"])
    second = _run(service, category, ["youtube_latest"])

    assert first.label != second.label
    assert second.stats["youtube_latest"] == {
        "found": 1,
        "created": 0,
        "duplicates": 1,
        "failed": 0,
    }
    rows = _sources(db)
    assert len(rows) == 1
    assert rows[0].discovery["discovery_run_id"] == first.label
