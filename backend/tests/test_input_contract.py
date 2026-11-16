"""Shared input contract: URL normalization, dedupe keys, priority and ingestion."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.catalog import Category
from app.models.enums import InputMethod, SourceProcessingStatus, SourceType
from app.models.sources import InputSource
from app.repositories.catalog import CategoryRepository
from app.repositories.sources import InputSourceRepository
from app.schemas.input_contract import InputContract
from app.services.input_sources import InputSourceService
from app.shared.urls import (
    canonical_dedupe_key,
    normalize_url,
    priority_for,
    sha256_hex,
)

CONTRACT_FIELDS = {
    "source_id",
    "source_type",
    "input_method",
    "priority",
    "category_id",
    "original_url",
    "canonical_url",
    "title",
    "description",
    "author",
    "publisher",
    "language",
    "thumbnail_url",
    "published_at",
    "content_updated_at",
    "raw_metadata",
    "raw_content",
    "discovery",
    "user_metadata",
    "timestamps",
    "processing_status",
    "error",
    "created_at",
    "updated_at",
}


def _ai_category(db: Session) -> Category:
    category = CategoryRepository(db).get_by_slug("ai")
    assert category is not None
    return category


def _web_source(db: Session, *, dedupe_key: str | None) -> InputSource:
    return InputSource(
        source_type=SourceType.WEB.value,
        input_method=InputMethod.MANUAL.value,
        priority=1,
        category_id=_ai_category(db).id,
        canonical_url="https://example.com/unique",
        processing_status=SourceProcessingStatus.PENDING.value,
        dedupe_key=dedupe_key,
    )


# --- URL normalization -------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("HTTPS://Example.COM:443/Path/?utm_source=news&b=2&a=1#section", "https://example.com/Path/?a=1&b=2"),
        ("http://example.com:80", "http://example.com/"),
        ("https://example.com:8443/article", "https://example.com:8443/article"),
        ("https://example.com/a?ref=feed&source=rss&fbclid=x&gclid=y&keep=1", "https://example.com/a?keep=1"),
        ("https://example.com/Path/To/Page", "https://example.com/Path/To/Page"),
        ("https://example.com/a?utm_campaign=spring", "https://example.com/a"),
        ("https://example.com/a#fragment", "https://example.com/a"),
        ("https://example.com", "https://example.com/"),
    ],
)
def test_normalize_url_produces_stable_canonical_form(raw: str, expected: str) -> None:
    assert normalize_url(raw) == expected


def test_normalize_url_is_idempotent_and_ignores_empty_input() -> None:
    canonical = normalize_url("HTTPS://Example.COM:443/Path/?utm_medium=x&z=1&a=2#frag")
    assert normalize_url(canonical) == canonical
    assert normalize_url("") == ""
    assert normalize_url("   ") == ""
    # Input without a scheme and authority cannot be safely rebuilt.
    assert normalize_url("//example.com/path") == "//example.com/path"
    assert normalize_url("mailto:someone@example.com") == "mailto:someone@example.com"


# --- Dedupe keys -------------------------------------------------------------


def test_dedupe_key_for_youtube_uses_video_id() -> None:
    assert canonical_dedupe_key(SourceType.YOUTUBE.value, video_id="dQw4w9WgXcQ") == "youtube:dQw4w9WgXcQ"
    assert canonical_dedupe_key(SourceType.YOUTUBE.value, video_id="dQw4w9WgXcQ", url="https://youtu.be/x") == (
        "youtube:dQw4w9WgXcQ"
    )


def test_dedupe_key_for_web_uses_normalized_url() -> None:
    key = canonical_dedupe_key(
        SourceType.WEB.value,
        url="HTTPS://Example.com:443/post?utm_source=feed&b=2&a=1#comments",
    )
    assert key == "web:https://example.com/post?a=1&b=2"


def test_dedupe_key_for_rss_prefers_item_id_and_falls_back_to_url() -> None:
    assert canonical_dedupe_key(SourceType.RSS.value, item_id="guid-1", url="https://example.com/x") == "rss:guid-1"
    assert (
        canonical_dedupe_key(SourceType.RSS.value, url="HTTPS://Example.com/x?ref=rss") == "web:https://example.com/x"
    )


def test_dedupe_key_for_pdf_and_text_use_sha256() -> None:
    pdf_digest = sha256_hex(b"%PDF-1.7 content")
    assert canonical_dedupe_key(SourceType.PDF.value, sha256=pdf_digest) == f"pdf:{pdf_digest}"

    text_digest = sha256_hex("متن آزمایشی")
    assert canonical_dedupe_key(SourceType.TEXT.value, sha256=text_digest, category_slug="ai") == (
        f"text:ai:{text_digest}"
    )
    # The category is part of the identity: the same text in another category is distinct.
    assert canonical_dedupe_key(SourceType.TEXT.value, sha256=text_digest, category_slug="academic") == (
        f"text:academic:{text_digest}"
    )


@pytest.mark.parametrize(
    ("source_type", "kwargs"),
    [
        (SourceType.YOUTUBE.value, {"url": "https://youtu.be/abc"}),
        (SourceType.WEB.value, {}),
        (SourceType.RSS.value, {}),
        (SourceType.PDF.value, {"url": "https://example.com/file.pdf"}),
        (SourceType.TEXT.value, {"sha256": sha256_hex("text")}),
    ],
)
def test_dedupe_key_is_none_when_identity_input_is_missing(
    source_type: str,
    kwargs: dict[str, str],
) -> None:
    assert canonical_dedupe_key(source_type, **kwargs) is None


def test_dedupe_key_rejects_unknown_source_type() -> None:
    with pytest.raises(ValueError):
        canonical_dedupe_key("reddit", url="https://example.com/x")


# --- Priority ----------------------------------------------------------------


def test_priority_for_manual_and_automated() -> None:
    assert priority_for(InputMethod.MANUAL.value) == 1
    assert priority_for(InputMethod.AUTOMATED.value) == 2
    with pytest.raises(ValueError):
        priority_for("scheduled")


# --- Persistence -------------------------------------------------------------


def test_input_source_tables_are_created(db: Session) -> None:
    tables = set(inspect(db.get_bind()).get_table_names())
    assert {
        "input_sources",
        "category_discovery_settings",
        "rss_feeds",
        "source_discovery_runs",
    }.issubset(tables)


def test_create_web_source_persists_pending_manual_contract(db: Session, seeded) -> None:
    category = _ai_category(db)
    service = InputSourceService(db)
    url = "https://example.com/article?utm_source=newsletter"
    dedupe_key = canonical_dedupe_key(SourceType.WEB.value, url=url)

    outcome = service.ingest(
        source_type=SourceType.WEB.value,
        input_method=InputMethod.MANUAL.value,
        category=category,
        dedupe_key=dedupe_key,
        original_url=url,
        canonical_url=normalize_url(url),
        title="An article",
        description="About testing",
        language="en",
        raw_metadata={"provider": "test"},
        raw_content={"text": "Body", "content_available": True},
        user_metadata={"note": "first", "tags": ["alpha"]},
    )

    assert outcome.deduplicated is False
    assert outcome.upgraded is False
    source = outcome.source
    assert source.priority == 1
    assert source.processing_status == SourceProcessingStatus.PENDING.value
    # The original URL is stored verbatim, never replaced by the canonical form.
    assert source.original_url == url
    assert source.canonical_url == "https://example.com/article"

    contract = service.build_contract(source)
    payload = contract.model_dump(mode="json")
    assert set(payload) == CONTRACT_FIELDS
    assert payload["source_id"] == str(source.id)
    assert payload["timestamps"]["submitted_at"] is not None
    assert payload["timestamps"]["discovered_at"] is None
    assert payload["discovery"] == {
        "discovery_method": None,
        "discovery_run_id": None,
        "matched_keywords": [],
    }
    assert payload["user_metadata"] == {"note": "first", "tags": ["alpha"]}
    # Every ingested source carries the duplicate verdict alongside the provider
    # metadata supplied by the caller.
    assert payload["raw_metadata"]["provider"] == "test"
    assert payload["raw_metadata"]["duplicate_check"]["status"] in {
        "unique",
        "allowed_with_note",
        "forbidden",
    }
    assert payload["raw_content"] == {"text": "Body", "content_available": True}
    assert payload["processing_status"] == "pending"
    assert payload["error"] is None


def test_duplicate_automated_ingest_returns_the_existing_source(db: Session, seeded) -> None:
    category = _ai_category(db)
    service = InputSourceService(db)
    dedupe_key = canonical_dedupe_key(SourceType.WEB.value, url="https://example.com/repeated")

    first = service.ingest(
        source_type=SourceType.WEB.value,
        input_method=InputMethod.AUTOMATED.value,
        category=category,
        dedupe_key=dedupe_key,
        canonical_url="https://example.com/repeated",
        title="First title",
        discovery={"discovery_method": "web_search", "discovery_run_id": None, "matched_keywords": ["ai"]},
    )
    second = service.ingest(
        source_type=SourceType.WEB.value,
        input_method=InputMethod.AUTOMATED.value,
        category=category,
        dedupe_key=dedupe_key,
        canonical_url="https://example.com/repeated",
        title="Second title",
    )

    assert first.deduplicated is False
    assert second.deduplicated is True
    assert second.upgraded is False
    assert second.source.id == first.source.id
    assert second.source.title == "First title"
    count = db.scalar(select(func.count()).select_from(InputSource).where(InputSource.dedupe_key == dedupe_key))
    assert count == 1


def test_manual_submission_promotes_automated_youtube_source(db: Session, seeded) -> None:
    category = _ai_category(db)
    service = InputSourceService(db)
    dedupe_key = canonical_dedupe_key(SourceType.YOUTUBE.value, video_id="vid-42")
    run_id = uuid.uuid4()
    discovery = {
        "discovery_method": "latest",
        "discovery_run_id": str(run_id),
        "matched_keywords": ["ai", "learning"],
    }

    automated = service.ingest(
        source_type=SourceType.YOUTUBE.value,
        input_method=InputMethod.AUTOMATED.value,
        category=category,
        dedupe_key=dedupe_key,
        canonical_url="https://www.youtube.com/watch?v=vid-42",
        title="Discovered video",
        discovered_at=datetime(2026, 11, 1, 10, tzinfo=UTC),
        raw_metadata={"video_id": "vid-42"},
        discovery=discovery,
        user_metadata={"tags": ["discovery"]},
    )
    assert automated.source.priority == 2
    assert automated.source.input_method == InputMethod.AUTOMATED.value
    source_id = automated.source.id

    promoted = service.ingest(
        source_type=SourceType.YOUTUBE.value,
        input_method=InputMethod.MANUAL.value,
        category=category,
        dedupe_key=dedupe_key,
        canonical_url="https://www.youtube.com/watch?v=vid-42",
        title="Manual retitle",
        user_metadata={"note": "manual note", "tags": ["manual", "discovery"]},
    )

    assert promoted.source.id == source_id
    assert promoted.deduplicated is True
    assert promoted.upgraded is True
    assert promoted.source.input_method == InputMethod.MANUAL.value
    assert promoted.source.priority == 1
    assert promoted.source.submitted_at is not None
    assert promoted.source.processing_status == SourceProcessingStatus.PENDING.value
    assert promoted.source.user_metadata["note"] == "manual note"
    assert promoted.source.user_metadata["tags"] == ["discovery", "manual"]
    # Discovery context survives the promotion as an append-only audit trail.
    assert promoted.source.raw_metadata["discovery_history"] == [discovery]
    assert promoted.source.raw_metadata["video_id"] == "vid-42"
    assert promoted.source.discovery == {}
    count = db.scalar(select(func.count()).select_from(InputSource).where(InputSource.dedupe_key == dedupe_key))
    assert count == 1


def test_automated_ingest_does_not_downgrade_a_manual_source(db: Session, seeded) -> None:
    category = _ai_category(db)
    service = InputSourceService(db)
    dedupe_key = canonical_dedupe_key(SourceType.WEB.value, url="https://example.com/manual-first")

    manual = service.ingest(
        source_type=SourceType.WEB.value,
        input_method=InputMethod.MANUAL.value,
        category=category,
        dedupe_key=dedupe_key,
        canonical_url="https://example.com/manual-first",
        title="Submitted by an operator",
        user_metadata={"note": "keep me", "tags": ["manual"]},
    )
    submitted_at = manual.source.submitted_at
    assert submitted_at is not None

    automated = service.ingest(
        source_type=SourceType.WEB.value,
        input_method=InputMethod.AUTOMATED.value,
        category=category,
        dedupe_key=dedupe_key,
        canonical_url="https://example.com/manual-first",
        title="Discovered later",
        discovery={"discovery_method": "web_search", "discovery_run_id": None, "matched_keywords": ["ai"]},
    )

    assert automated.deduplicated is True
    assert automated.upgraded is False
    assert automated.source.id == manual.source.id
    assert automated.source.input_method == InputMethod.MANUAL.value
    assert automated.source.priority == 1
    assert automated.source.submitted_at == submitted_at
    assert automated.source.title == "Submitted by an operator"
    assert automated.source.user_metadata == {"note": "keep me", "tags": ["manual"]}
    assert automated.source.discovery == {}


def test_unique_dedupe_key_is_enforced_by_the_database(db: Session, seeded) -> None:
    repository = InputSourceRepository(db)
    dedupe_key = "youtube:unique-constraint"

    repository.add(_web_source(db, dedupe_key=dedupe_key))
    db.commit()

    with pytest.raises(IntegrityError):
        repository.add(_web_source(db, dedupe_key=dedupe_key))
    db.rollback()

    count = db.scalar(select(func.count()).select_from(InputSource).where(InputSource.dedupe_key == dedupe_key))
    assert count == 1
    # A null dedupe key is allowed more than once; only real identities are unique.
    repository.add(_web_source(db, dedupe_key=None))
    repository.add(_web_source(db, dedupe_key=None))
    db.commit()
    assert db.scalar(select(func.count()).select_from(InputSource)) == 3


def test_contract_round_trips_from_a_persisted_row(db: Session, seeded) -> None:
    category = _ai_category(db)
    service = InputSourceService(db)
    source = service.ingest(
        source_type=SourceType.WEB.value,
        input_method=InputMethod.AUTOMATED.value,
        category=category,
        dedupe_key=canonical_dedupe_key(SourceType.WEB.value, url="https://example.com/round-trip"),
        canonical_url="https://example.com/round-trip",
        discovery={"discovery_method": "web_search", "discovery_run_id": None, "matched_keywords": []},
    ).source

    stored = db.get(InputSource, source.id)
    assert stored is not None
    contract = InputContract.from_model(stored)
    assert contract.source_id == stored.id
    assert contract.timestamps.discovered_at is not None
    assert contract.timestamps.submitted_at is None
    assert contract.discovery["discovery_method"] == "web_search"
