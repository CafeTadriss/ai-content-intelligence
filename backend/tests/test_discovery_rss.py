"""RSS/Atom reader and RSS discovery tests (offline fixtures only)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.catalog import Category
from app.models.sources import InputSource, RssFeed
from app.providers.fetch.safe_http import FetchError
from app.providers.rss.base import FeedFetch
from app.providers.rss.reader import HttpFeedReader
from app.services.input_sources import InputSourceService
from app.services.source_discovery import SourceDiscoveryService
from tests.discovery_fakes import (
    FakeDiscoveryFetcher,
    FakeDiscoverySearchProvider,
    FakeFeedReader,
    FakeWebMetadataExtractor,
    make_item,
)

RSS_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
  <channel>
    <title>Example Feed</title>
    <link>https://example.com</link>
    <description>Example feed description</description>
    <item>
      <title>First item</title>
      <link>https://example.com/first</link>
      <guid>item-1</guid>
      <description>First summary in English.</description>
      <author>author@example.com (First Author)</author>
      <pubDate>Sun, 01 Nov 2026 10:00:00 GMT</pubDate>
      <media:thumbnail url="https://cdn.example.com/one.jpg" />
    </item>
    <item>
      <title>Second item</title>
      <link>https://example.com/second</link>
      <guid>item-2</guid>
      <description>Second summary in English.</description>
      <pubDate>Mon, 02 Nov 2026 10:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""

ATOM_FIXTURE = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Atom Feed</title>
  <id>urn:feed:1</id>
  <updated>2026-11-02T10:00:00Z</updated>
  <entry>
    <title>Atom entry</title>
    <id>urn:item:1</id>
    <link href="https://example.com/atom-1" />
    <summary>Atom summary in English.</summary>
    <updated>2026-11-03T09:30:00Z</updated>
  </entry>
</feed>
"""

LINK_ONLY_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Link Only Feed</title>
    <link>https://example.com</link>
    <description>Feed without item ids</description>
    <item>
      <title>Link only item</title>
      <link>https://example.com/link-only?utm_source=feed#section</link>
      <description>Summary without a guid in English.</description>
    </item>
  </channel>
