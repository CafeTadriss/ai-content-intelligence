"""Service-level tests for manual web input."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import BusinessRuleError
from app.models.catalog import Category
from app.providers.extraction.base import ExtractionResult
from app.providers.fetch.safe_http import FetchError, FetchResult
from app.providers.storage.local import LocalFileStorage
from app.providers.web.metadata import WebMetadata
from app.repositories.catalog import CategoryRepository
from app.schemas.sources import ManualWebInput
from app.services.manual_input import ManualInputService
from app.shared.urls import sha256_hex

HTML = "<html><head><title>Fallback</title></head><body><p>Article body</p></body></html>"


class FakeFetcher:
    def __init__(
        self,
        *,
        result: FetchResult | None = None,
        fetch_error: FetchError | None = None,
        validate_error: FetchError | None = None,
    ) -> None:
        self.result = result
        self.fetch_error = fetch_error
        self.validate_error = validate_error
        self.fetched_urls: list[str] = []

    def validate_url(self, url: str) -> str:
        if self.validate_error is not None:
            raise self.validate_error
        return url

    def fetch(self, url: str) -> FetchResult:
        self.fetched_urls.append(url)
        if self.fetch_error is not None:
            raise self.fetch_error
        assert self.result is not None
        return self.result


class FakeMetadataExtractor:
    def __init__(self, metadata: WebMetadata | None = None) -> None:
        self.metadata = metadata or WebMetadata()

    def extract(self, html: str, *, url: str) -> WebMetadata:
        return self.metadata


class FakeExtractor:
    def __init__(self, result: ExtractionResult) -> None:
        self.result = result

    def extract(self, html: str, *, url: str) -> ExtractionResult:
        return self.result


def _category(db: Session) -> Category:
    category = CategoryRepository(db).get_by_slug("ai")
    assert category is not None
    return category


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "environment": "test",
        "storage_root": str(tmp_path),
        "input_store_raw_html": False,
    }
    values.update(overrides)
    return Settings(**values)


def _fetch_result(url: str = "https://example.com/article") -> FetchResult:
    return FetchResult(
        url=url,
        final_url=url,
        status_code=200,
        content_type="text/html",
        text=HTML,
        size_bytes=len(HTML),
        metadata={"content_type": "text/html"},
    )


def _service(
    db: Session,
    *,
    settings: Settings,
    fetcher: FakeFetcher,
    extractor: FakeExtractor,
    metadata: FakeMetadataExtractor,
    storage: LocalFileStorage | None = None,
) -> ManualInputService:
    return ManualInputService(
        db,
        settings=settings,
        fetcher=fetcher,
        extractor=extractor,
        web_metadata=metadata,
        storage=storage,
    )


def test_web_ingest_success_builds_full_contract(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    url = "https://example.com/article?utm_source=feed"
    published = datetime(2026, 11, 1, 10, tzinfo=UTC)
    metadata = FakeMetadataExtractor(
        WebMetadata(
            title="Metadata title",
            description="Metadata description",
            author="Jane Writer",
            publisher="Example News",
            published_at=published,
            thumbnail_url="https://cdn.example.com/cover.jpg",
            canonical_url="https://example.com/article",
        )
    )
    extractor = FakeExtractor(
        ExtractionResult(
            text="This is the extracted article body with enough English text to detect a language.",
            title="Extractor title",
            method="fake",
            success=True,
        )
    )
    service = _service(
        db,
        settings=_settings(tmp_path),
        fetcher=FakeFetcher(result=_fetch_result(url)),
        extractor=extractor,
        metadata=metadata,
    )

    outcome = service.ingest_web(
        ManualWebInput(url=url, category_id=category.id, note="read later", tags=["news", "ai"]),
        category,
    )

    source = outcome.source
    assert outcome.deduplicated is False
    assert source.source_type == "web"
    assert source.input_method == "manual"
    assert source.priority == 1
    assert source.original_url == url
    assert source.canonical_url == "https://example.com/article"
    assert source.dedupe_key == "web:https://example.com/article"
    assert source.title == "Metadata title"
    assert source.description == "Metadata description"
    assert source.author == "Jane Writer"
    assert source.publisher == "Example News"
    assert source.language == "en"
    assert source.published_at == published
    assert source.thumbnail_url == "https://cdn.example.com/cover.jpg"
    assert source.processing_status == "success"
    assert source.error is None
    assert source.submitted_at is not None
    assert source.raw_content["content_available"] is True
    assert source.raw_content["extraction_method"] == "fake"
    assert source.raw_content["statistics"]["character_count"] > 0
    assert source.raw_content["statistics"]["word_count"] > 0
    assert source.raw_metadata["provider"] == "web"
    assert source.raw_metadata["status_code"] == 200
    assert source.raw_metadata["fetch_final_url"] == url
    assert source.raw_metadata["canonical_source"] == "https://example.com/article"
    assert source.user_metadata == {"note": "read later", "tags": ["news", "ai"]}


def test_web_metadata_only_is_partial_success(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        fetcher=FakeFetcher(result=_fetch_result()),
        extractor=FakeExtractor(ExtractionResult(text="", title=None, method="fake", success=False, error="no text")),
        metadata=FakeMetadataExtractor(WebMetadata(title="Only metadata", description="Summary")),
    )

    outcome = service.ingest_web(ManualWebInput(url="https://example.com/article", category_id=category.id), category)

    assert outcome.source.processing_status == "partial_success"
    assert outcome.source.title == "Only metadata"
    assert outcome.source.raw_content["content_available"] is False
    assert outcome.source.error is None


@pytest.mark.parametrize("status_code", [403, 404])
def test_web_http_unavailable_statuses_are_recorded(db: Session, seeded, tmp_path: Path, status_code: int) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        fetcher=FakeFetcher(fetch_error=FetchError(f"Upstream returned HTTP {status_code}")),
        extractor=FakeExtractor(ExtractionResult(text="", title=None, method="fake", success=False)),
        metadata=FakeMetadataExtractor(),
    )

    outcome = service.ingest_web(ManualWebInput(url="https://example.com/blocked", category_id=category.id), category)

    assert outcome.source.processing_status == "unavailable"
    assert outcome.source.error is not None
    assert outcome.source.error["code"] == f"http_{status_code}"
    assert outcome.source.error["retryable"] is False
    assert outcome.source.raw_metadata["status_code"] == status_code
    assert outcome.source.original_url == "https://example.com/blocked"


def test_web_timeouts_remain_retryable(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        fetcher=FakeFetcher(fetch_error=FetchError("Request timed out")),
        extractor=FakeExtractor(ExtractionResult(text="", title=None, method="fake", success=False)),
        metadata=FakeMetadataExtractor(),
    )

    outcome = service.ingest_web(ManualWebInput(url="https://example.com/slow", category_id=category.id), category)

    assert outcome.source.processing_status == "failed"
    assert outcome.source.error is not None
    assert outcome.source.error["code"] == "timeout"
    assert outcome.source.error["retryable"] is True


def test_web_ssrf_rejection_is_a_business_rule_error(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    fetcher = FakeFetcher(validate_error=FetchError("Hostname resolves to a private, loopback or reserved address"))
    service = _service(
        db,
        settings=_settings(tmp_path),
        fetcher=fetcher,
        extractor=FakeExtractor(ExtractionResult(text="", title=None, method="fake", success=False)),
        metadata=FakeMetadataExtractor(),
    )

    with pytest.raises(BusinessRuleError) as exc_info:
        service.ingest_web(ManualWebInput(url="http://127.0.0.1/secret", category_id=category.id), category)

    assert exc_info.value.status_code == 422
    assert exc_info.value.details["code"] == "invalid_url"
    assert fetcher.fetched_urls == []


def test_raw_html_is_stored_only_when_enabled(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    storage = LocalFileStorage(tmp_path / "enabled")
    enabled_service = _service(
        db,
        settings=_settings(tmp_path, input_store_raw_html=True),
        fetcher=FakeFetcher(result=_fetch_result()),
        extractor=FakeExtractor(
            ExtractionResult(text="Some readable body text.", title=None, method="fake", success=True)
        ),
        metadata=FakeMetadataExtractor(),
        storage=storage,
    )

    outcome = enabled_service.ingest_web(
        ManualWebInput(url="https://example.com/with-html", category_id=category.id), category
    )
    key = outcome.source.raw_metadata["raw_html_key"]
    assert key == f"raw/{datetime.now(UTC).year}/{sha256_hex(HTML.encode('utf-8'))}.html"
    assert storage.exists(key)
    assert storage.read(key) == HTML.encode("utf-8")

    disabled_service = _service(
        db,
        settings=_settings(tmp_path),
        fetcher=FakeFetcher(result=_fetch_result("https://example.com/no-html")),
        extractor=FakeExtractor(
            ExtractionResult(text="Some readable body text.", title=None, method="fake", success=True)
        ),
        metadata=FakeMetadataExtractor(),
        storage=LocalFileStorage(tmp_path / "disabled"),
    )
    disabled = disabled_service.ingest_web(
        ManualWebInput(url="https://example.com/no-html", category_id=category.id), category
    )
    assert "raw_html_key" not in disabled.source.raw_metadata


def test_retry_updates_the_same_web_source(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        fetcher=FakeFetcher(result=_fetch_result("https://example.com/retry")),
        extractor=FakeExtractor(
            ExtractionResult(text="A readable English article body.", title="First title", method="fake", success=True)
        ),
        metadata=FakeMetadataExtractor(),
    )

    first = service.ingest_web(ManualWebInput(url="https://example.com/retry", category_id=category.id), category)
    service._extractor = FakeExtractor(
        ExtractionResult(
            text="Updated readable English article body.", title="Updated title", method="fake", success=True
        )
    )
    retried = service.retry(first.source.id)

    assert retried.source.id == first.source.id
    assert retried.deduplicated is True
    assert retried.source.title == "Updated title"
    assert retried.source.raw_content["text"] == "Updated readable English article body."
    assert retried.source.dedupe_key == "web:https://example.com/retry"


def test_retry_is_rejected_for_non_url_sources(db: Session, seeded, tmp_path: Path) -> None:
    from app.schemas.sources import ManualTextInput

    category = _category(db)
    service = ManualInputService(
        db,
        settings=_settings(tmp_path),
        fetcher=FakeFetcher(result=_fetch_result()),
        extractor=FakeExtractor(ExtractionResult(text="text", title=None, method="fake", success=True)),
        web_metadata=FakeMetadataExtractor(),
    )
    text_outcome = service.ingest_text(
        ManualTextInput(text="Some manual text for retry testing.", category_id=category.id), category
    )

    with pytest.raises(BusinessRuleError):
        service.retry(text_outcome.source.id)


def test_duplicate_web_url_returns_the_existing_source(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(
        db,
        settings=_settings(tmp_path),
        fetcher=FakeFetcher(result=_fetch_result()),
        extractor=FakeExtractor(
            ExtractionResult(text="Readable English text.", title=None, method="fake", success=True)
        ),
        metadata=FakeMetadataExtractor(),
    )
    payload = ManualWebInput(url="https://example.com/duplicate", category_id=category.id)

    first = service.ingest_web(payload, category)
    second = service.ingest_web(payload, category)

    assert first.deduplicated is False
    assert second.deduplicated is True
    assert second.source.id == first.source.id
