"""Service-level tests for manual YouTube input."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import BusinessRuleError, ProviderError
from app.models.catalog import Category
from app.providers.youtube.base import YouTubeChannel, YouTubeVideo
from app.repositories.catalog import CategoryRepository
from app.schemas.sources import ManualYouTubeInput
from app.services.manual_input import ManualInputService

VIDEO_ID = "dQw4w9WgXcQ"
VIDEO_URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"


class FakeYouTubeProvider:
    def __init__(
        self,
        *,
        videos: dict[str, YouTubeVideo] | None = None,
        channels: dict[str, YouTubeChannel] | None = None,
        videos_error: ProviderError | None = None,
        channels_error: ProviderError | None = None,
    ) -> None:
        self.videos = videos or {}
        self.channels = channels or {}
        self.videos_error = videos_error
        self.channels_error = channels_error
        self.last_quota_units = 0

    def get_videos(self, ids: list[str]) -> dict[str, YouTubeVideo]:
        self.last_quota_units = 1
        if self.videos_error is not None:
            raise self.videos_error
        return {identifier: self.videos[identifier] for identifier in ids if identifier in self.videos}

    def get_channels(self, ids: list[str]) -> dict[str, YouTubeChannel]:
        self.last_quota_units = 1
        if self.channels_error is not None:
            raise self.channels_error
        return {identifier: self.channels[identifier] for identifier in ids if identifier in self.channels}


class FakeOEmbed:
    def __init__(self, payload: dict | None = None) -> None:
        self.payload = payload or {}
        self.looked_up: list[str] = []

    def lookup(self, url: str) -> dict:
        self.looked_up.append(url)
        return self.payload


def _category(db: Session) -> Category:
    category = CategoryRepository(db).get_by_slug("ai")
    assert category is not None
    return category


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {"environment": "test", "storage_root": str(tmp_path)}
    values.update(overrides)
    return Settings(**values)


def _video(**overrides: object) -> YouTubeVideo:
    values: dict[str, object] = {
        "video_id": VIDEO_ID,
        "title": "A useful video",
        "description": "This video explains a practical technique in plain English.",
        "channel_id": "channel-1",
        "channel_title": "Channel title",
        "channel_url": "https://www.youtube.com/channel/channel-1",
        "published_at": datetime(2026, 10, 1, 9, 30, tzinfo=UTC),
        "duration_iso": "PT1H2M3S",
        "duration_seconds": 3723,
        "thumbnail_url": "https://i.ytimg.com/vi/thumb.jpg",
        "default_language": "en",
        "statistics": {"view_count": 100, "like_count": 10, "comment_count": 3, "favorite_count": 0},
    }
    values.update(overrides)
    return YouTubeVideo(**values)  # type: ignore[arg-type]


def _channel() -> YouTubeChannel:
    return YouTubeChannel(
        channel_id="channel-1",
        title="Channel title",
        custom_url="@channel",
        subscriber_count=1234,
        thumbnail_url="https://i.ytimg.com/vi/channel.jpg",
    )


def _service(
    db: Session,
    *,
    settings: Settings,
    youtube: FakeYouTubeProvider,
    oembed: FakeOEmbed | None = None,
) -> ManualInputService:
    return ManualInputService(
        db,
        settings=settings,
        youtube=youtube,
        oembed=oembed or FakeOEmbed(),
    )


def test_youtube_ingest_with_full_metadata(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        youtube=FakeYouTubeProvider(videos={VIDEO_ID: _video()}, channels={"channel-1": _channel()}),
    )

    outcome = service.ingest_youtube(
        ManualYouTubeInput(url=VIDEO_URL, category_id=category.id, note="watch", tags=["video"]),
        category,
    )
    source = outcome.source

    assert source.source_type == "youtube"
    assert source.input_method == "manual"
    assert source.original_url == VIDEO_URL
    assert source.canonical_url == VIDEO_URL
    assert source.dedupe_key == f"youtube:{VIDEO_ID}"
    assert source.title == "A useful video"
    assert source.description == "This video explains a practical technique in plain English."
    assert source.author == "Channel title"
    assert source.publisher == "YouTube"
    assert source.language == "en"
    assert source.published_at == datetime(2026, 10, 1, 9, 30, tzinfo=UTC)
    assert source.thumbnail_url == "https://i.ytimg.com/vi/thumb.jpg"
    assert source.processing_status == "success"
    assert source.error is None
    assert source.raw_content["extraction_method"] == "youtube_metadata"
    assert source.raw_content["content_available"] is True

    metadata = source.raw_metadata
    assert metadata["provider"] == "youtube"
    assert metadata["video_id"] == VIDEO_ID
    assert metadata["channel"]["channel_id"] == "channel-1"
    assert metadata["channel"]["title"] == "Channel title"
    assert metadata["channel"]["subscriber_count"] == 1234
    assert metadata["duration"] == "PT1H2M3S"
    assert metadata["duration_seconds"] == 3723
    assert metadata["statistics"] == {
        "view_count": 100,
        "like_count": 10,
        "comment_count": 3,
        "favorite_count": 0,
    }
    assert metadata["metadata_status"] == "success"
    assert metadata["oembed_used"] is False
    assert metadata["quota_units_estimated"] == 2
    assert datetime.fromisoformat(metadata["statistics_captured_at"]).tzinfo is not None
    assert source.user_metadata == {"note": "watch", "tags": ["video"]}


def test_youtube_missing_statistics_are_null(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        youtube=FakeYouTubeProvider(
            videos={VIDEO_ID: _video(statistics={})},
            channels={"channel-1": _channel()},
        ),
    )

    outcome = service.ingest_youtube(ManualYouTubeInput(url=VIDEO_URL, category_id=category.id), category)

    assert outcome.source.processing_status == "success"
    assert outcome.source.raw_metadata["statistics"] == {
        "view_count": None,
        "like_count": None,
        "comment_count": None,
        "favorite_count": None,
    }


def test_youtube_provider_failure_falls_back_to_oembed(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    oembed = FakeOEmbed(
        {
            "title": "oEmbed title",
            "author_name": "oEmbed channel",
            "author_url": "https://www.youtube.com/@oembed",
            "thumbnail_url": "https://i.ytimg.com/vi/oembed.jpg",
        }
    )
    service = _service(
        db,
        settings=_settings(tmp_path, youtube_oembed_fallback=True),
        youtube=FakeYouTubeProvider(videos_error=ProviderError("Quota exceeded", code="youtube_quota_exceeded")),
        oembed=oembed,
    )

    outcome = service.ingest_youtube(ManualYouTubeInput(url=VIDEO_URL, category_id=category.id), category)
    source = outcome.source

    assert source.processing_status == "partial_success"
    assert source.title == "oEmbed title"
    assert source.description is None
    assert source.author == "oEmbed channel"
    assert source.thumbnail_url == "https://i.ytimg.com/vi/oembed.jpg"
    assert source.raw_metadata["oembed_used"] is True
    assert source.raw_metadata["metadata_status"] == "partial_success"
    assert source.raw_metadata["statistics"]["view_count"] is None
    assert source.error is not None
    assert source.error["code"] == "youtube_quota_exceeded"
    assert oembed.looked_up == [VIDEO_URL]


def test_youtube_provider_failure_without_fallback_is_failed(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path, youtube_oembed_fallback=False),
        youtube=FakeYouTubeProvider(videos_error=ProviderError("Authentication failed", code="youtube_auth_failed")),
    )

    outcome = service.ingest_youtube(ManualYouTubeInput(url=VIDEO_URL, category_id=category.id), category)

    assert outcome.source.processing_status == "failed"
    assert outcome.source.error is not None
    assert outcome.source.error["code"] == "youtube_auth_failed"


def test_youtube_deleted_video_is_unavailable(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        youtube=FakeYouTubeProvider(videos={}, channels={}),
    )

    outcome = service.ingest_youtube(ManualYouTubeInput(url=VIDEO_URL, category_id=category.id), category)

    assert outcome.source.processing_status == "unavailable"
    assert outcome.source.error is not None
    assert outcome.source.error["code"] == "youtube_not_found"
    assert outcome.source.raw_metadata["metadata_status"] == "unavailable"
    assert outcome.source.dedupe_key == f"youtube:{VIDEO_ID}"


def test_youtube_without_api_key_uses_oembed_only(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    oembed = FakeOEmbed({"title": "Keyless title", "author_name": "Keyless channel"})
    service = ManualInputService(
        db,
        settings=_settings(tmp_path, youtube_api_key=None),
        oembed=oembed,
    )

    outcome = service.ingest_youtube(ManualYouTubeInput(url=VIDEO_URL, category_id=category.id), category)

    assert outcome.source.processing_status == "partial_success"
    assert outcome.source.title == "Keyless title"
    assert outcome.source.raw_metadata["oembed_used"] is True
    assert outcome.source.raw_metadata["quota_units_estimated"] == 0
    assert oembed.looked_up == [VIDEO_URL]


def test_youtube_invalid_url_is_rejected(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        youtube=FakeYouTubeProvider(),
    )

    with pytest.raises(BusinessRuleError) as exc_info:
        service.ingest_youtube(
            ManualYouTubeInput(url="https://example.com/not-a-video", category_id=category.id),
            category,
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.details["code"] == "invalid_youtube_url"


def test_youtube_provider_not_found_error_is_unavailable(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        youtube=FakeYouTubeProvider(videos_error=ProviderError("Video not found", code="youtube_not_found")),
    )

    outcome = service.ingest_youtube(ManualYouTubeInput(url=VIDEO_URL, category_id=category.id), category)

    assert outcome.source.processing_status == "unavailable"
    assert outcome.source.error is not None
    assert outcome.source.error["code"] == "youtube_not_found"


def test_youtube_channel_failure_keeps_video_and_marks_partial(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        youtube=FakeYouTubeProvider(
            videos={VIDEO_ID: _video()},
            channels_error=ProviderError("YouTube API is unavailable", code="youtube_unavailable"),
        ),
        oembed=FakeOEmbed({"title": "oEmbed title"}),
    )

    outcome = service.ingest_youtube(ManualYouTubeInput(url=VIDEO_URL, category_id=category.id), category)

    assert outcome.source.processing_status == "partial_success"
    assert outcome.source.description is not None
    assert outcome.source.raw_metadata["channel"]["title"] == "Channel title"
    assert outcome.source.error is not None
    assert outcome.source.error["retryable"] is True