</rss>
"""


def _category(db: Session) -> Category:
    category = Category(name="RSS Tests", slug="rss-tests", is_active=True)
    db.add(category)
    db.commit()
    return category


def _feed(db: Session, category: Category, url: str, **overrides: object) -> RssFeed:
    values: dict[str, object] = {
        "source_name": "Example Feed",
        "enabled": True,
        "check_interval_minutes": 1440,
        "max_items": 20,
    }
    values.update(overrides)
    feed = RssFeed(category_id=category.id, feed_url=url, **values)
    db.add(feed)
    db.commit()
    db.refresh(feed)
    return feed


def _service(db: Session, reader: FakeFeedReader, **overrides: object) -> SourceDiscoveryService:
    values: dict[str, object] = {
        "environment": "test",
        "youtube_api_key": None,
        "web_discovery_enrich_limit": 0,
    }
    values.update(overrides)
    return SourceDiscoveryService(
        db,
        settings=Settings(**values),
        youtube=None,
        search=FakeDiscoverySearchProvider(),
        feed_reader=reader,
        fetcher=FakeDiscoveryFetcher(),
        web_metadata=FakeWebMetadataExtractor(),
    )


def _run(service: SourceDiscoveryService, category: Category, trigger: str = "manual"):
    run = service.create_run(category_ids=[category.id], sources=["rss"], trigger=trigger)
    return service.execute(run.id)


def _sources(db: Session) -> list[InputSource]:
    return list(db.scalars(select(InputSource).order_by(InputSource.dedupe_key)))


# -- reader ---------------------------------------------------------------


def test_http_feed_reader_parses_rss_and_preserves_order() -> None:
    url = "https://example.com/feed.xml"
    fetcher = FakeDiscoveryFetcher(pages={url: RSS_FIXTURE})
    reader = HttpFeedReader(fetcher=fetcher)

    result = reader.fetch(url)

    assert result.error is None
    assert result.status_code == 200
    assert [item.item_id for item in result.items] == ["item-2", "item-1"]

    newest, oldest = result.items
    assert newest.title == "Second item"
    assert newest.link == "https://example.com/second"
    assert newest.summary == "Second summary in English."
    assert newest.published_at == datetime(2026, 11, 2, 10, tzinfo=UTC)
    assert oldest.author is not None
    assert "First Author" in oldest.author
    assert oldest.thumbnail_url == "https://cdn.example.com/one.jpg"

    call = fetcher.calls[0]
    assert call["url"] == url
    assert call["extra_headers"] == {}
    assert "application/rss+xml" in call["allowed_content_types"]


def test_http_feed_reader_keeps_a_link_without_using_it_as_item_id() -> None:
    url = "https://example.com/link-only.xml"
    fetcher = FakeDiscoveryFetcher(pages={url: LINK_ONLY_FIXTURE})
    reader = HttpFeedReader(fetcher=fetcher)

    result = reader.fetch(url)

    assert result.error is None
    assert len(result.items) == 1
    item = result.items[0]
    assert item.item_id is None
    assert item.link == "https://example.com/link-only?utm_source=feed#section"


def test_http_feed_reader_parses_atom() -> None:
    url = "https://example.com/atom.xml"
    fetcher = FakeDiscoveryFetcher(pages={url: ATOM_FIXTURE})
    reader = HttpFeedReader(fetcher=fetcher)

    result = reader.fetch(url)

    assert result.error is None
    assert len(result.items) == 1
    item = result.items[0]
    assert item.item_id == "urn:item:1"
    assert item.title == "Atom entry"
    assert item.link == "https://example.com/atom-1"
    assert item.summary == "Atom summary in English."
    assert item.published_at == datetime(2026, 11, 3, 9, 30, tzinfo=UTC)


def test_http_feed_reader_sends_conditional_headers_and_keeps_prior_tags() -> None:
    url = "https://example.com/feed.xml"
    fetcher = FakeDiscoveryFetcher(
        status_code=304,
        metadata={
            "etag": 'W/"response"',
            "last_modified": "Mon, 02 Nov 2026 10:00:00 GMT",
        },
    )
    reader = HttpFeedReader(fetcher=fetcher)

    result = reader.fetch(
        url,
        etag='W/"prior"',
        last_modified="Sun, 01 Nov 2026 10:00:00 GMT",
    )

    assert result.not_modified is True
    assert result.status_code == 304
    assert result.items == []
    assert result.etag == 'W/"prior"'
    assert result.last_modified == "Sun, 01 Nov 2026 10:00:00 GMT"
    assert fetcher.calls[0]["extra_headers"] == {
        "If-None-Match": 'W/"prior"',
        "If-Modified-Since": "Sun, 01 Nov 2026 10:00:00 GMT",
    }

    fallback = reader.fetch(url)
    assert fallback.etag == 'W/"response"'
    assert fallback.last_modified == "Mon, 02 Nov 2026 10:00:00 GMT"


def test_http_feed_reader_reports_fetch_and_parse_errors() -> None:
    url = "https://example.com/broken.xml"

    fetch_failure = HttpFeedReader(fetcher=FakeDiscoveryFetcher(error=FetchError("blocked")))
    assert fetch_failure.fetch(url).error is not None
    assert fetch_failure.fetch(url).error.startswith("fetch_failed")

    parse_failure = HttpFeedReader(fetcher=FakeDiscoveryFetcher(pages={url: "this is not a feed"}))
    parsed = parse_failure.fetch(url)
    assert parsed.error is not None
    assert parsed.error.startswith("feed_parse_error")


# -- service --------------------------------------------------------------


def test_rss_run_persists_items_and_updates_feed_state(db: Session) -> None:
    category = _category(db)
    feed = _feed(db, category, "https://example.com/feed.xml")
    reader = FakeFeedReader(
        {
            feed.feed_url: FeedFetch(
                url=feed.feed_url,
                status_code=200,
                etag='W/"v2"',
                last_modified="Mon, 02 Nov 2026 10:00:00 GMT",
                items=[
                    make_item(
                        "item-1",
                        title="Feed item",
                        link="https://example.com/item-1",
                        summary="Feed summary in English.",
                        author="Feed Author",
                        published_at=datetime(2026, 11, 2, 8, tzinfo=UTC),
                    )
                ],
            )
        }
    )
    service = _service(db, reader)

    result = _run(service, category)

    assert result.status == "completed"
    assert result.stats["rss"] == {"found": 1, "created": 1, "duplicates": 0, "failed": 0}
    assert reader.calls == [
        {
            "url": feed.feed_url,
            "etag": None,
            "last_modified": None,
            "max_items": 20,
        }
    ]

    rows = _sources(db)
    assert len(rows) == 1
    row = rows[0]
    assert row.source_type == "rss"
    assert row.input_method == "automated"
    assert row.priority == 2
    assert row.dedupe_key == "rss:item-1"
    assert row.title == "Feed item"
    assert row.author == "Feed Author"
    assert row.publisher == "Example Feed"
    assert row.language == "en"
    assert row.discovery["discovery_method"] == "rss"
    assert row.discovery["discovery_methods"] == ["rss"]
    assert row.discovery["discovery_run_id"] == result.label
    assert row.raw_metadata["feed_id"] == str(feed.id)
    assert row.raw_metadata["item_id"] == "item-1"
    assert row.raw_metadata["feed_url"] == feed.feed_url
    assert isinstance(row.raw_metadata["raw"], str)
    assert row.raw_content["extraction_method"] == "rss_summary"

    db.refresh(feed)
    assert feed.last_status == "ok"
    assert feed.last_error is None
    assert feed.etag == 'W/"v2"'
    assert feed.last_modified == "Mon, 02 Nov 2026 10:00:00 GMT"
    assert feed.consecutive_failures == 0
    assert feed.last_checked_at is not None


def test_rss_item_without_id_falls_back_to_normalized_link(db: Session) -> None:
    category = _category(db)
    feed = _feed(db, category, "https://example.com/feed.xml")
    reader = FakeFeedReader(
        {
            feed.feed_url: FeedFetch(
                url=feed.feed_url,
                status_code=200,
                items=[
                    make_item(None, link=None),
                    make_item(None, link="https://Example.com/path?utm_source=x#frag"),
                ],
            )
        }
    )
    service = _service(db, reader)

    result = _run(service, category)

    assert result.stats["rss"] == {"found": 1, "created": 1, "duplicates": 0, "failed": 0}
    rows = _sources(db)
    assert len(rows) == 1
    assert rows[0].dedupe_key == "web:https://example.com/path"
    assert rows[0].canonical_url == "https://example.com/path"
    assert rows[0].original_url == "https://Example.com/path?utm_source=x#frag"


def test_guidless_rss_item_with_a_stored_web_url_is_a_duplicate(db: Session) -> None:
    category = _category(db)
    feed = _feed(db, category, "https://example.com/feed.xml")
    stored_link = "https://example.com/shared-article?utm_source=feed#frag"
    InputSourceService(db).ingest(
        source_type="web",
        input_method="manual",
        category=category,
        original_url=stored_link,
        canonical_url="https://example.com/shared-article",
        title="Already stored as web",
        dedupe_key="web:https://example.com/shared-article",
    )
    reader = FakeFeedReader(
        {
            feed.feed_url: FeedFetch(
                url=feed.feed_url,
                status_code=200,
                items=[
                    make_item(None, link=stored_link),
                    make_item(None, link="https://example.com/fresh-article"),
                ],
            )
        }
    )
    service = _service(db, reader)

    result = _run(service, category)

    assert result.status == "completed"
    assert result.stats["rss"] == {"found": 2, "created": 1, "duplicates": 1, "failed": 0}
    rows = _sources(db)
    assert len(rows) == 2
    shared = next(row for row in rows if row.dedupe_key == "web:https://example.com/shared-article")
    fresh = next(row for row in rows if row.dedupe_key == "web:https://example.com/fresh-article")
    # The guid-less duplicate resolves to the existing web row and never creates
    # an RSS row; only the fresh item is stored (with a web: key).
    assert shared.source_type == "web"
    assert shared.input_method == "manual"
    assert fresh.source_type == "rss"
    assert fresh.input_method == "automated"


def test_rss_not_modified_updates_tags_without_items(db: Session) -> None:
    category = _category(db)
    feed = _feed(
        db,
        category,
        "https://example.com/feed.xml",
        etag='W/"old"',
        last_modified="old-date",
    )
    reader = FakeFeedReader(
        {
            feed.feed_url: FeedFetch(
                url=feed.feed_url,
                status_code=304,
                not_modified=True,
                etag='W/"new"',
                last_modified="new-date",
            )
        }
    )
    service = _service(db, reader)

    result = _run(service, category)

    assert result.status == "completed"
    assert result.stats["rss"] == {"found": 0, "created": 0, "duplicates": 0, "failed": 0}
    assert _sources(db) == []

    db.refresh(feed)
    assert feed.last_status == "not_modified"
    assert feed.etag == 'W/"new"'
    assert feed.last_modified == "new-date"
    assert feed.consecutive_failures == 0
    assert feed.last_checked_at is not None


def test_rss_failure_is_isolated_per_feed(db: Session) -> None:
    category = _category(db)
    bad = _feed(db, category, "https://example.com/bad.xml", source_name="Bad Feed")
    good = _feed(db, category, "https://example.com/good.xml", source_name="Good Feed")
    reader = FakeFeedReader(
        {
            bad.feed_url: FetchError("upstream refused"),
            good.feed_url: FeedFetch(
                url=good.feed_url,
                status_code=200,
                items=[make_item("good-item", link="https://example.com/good-item")],
            ),
        }
    )
    service = _service(db, reader)

    result = _run(service, category)

    assert result.status == "partial"
    assert result.stats["rss"] == {"found": 1, "created": 1, "duplicates": 0, "failed": 1}
    assert [error["code"] for error in result.errors] == ["feed_failed"]
    assert result.errors[0]["retryable"] is True

    db.refresh(bad)
    assert bad.last_status == "error"
    assert "upstream refused" in (bad.last_error or "")
    assert bad.consecutive_failures == 1

    db.refresh(good)
    assert good.last_status == "ok"
    assert good.consecutive_failures == 0
    assert len(_sources(db)) == 1


def test_scheduled_run_skips_only_recently_checked_feeds(db: Session) -> None:
    category = _category(db)
    now = datetime.now(UTC)
    recent = _feed(
        db,
        category,
        "https://example.com/recent.xml",
        last_checked_at=now - timedelta(minutes=5),
        check_interval_minutes=60,
    )
    stale = _feed(
        db,
        category,
        "https://example.com/stale.xml",
        last_checked_at=now - timedelta(hours=2),
        check_interval_minutes=60,
    )
    reader = FakeFeedReader(
        {
            stale.feed_url: FeedFetch(
                url=stale.feed_url,
                status_code=200,
                items=[make_item("stale-item", link="https://example.com/stale-item")],
            ),
            recent.feed_url: FeedFetch(
                url=recent.feed_url,
                status_code=200,
                items=[make_item("recent-item", link="https://example.com/recent-item")],
            ),
        }
    )
    service = _service(db, reader)

    scheduled = _run(service, category, trigger="scheduled")

    assert scheduled.trigger == "scheduled"
    assert [call["url"] for call in reader.calls] == [stale.feed_url]
    assert scheduled.stats["rss"]["created"] == 1

    db.refresh(recent)
    assert recent.last_checked_at == now - timedelta(minutes=5)

    manual = _run(service, category, trigger="manual")

    assert manual.trigger == "manual"
    assert {call["url"] for call in reader.calls[1:]} == {recent.feed_url, stale.feed_url}
    assert manual.stats["rss"]["created"] == 1
    assert len(_sources(db)) == 2


def test_rss_success_resets_the_failure_counter(db: Session) -> None:
    category = _category(db)
    feed = _feed(
        db,
        category,
        "https://example.com/feed.xml",
        last_status="error",
        last_error="previous failure",
        consecutive_failures=2,
    )
    reader = FakeFeedReader(
        {
            feed.feed_url: FeedFetch(
                url=feed.feed_url,
                status_code=200,
                items=[make_item("item-1", link="https://example.com/item-1")],
            )
        }
    )
    service = _service(db, reader)

    _run(service, category)

    db.refresh(feed)
    assert feed.last_status == "ok"
    assert feed.last_error is None
    assert feed.consecutive_failures == 0


def test_rss_rerun_is_idempotent(db: Session) -> None:
    category = _category(db)
    feed = _feed(db, category, "https://example.com/feed.xml")
    reader = FakeFeedReader(
        {
            feed.feed_url: FeedFetch(
                url=feed.feed_url,
                status_code=200,
                items=[make_item("item-1", link="https://example.com/item-1")],
            )
        }
    )
    service = _service(db, reader)

    first = _run(service, category)
    second = _run(service, category)

    assert first.stats["rss"]["created"] == 1
    assert second.stats["rss"] == {"found": 1, "created": 0, "duplicates": 1, "failed": 0}
    assert len(_sources(db)) == 1


def test_rss_respects_feed_max_items_and_ignores_disabled_feeds(db: Session) -> None:
    category = _category(db)
    limited = _feed(db, category, "https://example.com/limited.xml", max_items=1)
    disabled = _feed(db, category, "https://example.com/disabled.xml", enabled=False)
    reader = FakeFeedReader(
        {
            limited.feed_url: FeedFetch(
                url=limited.feed_url,
                status_code=200,
                items=[
                    make_item("item-1", link="https://example.com/item-1"),
                    make_item("item-2", link="https://example.com/item-2"),
                ],
            ),
            disabled.feed_url: FeedFetch(
                url=disabled.feed_url,
                status_code=200,
                items=[make_item("disabled-item", link="https://example.com/disabled-item")],
            ),
        }
    )
    service = _service(db, reader)

    result = _run(service, category)

    assert [call["url"] for call in reader.calls] == [limited.feed_url]
    assert result.stats["rss"] == {"found": 1, "created": 1, "duplicates": 0, "failed": 0}
    assert [row.dedupe_key for row in _sources(db)] == ["rss:item-1"]
