"""HTTP API tests for manual input endpoints."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.v1.inputs import build_service
from app.core.config import Settings
from app.main import app
from app.models.catalog import Category
from app.providers.extraction.base import ExtractionResult
from app.providers.fetch.safe_http import FetchResult
from app.providers.storage.local import LocalFileStorage
from app.providers.web.metadata import WebMetadata
from app.providers.youtube.base import YouTubeChannel, YouTubeVideo
from app.repositories.catalog import CategoryRepository
from app.services.manual_input import ManualInputService
from tests.test_manual_input_pdf import build_pdf

VIDEO_ID = "dQw4w9WgXcQ"
VIDEO_URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"
HTML = "<html><head><title>Page</title></head><body><p>Body</p></body></html>"


class FakeFetcher:
    def validate_url(self, url: str) -> str:
        return url

    def fetch(self, url: str) -> FetchResult:
        return FetchResult(
            url=url,
            final_url=url,
            status_code=200,
            content_type="text/html",
            text=HTML,
            size_bytes=len(HTML),
            metadata={},
        )


class FakeMetadataExtractor:
    def extract(self, html: str, *, url: str) -> WebMetadata:
        return WebMetadata(title="API metadata title", description="API metadata description")


class FakeExtractor:
    def extract(self, html: str, *, url: str) -> ExtractionResult:
        return ExtractionResult(
            text="This is an extracted English article body from the API test.",
            title="API extractor title",
            method="fake",
            success=True,
        )


class FakeYouTubeProvider:
    last_quota_units = 0

    def get_videos(self, ids: list[str]) -> dict[str, YouTubeVideo]:
        self.last_quota_units = 1
        return {
            identifier: YouTubeVideo(
                video_id=identifier,
                title="API video title",
                description="API video description in English.",
                channel_id="channel-api",
                channel_title="API channel",
                channel_url="https://www.youtube.com/channel/channel-api",
                published_at=datetime(2026, 10, 1, 9, tzinfo=UTC),
                duration_iso="PT5M",
                duration_seconds=300,
                thumbnail_url="https://i.ytimg.com/vi/api.jpg",
                default_language="en",
                statistics={"view_count": 5, "like_count": 1, "comment_count": 0, "favorite_count": 0},
            )
            for identifier in ids
        }

    def get_channels(self, ids: list[str]) -> dict[str, YouTubeChannel]:
        self.last_quota_units = 1
        return {
            identifier: YouTubeChannel(channel_id=identifier, title="API channel", subscriber_count=42)
            for identifier in ids
        }


class FakeOEmbed:
    def lookup(self, url: str) -> dict:
        return {"title": "oEmbed title", "author_name": "oEmbed channel"}


def _category(db: Session) -> Category:
    category = CategoryRepository(db).get_by_slug("ai")
    assert category is not None
    return category


def _settings(tmp_path: Path) -> Settings:
    return Settings(environment="test", storage_root=str(tmp_path / "storage"))


@pytest.fixture()
def configure_inputs(tmp_path: Path) -> Iterator[object]:
    def configure(**overrides: object) -> Settings:
        settings = overrides.pop("settings", _settings(tmp_path))
        assert isinstance(settings, Settings)

        def _build(db: Session = Depends(get_db)) -> ManualInputService:
            return ManualInputService(
                db,
                settings=settings,
                fetcher=overrides.get("fetcher", FakeFetcher()),
                extractor=overrides.get("extractor", FakeExtractor()),
                web_metadata=overrides.get("web_metadata", FakeMetadataExtractor()),
                youtube=overrides.get("youtube", FakeYouTubeProvider()),
                oembed=overrides.get("oembed", FakeOEmbed()),
                storage=overrides.get("storage", LocalFileStorage(tmp_path / "storage")),
            )

        app.dependency_overrides[build_service] = _build
        return settings

    yield configure
    app.dependency_overrides.pop(build_service, None)


def test_manual_input_endpoints_flow(client: TestClient, db: Session, seeded, configure_inputs, tmp_path: Path) -> None:
    category = _category(db)
    configure_inputs()

    web = client.post(
        "/api/v1/inputs/web",
        json={
            "url": "https://example.com/article",
            "category_id": str(category.id),
            "note": "web note",
            "tags": ["a", "b"],
        },
    )
    assert web.status_code == 201, web.text
    web_payload = web.json()
    assert web_payload["source"]["source_type"] == "web"
    assert web_payload["source"]["processing_status"] == "success"
    assert web_payload["source"]["original_url"] == "https://example.com/article"
    assert web_payload["source"]["user_metadata"] == {"note": "web note", "tags": ["a", "b"]}
    assert web_payload["deduplicated"] is False
    web_source_id = web_payload["source"]["source_id"]

    youtube = client.post(
        "/api/v1/inputs/youtube",
        json={"url": VIDEO_URL, "category_id": str(category.id)},
    )
    assert youtube.status_code == 201, youtube.text
    assert youtube.json()["source"]["source_type"] == "youtube"
    assert youtube.json()["source"]["processing_status"] == "success"

    text = client.post(
        "/api/v1/inputs/text",
        json={"text": "A single text input for the API.", "category_id": str(category.id)},
    )
    assert text.status_code == 201, text.text
    assert text.json()["source"]["processing_status"] == "success"
    text_source_id = text.json()["source"]["source_id"]

    batch = client.post(
        "/api/v1/inputs/text/batch",
        json={
            "items": [
                {"text": "Batch item one.", "category_id": str(category.id)},
                {"text": "   ", "category_id": str(category.id)},
                {"text": "Batch item two.", "category_id": str(category.id)},
            ]
        },
    )
    assert batch.status_code == 201, batch.text
    batch_payload = batch.json()
    assert batch_payload["created"] == 2
    assert batch_payload["failed"] == 1
    assert batch_payload["duplicates"] == 0

    pdf = client.post(
        "/api/v1/inputs/pdf",
        files={"file": ("api.pdf", build_pdf(["API PDF text body."]), "application/pdf")},
        data={"category_id": str(category.id), "tags": "pdf, api", "note": "pdf note"},
    )
    assert pdf.status_code == 201, pdf.text
    pdf_payload = pdf.json()["source"]
    assert pdf_payload["source_type"] == "pdf"
    assert pdf_payload["processing_status"] == "success"
    assert pdf_payload["raw_metadata"]["file"]["page_count"] == 1
    assert LocalFileStorage(tmp_path / "storage").exists(pdf_payload["raw_metadata"]["file"]["storage_key"])

    listing = client.get("/api/v1/inputs")
    assert listing.status_code == 200
    assert listing.json()["total"] == 6

    filtered = client.get("/api/v1/inputs", params={"source_type": "text"})
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 3
    assert {item["source_type"] for item in filtered.json()["items"]} == {"text"}

    manual_only = client.get("/api/v1/inputs", params={"input_method": "manual", "q": "metadata"})
    assert manual_only.status_code == 200
    assert manual_only.json()["total"] == 1

    stats = client.get("/api/v1/inputs/stats")
    assert stats.status_code == 200
    stats_payload = stats.json()
    assert stats_payload["total"] == 6
    assert stats_payload["manual"] == 6
    assert stats_payload["automated"] == 0
    assert stats_payload["by_type"]["pdf"] == 1
    assert stats_payload["by_status"]["success"] == 6
    assert stats_payload["failed"] == 0

    detail = client.get(f"/api/v1/inputs/{web_source_id}")
    assert detail.status_code == 200
    assert detail.json()["source_id"] == web_source_id

    missing = client.get(f"/api/v1/inputs/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    not_retryable = client.post(f"/api/v1/inputs/{text_source_id}/retry")
    assert not_retryable.status_code == 422
    assert not_retryable.json()["error"]["code"] == "business_rule_violation"

    validation = client.post(
        "/api/v1/inputs/web",
        json={"url": "", "category_id": str(category.id)},
    )
    assert validation.status_code == 422
    assert validation.json()["error"]["code"] == "validation_error"

    unknown_category = client.post(
        "/api/v1/inputs/web",
        json={"url": "https://example.com/unknown", "category_id": str(uuid.uuid4())},
    )
    assert unknown_category.status_code == 404
    assert unknown_category.json()["error"]["code"] == "not_found"

    retried = client.post(f"/api/v1/inputs/{web_source_id}/retry")
    assert retried.status_code == 200, retried.text
    assert retried.json()["deduplicated"] is True
    assert retried.json()["source"]["source_id"] == web_source_id


def test_pdf_upload_requires_pdf_and_valid_category(client: TestClient, db: Session, seeded, configure_inputs) -> None:
    category = _category(db)
    configure_inputs()

    bad_file = client.post(
        "/api/v1/inputs/pdf",
        files={"file": ("fake.pdf", b"not a pdf", "application/pdf")},
        data={"category_id": str(category.id)},
    )
    assert bad_file.status_code == 422
    assert bad_file.json()["error"]["code"] == "business_rule_violation"

    bad_category = client.post(
        "/api/v1/inputs/pdf",
        files={"file": ("doc.pdf", build_pdf(["Text."]), "application/pdf")},
        data={"category_id": str(uuid.uuid4())},
    )
    assert bad_category.status_code == 404
    assert bad_category.json()["error"]["code"] == "not_found"


def test_batch_limit_returns_business_rule_error(
    client: TestClient, db: Session, seeded, configure_inputs, tmp_path: Path
) -> None:
    category = _category(db)
    configure_inputs(
        settings=Settings(environment="test", storage_root=str(tmp_path / "storage"), input_text_batch_limit=1)
    )

    response = client.post(
        "/api/v1/inputs/text/batch",
        json={
            "items": [
                {"text": "First batch text.", "category_id": str(category.id)},
                {"text": "Second batch text.", "category_id": str(category.id)},
            ]
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "business_rule_violation"


def test_tags_are_normalized_and_validated(client: TestClient, db: Session, seeded, configure_inputs) -> None:
    category = _category(db)
    configure_inputs()

    response = client.post(
        "/api/v1/inputs/text",
        json={
            "text": "Tagged text for validation.",
            "category_id": str(category.id),
            "tags": ["  keep  ", "", "keep", "a,b"],
        },
    )
    assert response.status_code == 201
    assert response.json()["source"]["user_metadata"]["tags"] == ["keep", "a,b"]

    too_many = client.post(
        "/api/v1/inputs/text",
        json={
            "text": "Too many tags.",
            "category_id": str(category.id),
            "tags": [f"tag-{index}" for index in range(21)],
        },
    )
    assert too_many.status_code == 422
    assert too_many.json()["error"]["code"] == "validation_error"


# --------------------------------------------------------------- submissions


class _FailingFetcher:
    def validate_url(self, url: str) -> str:
        return url

    def fetch(self, url: str):
        from app.providers.fetch.safe_http import FetchError

        raise FetchError("connection timed out")


def test_multi_source_submission_groups_items_and_retries_only_failures(
    client: TestClient, db: Session, seeded, configure_inputs, tmp_path: Path
) -> None:
    category = _category(db)
    configure_inputs()

    created = client.post(
        "/api/v1/inputs/submissions",
        json={"category_id": str(category.id), "label": "هفته ۳۵", "actor": "editor-1"},
    )
    assert created.status_code == 201, created.text
    submission = created.json()
    assert submission["status"] == "empty"
    assert submission["items"] == []

    text = client.post(
        "/api/v1/inputs/text",
        json={
            "text": "First source of a multi-source submission.",
            "category_id": str(category.id),
            "submission_id": submission["id"],
        },
    )
    assert text.status_code == 201

    web = client.post(
        "/api/v1/inputs/web",
        json={
            "url": "https://example.org/healthy",
            "category_id": str(category.id),
            "submission_id": submission["id"],
        },
    )
    assert web.status_code == 201

    detail = client.get(f"/api/v1/inputs/submissions/{submission['id']}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["counts"] == {"total": 2, "succeeded": 2, "failed": 0, "pending": 0}
    assert body["status"] == "completed"
    assert {item["source_type"] for item in body["items"]} == {"text", "web"}

    # A failing provider still persists the failed item; the successful items survive.
    configure_inputs(fetcher=_FailingFetcher())
    failed = client.post(
        "/api/v1/inputs/web",
        json={
            "url": "https://example.org/broken",
            "category_id": str(category.id),
            "submission_id": submission["id"],
        },
    )
    assert failed.status_code == 201
    assert failed.json()["source"]["processing_status"] == "failed"

    partial = client.get(f"/api/v1/inputs/submissions/{submission['id']}").json()
    assert partial["status"] == "partial"
    assert partial["counts"] == {"total": 3, "succeeded": 2, "failed": 1, "pending": 0}

    # Retry only the failed item, with a healthy provider again.
    configure_inputs()
    retried = client.post(f"/api/v1/inputs/submissions/{submission['id']}/retry-failed")
    assert retried.status_code == 200, retried.text
    result = retried.json()
    assert result["status"] == "completed"
    assert result["counts"] == {"total": 3, "succeeded": 3, "failed": 0, "pending": 0}

    listed = client.get("/api/v1/inputs/submissions")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1


def test_submission_rejects_category_mismatch(
    client: TestClient, db: Session, seeded, configure_inputs
) -> None:
    category = _category(db)
    configure_inputs()
    submission = client.post(
        "/api/v1/inputs/submissions", json={"category_id": str(category.id)}
    ).json()

    other = CategoryRepository(db).get_by_slug("academic")
    assert other is not None
    mismatch = client.post(
        "/api/v1/inputs/text",
        json={
            "text": "Wrong category for this batch.",
            "category_id": str(other.id),
            "submission_id": submission["id"],
        },
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "business_rule_violation"


def test_submission_is_category_scoped(rbac_client) -> None:
    from tests.conftest import _headers

    client, tokens, category_ids = rbac_client
    allowed = client.post(
        "/api/v1/inputs/submissions",
        json={"category_id": str(category_ids["ai"])},
        headers=_headers(tokens["ai"]),
    )
    assert allowed.status_code == 201

    forbidden = client.post(
        "/api/v1/inputs/submissions",
        json={"category_id": str(category_ids["academic"])},
        headers=_headers(tokens["ai"]),
    )
    assert forbidden.status_code == 403

    listing = client.get("/api/v1/inputs/submissions", headers=_headers(tokens["ai"]))
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["category_id"] == str(category_ids["ai"])

