"""PDF text extraction backed by pypdf."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from pypdf import PdfReader
from pypdf.errors import PdfReadError

logger = logging.getLogger(__name__)


@dataclass
class PdfExtractionResult:
    page_count: int
    text: str
    text_page_count: int
    metadata: dict[str, Any] = field(default_factory=dict)
    success: bool = False
    error: str | None = None


class PdfTextExtractor:
    """Extract per-page text without ever raising on malformed input."""

    def extract(self, data: bytes) -> PdfExtractionResult:
        try:
            reader = PdfReader(BytesIO(data))
        except PdfReadError as exc:
            return PdfExtractionResult(
                page_count=0,
                text="",
                text_page_count=0,
                success=False,
                error=f"Invalid PDF file: {exc}",
            )
        except Exception as exc:  # pypdf raises several low-level errors
            logger.warning("pdf_open_failed", extra={"extra_fields": {"error": str(exc)}})
            return PdfExtractionResult(
                page_count=0,
                text="",
                text_page_count=0,
                success=False,
                error=f"Could not read PDF file: {exc}",
            )

        if reader.is_encrypted:
            return PdfExtractionResult(
                page_count=0,
                text="",
                text_page_count=0,
                success=False,
                error="PDF file is encrypted",
            )

        metadata = self._metadata(reader)
        pages: list[str] = []
        text_page_count = 0
        try:
            for page in reader.pages:
                page_text = (page.extract_text() or "").strip()
                if page_text:
                    text_page_count += 1
                pages.append(page_text)
        except Exception as exc:
            logger.warning("pdf_text_extraction_failed", extra={"extra_fields": {"error": str(exc)}})
            return PdfExtractionResult(
                page_count=len(reader.pages),
                text="\n\n".join(pages).strip(),
                text_page_count=text_page_count,
                metadata=metadata,
                success=False,
                error=f"Could not extract PDF text: {exc}",
            )

        return PdfExtractionResult(
            page_count=len(reader.pages),
            text="\n\n".join(pages).strip(),
            text_page_count=text_page_count,
            metadata=metadata,
            success=True,
            error=None,
        )

    @staticmethod
    def _metadata(reader: PdfReader) -> dict[str, Any]:
        metadata: dict[str, Any] = {}
        info = reader.metadata
        if info is None:
            return metadata
        title = getattr(info, "title", None)
        author = getattr(info, "author", None)
        if title:
            metadata["title"] = str(title).strip()
        if author:
            metadata["author"] = str(author).strip()
        return metadata


__all__ = ["PdfExtractionResult", "PdfTextExtractor"]
