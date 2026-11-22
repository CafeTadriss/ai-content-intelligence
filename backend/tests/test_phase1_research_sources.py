"""Phase 1: research gathering from every configured source tool.

Deep Research must not rely on the general web search alone: the topic's own
discovery sources, the category's enabled RSS feeds and YouTube search (when an
API key is configured) all contribute candidates, deduplicated by URL with
clear provenance on every source.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.core.config import get_settings
from app.models.enums import WorkflowStatus
from app.models.sources import RssFeed
from app.models.workflow import WorkflowRun
from app.providers.llm.mock import MockLLMProvider
from app.providers.rss.base import FeedFetch, FeedItem
from app.providers.search.base import SearchResult
from app.providers.youtube.base import YouTubeVideo
from app.services.research import ResearchService


class FakeSearchProvider:
    name = "fake-web"

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list[SearchResult]:
        return [
            SearchResult(
                title=f"نتیجه‌ی وب {index} درباره‌ی {query}",
                url=f"https://web{index}.example.com/article-{index}",
                snippet="منبع آزمایشی وب درباره‌ی موضوع هوش مصنوعی.",
                provider=self.name,
                metadata={},
            )
            for index in range(1, min(max_results, 2) + 1)
        ]


class FakeFeedReader:
    name = "fake-rss"

    def __init__(self, items: list[FeedItem]) -> None:
        self._items = items
        self.fetched_urls: list[str] = []

    def fetch(self, url: str, *, etag=None, last_modified=None, max_items: int = 20) -> FeedFetch:  # type: ignore[no-untyped-def]
        self.fetched_urls.append(url)
        return FeedFetch(url=url, status_code=200, items=self._items[:max_items])


class BrokenFeedReader:
    name = "broken-rss"

    def fetch(self, url: str, **_: Any) -> FeedFetch:
        return FeedFetch(url=url, error="upstream unavailable")


class FakeYouTubeProvider:
    name = "fake-youtube"

    def __init__(self, *, fail: bool = False) -> None:
        self.queries: list[str] = []
        self._fail = fail

    def search_video_ids(
        self,
        query: str,
        *,
        order: str,
        max_results: int,
        published_after=None,  # type: ignore[no-untyped-def]
        relevance_language: str | None = None,
    ) -> list[str]:
        if self._fail:
            raise RuntimeError("youtube quota exceeded")
        self.queries.append(query)
        return [f"vid{index:09d}" for index in range(1, min(max_results, 2) + 1)]

    def get_videos(self, ids: list[str]) -> dict[str, YouTubeVideo]:
        return {
            video_id: YouTubeVideo(
                video_id=video_id,
                title=f"ویدیوی آموزشی هوش مصنوعی {video_id}",
                description="توضیح ویدیو درباره‌ی موضوع هوش مصنوعی.",
                channel_title="کانال آزمایشی",
            )
            for video_id in ids
        }


def _settings_with_youtube(*, enabled: bool):  # type: ignore[no-untyped-def]
    """Explicit settings: the repo-root .env may already carry a YouTube key,
    so tests never rely on process environment variables for this flag."""
    from app.core.config import Settings

    return Settings(youtube_api_key="test-key" if enabled else None)


def _workflow(db, cycle_id) -> WorkflowRun:  # type: ignore[no-untyped-def]
    workflow = WorkflowRun(
        workflow_type="research",
        discovery_cycle_id=cycle_id,
        status=WorkflowStatus.RUNNING.value,
        progress=0,
        extra_metadata={},
    )
    db.add(workflow)
    db.commit()
    return workflow


def _service(db, *, feed_reader=None, youtube_provider=None, settings=None) -> ResearchService:  # type: ignore[no-untyped-def]
    return ResearchService(
        db,
        search_provider=FakeSearchProvider(),
        llm_provider=MockLLMProvider(),
        settings=settings,
        feed_reader=feed_reader,
        youtube_provider=youtube_provider,
    )


@pytest.fixture()
def rss_feed(db, approved_cycle):  # type: ignore[no-untyped-def]
    """An enabled feed registered for the AI category of the fixture cycle."""
    topic = approved_cycle.ai_topics[0]
    feed = RssFeed(
        category_id=topic.category_id,
        feed_url="https://feeds.example.com/ai.xml",
        source_name="منبع فید آزمایشی",
        enabled=True,
        max_items=20,
    )
    db.add(feed)
    db.commit()
    return feed


def test_gather_includes_topic_sources_and_web_search(db, approved_cycle) -> None:  # type: ignore[no-untyped-def]
    topic = approved_cycle.ai_topics[0]
    workflow = _workflow(db, approved_cycle.cycle.id)

    candidates = _service(db)._gather_candidates(topic, workflow=workflow)

    origins = {candidate.metadata["origin"] for candidate in candidates}
    assert "topic_discovery" in origins
    assert "research_search" in origins
    # Topic's own discovered source keeps its original provider provenance.
    topic_sources = [candidate for candidate in candidates if candidate.metadata["origin"] == "topic_discovery"]
    assert topic_sources and topic_sources[0].url.startswith("https://example.com/discovery/")


def test_gather_adds_relevant_rss_items_with_provenance(db, approved_cycle, rss_feed) -> None:  # type: ignore[no-untyped-def]
    topic = approved_cycle.ai_topics[0]
    workflow = _workflow(db, approved_cycle.cycle.id)
    reader = FakeFeedReader(
        [
            FeedItem(
                item_id="feed-1",
                title="کاربردهای هوش مصنوعی در آموزش",
                link="https://blog.example.com/ai-education",
                summary="مقاله‌ای درباره‌ی هوش مصنوعی و آموزش.",
            ),
            FeedItem(
                item_id="feed-2",
                title="دستور پخت کیک شکلاتی",
                link="https://cooking.example.com/cake",
                summary="یک دستور پخت ساده برای شام و دسر بدون هیچ ارتباط و اشتراکی.",
            ),
        ]
    )

    candidates = _service(db, feed_reader=reader)._gather_candidates(topic, workflow=workflow)

    rss_candidates = [candidate for candidate in candidates if candidate.metadata["origin"] == "research_rss"]
    assert len(rss_candidates) == 1
    assert rss_candidates[0].url == "https://blog.example.com/ai-education"
    assert rss_candidates[0].provider == "rss"
    assert rss_candidates[0].metadata["feed_name"] == "منبع فید آزمایشی"
    # The feed itself was actually fetched.
    assert reader.fetched_urls == [rss_feed.feed_url]


def test_gather_respects_rss_cap_and_prefers_relevance(db, approved_cycle, rss_feed) -> None:  # type: ignore[no-untyped-def]
    topic = approved_cycle.ai_topics[0]
    workflow = _workflow(db, approved_cycle.cycle.id)
    items = [
        FeedItem(
            item_id=f"feed-{index}",
            title=f"هوش مصنوعی مطلب شماره‌ی {index}",
            link=f"https://blog.example.com/ai-{index}",
            summary="مقاله‌ی مرتبط با هوش مصنوعی.",
        )
        for index in range(1, 6)
    ]

    candidates = _service(db, feed_reader=FakeFeedReader(items))._gather_candidates(topic, workflow=workflow)

    rss_candidates = [candidate for candidate in candidates if candidate.metadata["origin"] == "research_rss"]
    assert len(rss_candidates) == get_settings().research_rss_sources_per_topic


def test_gather_skips_broken_feed_without_failing(db, approved_cycle, rss_feed) -> None:  # type: ignore[no-untyped-def]
    topic = approved_cycle.ai_topics[0]
    workflow = _workflow(db, approved_cycle.cycle.id)

    candidates = _service(db, feed_reader=BrokenFeedReader())._gather_candidates(topic, workflow=workflow)

    assert candidates, "other origins must still contribute"
    assert all(candidate.metadata["origin"] != "research_rss" for candidate in candidates)


def test_gather_adds_youtube_candidates_when_key_configured(db, approved_cycle, rss_feed) -> None:  # type: ignore[no-untyped-def]
    topic = approved_cycle.ai_topics[0]
    workflow = _workflow(db, approved_cycle.cycle.id)
    youtube = FakeYouTubeProvider()

    candidates = _service(
        db, youtube_provider=youtube, settings=_settings_with_youtube(enabled=True)
    )._gather_candidates(topic, workflow=workflow)

    youtube_candidates = [candidate for candidate in candidates if candidate.metadata["origin"] == "research_youtube"]
    assert len(youtube_candidates) == 2
    assert youtube_candidates[0].url == "https://www.youtube.com/watch?v=vid000000001"
    assert youtube_candidates[0].provider == "youtube"
    assert youtube.queries, "the topic keyword must be searched on YouTube"


def test_gather_skips_youtube_without_api_key(db, approved_cycle, rss_feed) -> None:  # type: ignore[no-untyped-def]
    topic = approved_cycle.ai_topics[0]
    workflow = _workflow(db, approved_cycle.cycle.id)
    youtube = FakeYouTubeProvider()

    candidates = _service(
        db, youtube_provider=youtube, settings=_settings_with_youtube(enabled=False)
    )._gather_candidates(topic, workflow=workflow)

    assert all(candidate.metadata["origin"] != "research_youtube" for candidate in candidates)
    assert not youtube.queries


def test_gather_isolates_youtube_failures(db, approved_cycle, rss_feed) -> None:  # type: ignore[no-untyped-def]
    topic = approved_cycle.ai_topics[0]
    workflow = _workflow(db, approved_cycle.cycle.id)

    candidates = _service(
        db, youtube_provider=FakeYouTubeProvider(fail=True), settings=_settings_with_youtube(enabled=True)
    )._gather_candidates(topic, workflow=workflow)

    assert candidates, "web search and topic sources must survive a YouTube failure"
    assert all(candidate.metadata["origin"] != "research_youtube" for candidate in candidates)


def test_gather_dedupes_urls_across_origins(db, approved_cycle) -> None:  # type: ignore[no-untyped-def]
    topic = approved_cycle.ai_topics[0]
    workflow = _workflow(db, approved_cycle.cycle.id)
    # A feed item pointing at the topic's own discovery URL must not duplicate it.
    topic_source_url = topic.sources[0].url
    reader = FakeFeedReader(
        [
            FeedItem(
                item_id="feed-1",
                title=f"همان منبع کشف: {topic.title}",
                link=topic_source_url,
                summary="تکراری.",
            )
        ]
    )

    candidates = _service(db, feed_reader=reader)._gather_candidates(topic, workflow=workflow)

    urls = [candidate.url for candidate in candidates]
    assert len(urls) == len(set(urls))
    winner = next(candidate for candidate in candidates if candidate.url == topic_source_url)
    assert winner.metadata["origin"] == "topic_discovery"
