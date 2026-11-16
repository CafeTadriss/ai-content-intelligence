"""Service-level tests for manual free-text input and batch isolation."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import BusinessRuleError
from app.models.catalog import Category
from app.models.sources import InputSource
from app.repositories.catalog import CategoryRepository
from app.schemas.sources import ManualTextInput
from app.services.manual_input import ManualInputService
from app.shared.text import normalize_text
from app.shared.urls import sha256_hex


def _category(db: Session) -> Category:
    category = CategoryRepository(db).get_by_slug("ai")
    assert category is not None
    return category


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {"environment": "test", "storage_root": str(tmp_path)}
    values.update(overrides)
    return Settings(**values)


def test_text_normalization_preserves_paragraphs(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = ManualInputService(db, settings=_settings(tmp_path))
    raw = "  First paragraph.\r\n\r\n\r\n\r\nSecond paragraph.\r\n  \r\nThird line.  "

    outcome = service.ingest_text(
        ManualTextInput(text=raw, category_id=category.id, title="Notes", note="manual", tags=["draft"]),
        category,
    )
    source = outcome.source

    expected_normalized = "First paragraph.\n\nSecond paragraph.\n\nThird line."
    assert normalize_text(raw) == expected_normalized
    assert source.raw_content["text"] == raw.strip()
    assert source.raw_content["text"].startswith("First paragraph.\r\n")
    assert source.raw_content["normalized_text"] == expected_normalized
    assert source.raw_content["text"] != source.raw_content["normalized_text"]
    assert source.raw_content["statistics"] == {
        "character_count": len(raw.strip()),
        "word_count": 6,
    }
    assert source.raw_content["extraction_method"] == "user_text"
    assert source.raw_content["content_available"] is True
    assert source.language == "en"
    assert source.title == "Notes"
    assert source.processing_status == "success"
    # Ingestion annotates every source with the vector duplicate verdict; the
    # provider fields stay unchanged.
    assert source.raw_metadata["provider"] == "manual_text"
    assert source.raw_metadata["submitted_language"] == "en"
    assert source.raw_metadata["duplicate_check"]["status"] in {"unique", "allowed_with_note", "forbidden"}
    assert source.dedupe_key == f"text:ai:{sha256_hex(expected_normalized)}"
    assert source.submitted_at is not None


def test_text_without_normalization_difference_omits_normalized_copy(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = ManualInputService(db, settings=_settings(tmp_path))

    outcome = service.ingest_text(
        ManualTextInput(text="One two three", category_id=category.id),
        category,
    )

    assert outcome.source.raw_content["text"] == "One two three"
    assert "normalized_text" not in outcome.source.raw_content
    assert outcome.source.raw_content["statistics"] == {"character_count": 13, "word_count": 3}


def test_empty_text_is_rejected(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = ManualInputService(db, settings=_settings(tmp_path))

    with pytest.raises(BusinessRuleError) as exc_info:
        service.ingest_text(ManualTextInput(text="   \n\t  ", category_id=category.id), category)

    assert exc_info.value.status_code == 422
    assert exc_info.value.details["code"] == "empty_text"


def test_text_length_limit_reports_actual_length(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = ManualInputService(db, settings=_settings(tmp_path, input_text_max_chars=10))

    with pytest.raises(BusinessRuleError) as exc_info:
        service.ingest_text(ManualTextInput(text="abcdefghijk", category_id=category.id), category)

    assert exc_info.value.status_code == 422
    assert exc_info.value.details["code"] == "text_too_long"
    assert exc_info.value.details["length"] == 11
    assert "11" in exc_info.value.message


def test_identical_normalized_text_is_deduplicated(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = ManualInputService(db, settings=_settings(tmp_path))

    first = service.ingest_text(
        ManualTextInput(text="Same normalized text.", category_id=category.id),
        category,
    )
    second = service.ingest_text(
        ManualTextInput(text="\n\nSame normalized text.\n\n", category_id=category.id),
        category,
    )

    assert first.deduplicated is False
    assert second.deduplicated is True
    assert second.source.id == first.source.id
    count = db.scalar(select(func.count()).select_from(InputSource))
    assert count == 1


def test_batch_isolates_item_failures(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = ManualInputService(db, settings=_settings(tmp_path))
    items = [
        ManualTextInput(text="First valid text.", category_id=category.id),
        ManualTextInput(text="   ", category_id=category.id),
        ManualTextInput(text="Second valid text.", category_id=category.id),
    ]

    response = service.ingest_texts(items, category_by_id={category.id: category})

    assert response.created == 2
    assert response.duplicates == 0
    assert response.failed == 1
    assert [item.index for item in response.items] == [0, 1, 2]
    assert response.items[0].success is True
    assert response.items[0].source is not None
    assert response.items[1].success is False
    assert response.items[1].source is None
    assert response.items[1].error is not None
    assert "empty" in response.items[1].error.lower()
    assert response.items[2].success is True
    assert db.scalar(select(func.count()).select_from(InputSource)) == 2


def test_batch_enforces_configured_limit(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = ManualInputService(db, settings=_settings(tmp_path, input_text_batch_limit=2))
    items = [ManualTextInput(text=f"Valid text number {index}.", category_id=category.id) for index in range(3)]

    with pytest.raises(BusinessRuleError) as exc_info:
        service.ingest_texts(items, category_by_id={category.id: category})

    assert exc_info.value.status_code == 422
    assert exc_info.value.details["code"] == "batch_limit_exceeded"


def test_batch_reports_unknown_category_per_item(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = ManualInputService(db, settings=_settings(tmp_path))
    items = [ManualTextInput(text="Valid text for batch.", category_id=category.id)]

    response = service.ingest_texts(items, category_by_id={})

    assert response.created == 0
    assert response.failed == 1
    assert response.items[0].success is False
