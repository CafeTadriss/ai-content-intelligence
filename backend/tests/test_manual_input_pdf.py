"""Service-level tests for manual PDF input.

The fixtures build a tiny real PDF (Helvetica text content stream with a valid
cross-reference table) so pypdf performs genuine extraction without network or
external tools.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import BusinessRuleError
from app.models.catalog import Category
from app.models.sources import InputSource
from app.providers.storage.local import LocalFileStorage
from app.repositories.catalog import CategoryRepository
from app.schemas.sources import ManualPdfInput
from app.services.manual_input import ManualInputService
from app.shared.urls import sha256_hex


def _escape_pdf_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf(
    page_texts: list[str],
    *,
    title: str | None = None,
    author: str | None = None,
) -> bytes:
    """Return a minimal valid PDF whose pages contain simple text."""
    page_count = len(page_texts)
    page_object_numbers = [3 + index * 2 for index in range(page_count)]
    font_object_number = 3 + page_count * 2

    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        (
            f"<< /Type /Pages /Kids [{' '.join(f'{number} 0 R' for number in page_object_numbers)}] "
            f"/Count {page_count} >>"
        ).encode(),
    ]

    for index, text in enumerate(page_texts):
        content_object_number = page_object_numbers[index] + 1
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font_object_number} 0 R >> >> "
                f"/Contents {content_object_number} 0 R >>"
            ).encode()
        )
        stream = f"BT /F1 24 Tf 72 720 Td ({_escape_pdf_text(text)}) Tj ET".encode() if text else b""
        objects.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")

    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    trailer_extra = b""
    if title or author:
        info_parts: list[str] = []
        if title:
            info_parts.append(f"/Title ({_escape_pdf_text(title)})")
        if author:
            info_parts.append(f"/Author ({_escape_pdf_text(author)})")
        info_object_number = len(objects) + 1
        objects.append(("<< " + " ".join(info_parts) + " >>").encode())
        trailer_extra = f"/Info {info_object_number} 0 R".encode()

    header = b"%PDF-1.4\n"
    body = b""
    offsets: list[int] = []
    for number, payload in enumerate(objects, start=1):
        offsets.append(len(header) + len(body))
        body += f"{number} 0 obj\n".encode() + payload + b"\nendobj\n"

    xref_offset = len(header) + len(body)
    xref = b"xref\n0 " + str(len(objects) + 1).encode() + b"\n0000000000 65535 f \n"
    for offset in offsets:
        xref += f"{offset:010d} 00000 n \n".encode()
    trailer = (
        b"trailer\n<< /Size "
        + str(len(objects) + 1).encode()
        + b" /Root 1 0 R "
        + trailer_extra
        + b" >>\nstartxref\n"
        + str(xref_offset).encode()
        + b"\n%%EOF\n"
    )
    return header + body + xref + trailer


def _category(db: Session) -> Category:
    category = CategoryRepository(db).get_by_slug("ai")
    assert category is not None
    return category


def _settings(tmp_path: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "environment": "test",
        "storage_root": str(tmp_path / "storage"),
        "input_pdf_max_bytes": 20_971_520,
        "input_pdf_max_pages": 300,
    }
    values.update(overrides)
    return Settings(**values)


def _service(db: Session, *, settings: Settings, tmp_path: Path) -> ManualInputService:
    return ManualInputService(db, settings=settings, storage=LocalFileStorage(tmp_path / "storage"))


def test_pdf_with_text_is_stored_and_extracted(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    settings = _settings(tmp_path)
    service = _service(db, settings=settings, tmp_path=tmp_path)
    data = build_pdf(
        ["Hello from a real PDF page with extractable English text."],
        title="PDF title",
        author="PDF author",
    )

    outcome = service.ingest_pdf(
        data,
        filename="document.pdf",
        content_type="application/pdf",
        payload=ManualPdfInput(note="read", tags=["pdf"]),
        category=category,
    )
    source = outcome.source
    digest = sha256_hex(data)
    storage_key = f"documents/{datetime.now(UTC).year}/{digest}.pdf"

    assert outcome.deduplicated is False
    assert source.source_type == "pdf"
    assert source.original_url is None
    assert source.dedupe_key == f"pdf:{digest}"
    assert source.title == "PDF title"
    assert source.author == "PDF author"
    assert source.language == "en"
    assert source.processing_status == "success"
    assert "Hello from a real PDF page" in source.raw_content["text"]
    assert source.raw_content["extraction_method"] == "pdf_text"
    assert source.raw_content["content_available"] is True

    file_metadata = source.raw_metadata["file"]
    assert file_metadata["original_filename"] == "document.pdf"
    assert file_metadata["storage_key"] == storage_key
    assert file_metadata["mime_type"] == "application/pdf"
    assert file_metadata["file_size"] == len(data)
    assert file_metadata["page_count"] == 1
    assert file_metadata["sha256"] == digest
    assert file_metadata["text_page_count"] == 1
    assert file_metadata["pdf_title"] == "PDF title"
    assert LocalFileStorage(tmp_path / "storage").exists(storage_key)
    assert source.user_metadata == {"note": "read", "tags": ["pdf"]}


def test_pdf_title_falls_back_to_filename(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(db, settings=_settings(tmp_path), tmp_path=tmp_path)
    data = build_pdf(["Readable English PDF content."])

    outcome = service.ingest_pdf(
        data,
        filename="quarterly-report.pdf",
        content_type="application/pdf",
        payload=ManualPdfInput(),
        category=category,
    )

    assert outcome.source.title == "quarterly-report"


def test_scanned_pdf_without_text_is_kept(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(db, settings=_settings(tmp_path), tmp_path=tmp_path)
    data = build_pdf([""])

    outcome = service.ingest_pdf(
        data,
        filename="scanned.pdf",
        content_type="application/pdf",
        payload=ManualPdfInput(),
        category=category,
    )
    source = outcome.source

    assert source.processing_status == "no_extractable_text"
    assert source.error is not None
    assert source.error["stage"] == "extract"
    assert source.error["code"] == "no_text"
    assert source.error["retryable"] is False
    assert source.raw_content["content_available"] is False
    assert LocalFileStorage(tmp_path / "storage").exists(source.raw_metadata["file"]["storage_key"])


def test_oversized_pdf_is_rejected_before_storage(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(db, settings=_settings(tmp_path, input_pdf_max_bytes=8), tmp_path=tmp_path)
    data = b"%PDF-1.4" + b"x" * 100

    with pytest.raises(BusinessRuleError) as exc_info:
        service.ingest_pdf(
            data,
            filename="large.pdf",
            content_type="application/pdf",
            payload=ManualPdfInput(),
            category=category,
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.details["code"] == "file_too_large"
    assert not list((tmp_path / "storage").rglob("*.pdf"))


def test_pdf_with_too_many_pages_is_rejected_and_removed(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(db, settings=_settings(tmp_path, input_pdf_max_pages=1), tmp_path=tmp_path)
    data = build_pdf(["First page text.", "Second page text."])

    with pytest.raises(BusinessRuleError) as exc_info:
        service.ingest_pdf(
            data,
            filename="long.pdf",
            content_type="application/pdf",
            payload=ManualPdfInput(),
            category=category,
        )

    assert exc_info.value.status_code == 422
    assert exc_info.value.details["code"] == "too_many_pages"
    assert exc_info.value.details["message"].startswith("PDF has 2 pages")
    assert not list((tmp_path / "storage").rglob("*.pdf"))


def test_pdf_without_magic_bytes_is_rejected(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(db, settings=_settings(tmp_path), tmp_path=tmp_path)

    with pytest.raises(BusinessRuleError) as exc_info:
        service.ingest_pdf(
            b"not a pdf",
            filename="fake.pdf",
            content_type="application/pdf",
            payload=ManualPdfInput(),
            category=category,
        )

    assert exc_info.value.details["code"] == "invalid_format"


def test_same_pdf_twice_is_deduplicated(db: Session, seeded, tmp_path: Path) -> None:
    category = _category(db)
    service = _service(db, settings=_settings(tmp_path), tmp_path=tmp_path)
    data = build_pdf(["Duplicate detection for PDF files."])

    first = service.ingest_pdf(
        data,
        filename="same.pdf",
        content_type="application/pdf",
        payload=ManualPdfInput(),
        category=category,
    )
    second = service.ingest_pdf(
        data,
        filename="same-again.pdf",
        content_type="application/pdf",
        payload=ManualPdfInput(),
        category=category,
    )

    assert first.deduplicated is False
    assert second.deduplicated is True
    assert second.source.id == first.source.id
    assert db.scalar(select(func.count()).select_from(InputSource)) == 1
