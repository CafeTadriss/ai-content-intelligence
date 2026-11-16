"""Manual input orchestration for web, YouTube, free text and PDF sources.

The service normalizes every input into the shared Input Contract and delegates
persistence, deduplication and manual-priority promotion to
:class:`~app.services.input_sources.InputSourceService`. Provider adapters are
constructed lazily and only when the corresponding input type is used, so a
missing YouTube key never affects web, text or PDF submissions.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AppError, BusinessRuleError, NotFoundError, ProviderError
from app.models.catalog import Category
from app.models.enums import InputMethod, SourceProcessingStatus, SourceType
from app.models.sources import InputSource
from app.providers.extraction.base import ExtractionResult
from app.providers.extraction.trafilatura import TrafilaturaExtractor
from app.providers.fetch.safe_http import FetchError, SafeWebFetcher
from app.providers.pdf.extractor import PdfTextExtractor
from app.providers.storage.base import FileStorage
from app.providers.storage.local import LocalFileStorage
from app.providers.web.metadata import WebMetadata, WebMetadataExtractor
from app.providers.youtube.base import YouTubeChannel, YouTubeVideo
from app.providers.youtube.data_api import YouTubeDataApiProvider
from app.providers.youtube.oembed import YouTubeOEmbedProvider
from app.providers.youtube.urls import parse_youtube_video_id, youtube_watch_url
from app.repositories.catalog import CategoryRepository
from app.repositories.sources import InputSourceRepository
from app.schemas.input_contract import InputContract
from app.schemas.sources import (
    InputSourceStats,
    ManualTextBatchResponse,
    ManualTextBatchResultItem,
    ManualTextInput,
    ManualWebInput,
    ManualYouTubeInput,
)
from app.services.input_sources import IngestOutcome, InputSourceService
from app.shared.language import detect_language
from app.shared.text import character_count, count_words, normalize_text
from app.shared.urls import canonical_dedupe_key, normalize_url, sha256_hex

logger = logging.getLogger(__name__)

_PDF_CONTENT_TYPES = {"application/pdf", "application/x-pdf", "application/octet-stream"}
_UNAVAILABLE_HTTP_CODES = {401, 403, 404, 410}
_YOUTUBE_STATISTIC_KEYS = ("view_count", "like_count", "comment_count", "favorite_count")
_HTTP_STATUS_PATTERN = re.compile(r"HTTP\s+(\d{3})")

_PREPARED_FIELDS = (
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
    "user_metadata",
    "processing_status",
    "error",
)


def _cap(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned[:limit] if cleaned else None


def _error(stage: str, code: str, message: str, *, retryable: bool) -> dict[str, Any]:
    return {"stage": stage, "code": code, "message": message, "retryable": retryable}


def _provider_error_payload(exc: ProviderError, *, stage: str = "provider") -> dict[str, Any]:
    return _error(
        stage,
        exc.code,
        exc.message,
        retryable=exc.code == "youtube_unavailable",
    )


def _statistics_block(video: YouTubeVideo | None) -> dict[str, int | None]:
    statistics = video.statistics if video else {}
    return {key: statistics.get(key) for key in _YOUTUBE_STATISTIC_KEYS}


class ManualInputService:
    """Orchestrate the four manual input types."""

    def __init__(
        self,
        db: Session,
        *,
        settings: Settings | None = None,
        fetcher: Any = None,
        extractor: Any = None,
        web_metadata: Any = None,
        youtube: Any = None,
        oembed: Any = None,
        pdf: Any = None,
        storage: FileStorage | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.input_sources = InputSourceService(db)
        self.sources = InputSourceRepository(db)
        self.categories = CategoryRepository(db)
        self._fetcher = fetcher
        self._extractor = extractor
        self._web_metadata = web_metadata
        self._youtube = youtube
        self._oembed = oembed
        self._pdf = pdf
        self._storage = storage

    # -- provider resolution (lazy, only when used) ------------------------

    def _resolve_fetcher(self) -> Any:
        if self._fetcher is None:
            self._fetcher = SafeWebFetcher(settings=self.settings)
        return self._fetcher

    def _resolve_extractor(self) -> Any:
        if self._extractor is None:
            self._extractor = TrafilaturaExtractor()
        return self._extractor

    def _resolve_web_metadata(self) -> Any:
        if self._web_metadata is None:
            self._web_metadata = WebMetadataExtractor()
        return self._web_metadata

    def _resolve_pdf(self) -> Any:
        if self._pdf is None:
            self._pdf = PdfTextExtractor()
        return self._pdf

    def _resolve_storage(self) -> FileStorage:
        if self._storage is None:
            self._storage = LocalFileStorage(self.settings.storage_root)
        return self._storage

    def _resolve_youtube(self) -> Any:
        if self._youtube is not None:
            return self._youtube
        api_key = self.settings.youtube_api_key
        if not api_key or not api_key.get_secret_value().strip():
            return None
        self._youtube = YouTubeDataApiProvider(
            api_key,
            self.settings.youtube_api_base_url,
            self.settings.youtube_timeout_seconds,
            proxy_url=self.settings.youtube_proxy_url or None,
        )
        return self._youtube

    def _resolve_oembed(self) -> Any:
        if self._oembed is None:
            self._oembed = YouTubeOEmbedProvider(
                self.settings.youtube_oembed_url,
                self.settings.youtube_timeout_seconds,
                proxy_url=self.settings.youtube_proxy_url or None,
            )
        return self._oembed

    # -- query helpers -----------------------------------------------------

    def build_contract(self, source: InputSource) -> InputContract:
        return self.input_sources.build_contract(source)

    def list_sources(self, **filters: Any) -> tuple[list[InputSource], int]:
        return self.sources.list(**filters)

    def get_source(self, source_id: uuid.UUID) -> InputSource | None:
        return self.sources.get(source_id)

    def stats(self) -> InputSourceStats:
        return InputSourceStats(**self.sources.stats())

    # -- web ---------------------------------------------------------------

    def ingest_web(self, payload: ManualWebInput, category: Category) -> IngestOutcome:
        prepared = self._prepare_web(payload)
        return self.input_sources.ingest(category=category, **prepared)

    def _prepare_web(self, payload: ManualWebInput) -> dict[str, Any]:
        fetcher = self._resolve_fetcher()
        try:
            fetcher.validate_url(payload.url)
        except FetchError as exc:
            raise BusinessRuleError(
                f"URL is not allowed: {exc}",
                details=_error("fetch", "invalid_url", str(exc), retryable=False),
            ) from None

        try:
            result = fetcher.fetch(payload.url)
        except FetchError as exc:
            return self._web_failure_prepared(payload, exc)

        html = result.text or ""

        metadata = WebMetadata()
        try:
            metadata = self._resolve_web_metadata().extract(html, url=result.final_url or payload.url)
        except Exception as exc:
            logger.warning(
                "web_metadata_extraction_failed",
                extra={"extra_fields": {"url": payload.url, "error": type(exc).__name__}},
            )

        try:
            extraction = self._resolve_extractor().extract(html, url=result.final_url or payload.url)
        except Exception as exc:
            logger.warning(
                "web_text_extraction_failed",
                extra={"extra_fields": {"url": payload.url, "error": type(exc).__name__}},
            )
            extraction = ExtractionResult(
                text="",
                title=None,
                method="unavailable",
                success=False,
                error="Text extraction failed",
            )

        text = (extraction.text or "").strip()[: self.settings.input_web_max_text_chars]
        extraction_method = extraction.method or "unknown"
        language = detect_language(text) or detect_language(f"{metadata.title or ''} {metadata.description or ''}")

        canonical_url = normalize_url(metadata.canonical_url) if metadata.canonical_url else None
        if not canonical_url:
            canonical_url = normalize_url(result.final_url or payload.url) or None

        title = (
            _cap(payload.title, 500) or _cap(metadata.title, 500) or _cap(extraction.title, 500) or "Untitled source"
        )

        raw_metadata: dict[str, Any] = {
            "provider": "web",
            "content_type": result.content_type,
            "status_code": result.status_code,
            "fetch_final_url": result.final_url,
            "extraction_method": extraction_method,
            "canonical_source": canonical_url,
        }
        raw_metadata.update(self._maybe_store_raw_html(html, payload.url))

        raw_content = self._content_block(text, extraction_method)

        any_metadata = any(
            [
                metadata.title,
                metadata.description,
                metadata.author,
                metadata.publisher,
                metadata.published_at,
                metadata.thumbnail_url,
                metadata.canonical_url,
            ]
        )
        if text:
            status = SourceProcessingStatus.SUCCESS.value
            error = None
        elif any_metadata:
            status = SourceProcessingStatus.PARTIAL_SUCCESS.value
            error = None
        else:
            status = SourceProcessingStatus.UNAVAILABLE.value
            error = _error(
                "extract",
                "no_content",
                "No extractable text or metadata was found",
                retryable=False,
            )

        return {
            "source_type": SourceType.WEB.value,
            "input_method": InputMethod.MANUAL.value,
            "dedupe_key": canonical_dedupe_key(SourceType.WEB.value, url=canonical_url or payload.url),
            "original_url": payload.url,
            "canonical_url": canonical_url,
            "title": _cap(title, 500),
            "description": metadata.description,
            "author": _cap(metadata.author, 255),
            "publisher": _cap(metadata.publisher, 255),
            "language": language,
            "thumbnail_url": metadata.thumbnail_url,
            "published_at": metadata.published_at,
            "content_updated_at": metadata.updated_at,
            "raw_metadata": raw_metadata,
            "raw_content": raw_content,
            "user_metadata": self._user_metadata(payload),
            "processing_status": status,
            "error": error,
        }

    def _web_failure_prepared(
        self,
        payload: ManualWebInput,
        exc: FetchError,
    ) -> dict[str, Any]:
        message = str(exc)
        lowered = message.lower()

        if "not allowed" in lowered or "private" in lowered:
            raise BusinessRuleError(
                f"URL is not allowed: {message}",
                details=_error("fetch", "invalid_url", message, retryable=False),
            )

        status_code_match = _HTTP_STATUS_PATTERN.search(message)
        status_code = int(status_code_match.group(1)) if status_code_match else None

        if status_code in _UNAVAILABLE_HTTP_CODES:
            status = SourceProcessingStatus.UNAVAILABLE.value
            code = f"http_{status_code}"
            retryable = False
        elif "timed out" in lowered:
            status = SourceProcessingStatus.FAILED.value
            code = "timeout"
            retryable = True
        else:
            status = SourceProcessingStatus.FAILED.value
            code = "fetch_failed"
            retryable = True

        canonical_url = normalize_url(payload.url) or None
        raw_content = self._content_block("", "unavailable")
        return {
            "source_type": SourceType.WEB.value,
            "input_method": InputMethod.MANUAL.value,
            "dedupe_key": canonical_dedupe_key(SourceType.WEB.value, url=canonical_url or payload.url),
            "original_url": payload.url,
            "canonical_url": canonical_url,
            "title": _cap(payload.title, 500),
            "description": None,
            "author": None,
            "publisher": None,
            "language": None,
            "thumbnail_url": None,
            "published_at": None,
            "content_updated_at": None,
            "raw_metadata": {
                "provider": "web",
                "content_type": None,
                "status_code": status_code,
                "fetch_final_url": None,
                "extraction_method": "unavailable",
                "canonical_source": canonical_url,
            },
            "raw_content": raw_content,
            "user_metadata": self._user_metadata(payload),
            "processing_status": status,
            "error": _error("fetch", code, message, retryable=retryable),
        }

    def _maybe_store_raw_html(self, html: str, url: str) -> dict[str, Any]:
        if not self.settings.input_store_raw_html or not html:
            return {}
        payload = html.encode("utf-8")
        key = f"raw/{datetime.now(UTC).year}/{sha256_hex(payload)}.html"
        try:
            stored = self._resolve_storage().save(key, payload, content_type="text/html")
        except Exception as exc:
            logger.warning(
                "raw_html_storage_failed",
                extra={"extra_fields": {"url": url, "error": type(exc).__name__}},
            )
            return {}
        return {"raw_html_key": stored.key}

    # -- youtube -----------------------------------------------------------

    def ingest_youtube(self, payload: ManualYouTubeInput, category: Category) -> IngestOutcome:
        prepared = self._prepare_youtube(payload)
        return self.input_sources.ingest(category=category, **prepared)

    def _prepare_youtube(self, payload: ManualYouTubeInput) -> dict[str, Any]:
        video_id = parse_youtube_video_id(payload.url)
        if video_id is None:
            raise BusinessRuleError(
                "URL is not a valid YouTube video URL",
                details=_error("validation", "invalid_youtube_url", "Unsupported YouTube URL form", retryable=False),
            )

        provider = self._resolve_youtube()
        fallback_enabled = bool(self.settings.youtube_oembed_fallback)
        video: YouTubeVideo | None = None
        channel: YouTubeChannel | None = None
        oembed: dict[str, Any] = {}
        oembed_used = False
        quota_units = 0
        provider_error: ProviderError | None = None
        metadata_status = "success"

        if provider is not None:
            try:
                videos = provider.get_videos([video_id])
                quota_units += int(getattr(provider, "last_quota_units", 0) or 0)
                video = videos.get(video_id)
            except ProviderError as exc:
                if exc.code == "youtube_not_found":
                    return self._youtube_prepared(
                        payload,
                        video_id,
                        video=None,
                        channel=None,
                        oembed={},
                        oembed_used=False,
                        quota_units=quota_units,
                        metadata_status=SourceProcessingStatus.UNAVAILABLE.value,
                        error=_error(
                            "provider",
                            "youtube_not_found",
                            "The YouTube video is unavailable, private or deleted",
                            retryable=False,
                        ),
                    )
                provider_error = exc
                metadata_status = SourceProcessingStatus.PARTIAL_SUCCESS.value

            if provider_error is None and video is None:
                return self._youtube_prepared(
                    payload,
                    video_id,
                    video=None,
                    channel=None,
                    oembed={},
                    oembed_used=False,
                    quota_units=quota_units,
                    metadata_status=SourceProcessingStatus.UNAVAILABLE.value,
                    error=_error(
                        "provider",
                        "youtube_not_found",
                        "The YouTube video is unavailable, private or deleted",
                        retryable=False,
                    ),
                )

            if provider_error is None and video is not None and video.channel_id:
                try:
                    channels = provider.get_channels([video.channel_id])
                    quota_units += int(getattr(provider, "last_quota_units", 0) or 0)
                    channel = channels.get(video.channel_id)
                except ProviderError as exc:
                    provider_error = exc
                    metadata_status = SourceProcessingStatus.PARTIAL_SUCCESS.value

            if provider_error is not None:
                if not fallback_enabled:
                    return self._youtube_prepared(
                        payload,
                        video_id,
                        video=video,
                        channel=channel,
                        oembed={},
                        oembed_used=False,
                        quota_units=quota_units,
                        metadata_status=SourceProcessingStatus.FAILED.value,
                        error=_provider_error_payload(provider_error),
                    )
                oembed = self._resolve_oembed().lookup(payload.url) or {}
                oembed_used = True

        if provider is None:
            # Without an API key the public oEmbed endpoint is the only source.
            oembed = self._resolve_oembed().lookup(payload.url) or {}
            oembed_used = True
            metadata_status = SourceProcessingStatus.PARTIAL_SUCCESS.value

        if video is None and not oembed:
            return self._youtube_prepared(
                payload,
                video_id,
                video=None,
                channel=None,
                oembed={},
                oembed_used=oembed_used,
                quota_units=quota_units,
                metadata_status=SourceProcessingStatus.UNAVAILABLE.value,
                error=_error(
                    "provider",
                    "youtube_unavailable",
                    "YouTube metadata could not be retrieved",
                    retryable=True,
                ),
            )

        error = _provider_error_payload(provider_error) if provider_error is not None else None
        return self._youtube_prepared(
            payload,
            video_id,
            video=video,
            channel=channel,
            oembed=oembed,
            oembed_used=oembed_used,
            quota_units=quota_units,
            metadata_status=metadata_status,
            error=error,
        )

    def _youtube_prepared(
        self,
        payload: ManualYouTubeInput,
        video_id: str,
        *,
        video: YouTubeVideo | None,
        channel: YouTubeChannel | None,
        oembed: dict[str, Any],
        oembed_used: bool,
        quota_units: int,
        metadata_status: str,
        error: dict[str, Any] | None,
    ) -> dict[str, Any]:
        oembed_title = _cap(oembed.get("title"), 500)
        oembed_author = _cap(oembed.get("author_name"), 255)
        oembed_author_url = _cap(oembed.get("author_url"), 2048)
        oembed_thumbnail = _cap(oembed.get("thumbnail_url"), 2048)

        title = (
            _cap(payload.title, 500) or _cap(video.title if video else None, 500) or oembed_title or "Untitled source"
        )
        description = video.description if video else None

        channel_id = (video.channel_id if video else None) or None
        channel_title = (
            (channel.title if channel else None) or (video.channel_title if video else None) or oembed_author
        )
        channel_url = (
            (f"https://www.youtube.com/channel/{channel_id}" if channel_id else None)
            or (video.channel_url if video else None)
            or oembed_author_url
        )
        subscriber_count = channel.subscriber_count if channel else None

        statistics = _statistics_block(video)
        duration_iso = video.duration_iso if video else None
        duration_seconds = video.duration_seconds if video else None
        published_at = video.published_at if video else None
        thumbnail_url = (video.thumbnail_url if video else None) or oembed_thumbnail
        language = (video.default_language if video else None) or detect_language(f"{title or ''} {description or ''}")

        raw_metadata: dict[str, Any] = {
            "provider": "youtube",
            "video_id": video_id,
            "channel": {
                "channel_id": channel_id,
                "title": channel_title,
                "url": channel_url,
                "subscriber_count": subscriber_count,
            },
            "duration": duration_iso,
            "duration_seconds": duration_seconds,
            "statistics": statistics,
            "statistics_captured_at": datetime.now(UTC).isoformat(),
            "metadata_status": metadata_status,
            "oembed_used": oembed_used,
            "quota_units_estimated": quota_units,
        }

        if metadata_status == SourceProcessingStatus.UNAVAILABLE.value:
            status = SourceProcessingStatus.UNAVAILABLE.value
        elif metadata_status == SourceProcessingStatus.FAILED.value:
            status = SourceProcessingStatus.FAILED.value
        elif video is None or metadata_status == SourceProcessingStatus.PARTIAL_SUCCESS.value or error is not None:
            status = SourceProcessingStatus.PARTIAL_SUCCESS.value
        else:
            status = SourceProcessingStatus.SUCCESS.value

        raw_content = {
            "text": description or "",
            "content_available": bool(description),
            "extraction_method": "youtube_metadata",
            "statistics": {
                "character_count": character_count(description or ""),
                "word_count": count_words(description or ""),
            },
        }

        return {
            "source_type": SourceType.YOUTUBE.value,
            "input_method": InputMethod.MANUAL.value,
            "dedupe_key": canonical_dedupe_key(SourceType.YOUTUBE.value, video_id=video_id),
            "original_url": payload.url,
            "canonical_url": youtube_watch_url(video_id),
            "title": _cap(title, 500),
            "description": description,
            "author": _cap(channel_title, 255),
            "publisher": "YouTube",
            "language": language,
            "thumbnail_url": thumbnail_url,
            "published_at": published_at,
            "content_updated_at": None,
            "raw_metadata": raw_metadata,
            "raw_content": raw_content,
            "user_metadata": self._user_metadata(payload),
            "processing_status": status,
            "error": error,
        }

    # -- free text ---------------------------------------------------------

    def ingest_text(self, payload: ManualTextInput, category: Category) -> IngestOutcome:
        prepared = self._prepare_text(payload, category)
        return self.input_sources.ingest(category=category, **prepared)

    def _prepare_text(self, payload: ManualTextInput, category: Category) -> dict[str, Any]:
        raw_text = payload.text or ""
        trimmed = raw_text.strip()
        if not trimmed:
            raise BusinessRuleError(
                "Text cannot be empty",
                details=_error("validation", "empty_text", "Text must contain visible characters", retryable=False),
            )

        length = character_count(trimmed)
        maximum = self.settings.input_text_max_chars
        if length > maximum:
            details = _error(
                "validation",
                "text_too_long",
                f"Text has {length} characters; the maximum is {maximum}",
                retryable=False,
            )
            details.update({"length": length, "max": maximum})
            raise BusinessRuleError(
                f"Text is too long: {length} characters (maximum {maximum})",
                details=details,
            )

        normalized = normalize_text(raw_text)
        if not normalized:
            raise BusinessRuleError(
                "Text cannot be empty",
                details=_error("validation", "empty_text", "Text must contain visible characters", retryable=False),
            )

        language = detect_language(normalized)
        raw_content: dict[str, Any] = {
            "text": trimmed,
            "content_available": True,
            "statistics": {
                "character_count": character_count(trimmed),
                "word_count": count_words(trimmed),
            },
            "extraction_method": "user_text",
        }
        if normalized != trimmed:
            raw_content["normalized_text"] = normalized

        return {
            "source_type": SourceType.TEXT.value,
            "input_method": InputMethod.MANUAL.value,
            "dedupe_key": canonical_dedupe_key(
                SourceType.TEXT.value,
                sha256=sha256_hex(normalized),
                category_slug=category.slug,
            ),
            "original_url": None,
            "canonical_url": None,
            "title": _cap(payload.title, 500),
            "description": None,
            "author": None,
            "publisher": None,
            "language": language,
            "thumbnail_url": None,
            "published_at": None,
            "content_updated_at": None,
            "raw_metadata": {
                "provider": "manual_text",
                "submitted_language": language,
            },
            "raw_content": raw_content,
            "user_metadata": self._user_metadata(payload),
            "processing_status": SourceProcessingStatus.SUCCESS.value,
            "error": None,
        }

    def ingest_texts(
        self,
        items: list[ManualTextInput],
        *,
        category_by_id: Mapping[uuid.UUID, Category],
    ) -> ManualTextBatchResponse:
        limit = self.settings.input_text_batch_limit
        if len(items) > limit:
            raise BusinessRuleError(
                f"At most {limit} texts can be submitted in one batch",
                details=_error(
                    "validation",
                    "batch_limit_exceeded",
                    f"Received {len(items)} items; the maximum is {limit}",
                    retryable=False,
                ),
            )

        results: list[ManualTextBatchResultItem] = []
        created = 0
        duplicates = 0
        failed = 0

        for index, item in enumerate(items):
            try:
                category = category_by_id.get(item.category_id)
                if category is None:
                    raise BusinessRuleError(
                        "Category not found or inactive",
                        details=_error("validation", "category_not_found", "Unknown category", retryable=False),
                    )
                outcome = self.ingest_text(item, category)
            except AppError as exc:
                self.db.rollback()
                failed += 1
                results.append(ManualTextBatchResultItem(index=index, success=False, error=exc.message))
            except Exception:
                self.db.rollback()
                logger.exception("manual_text_batch_item_failed", extra={"extra_fields": {"index": index}})
                failed += 1
                results.append(ManualTextBatchResultItem(index=index, success=False, error="Unexpected error"))
            else:
                if outcome.deduplicated:
                    duplicates += 1
                else:
                    created += 1
                results.append(
                    ManualTextBatchResultItem(
                        index=index,
                        success=True,
                        source=self.build_contract(outcome.source),
                        deduplicated=outcome.deduplicated,
                        upgraded=outcome.upgraded,
                    )
                )

        return ManualTextBatchResponse(
            items=results,
            created=created,
            duplicates=duplicates,
            failed=failed,
        )

    # -- pdf ---------------------------------------------------------------

    def ingest_pdf(
        self,
        file_bytes: bytes,
        *,
        filename: str,
        content_type: str | None,
        payload: Any,
        category: Category,
    ) -> IngestOutcome:
        clean_name = (filename or "").strip()
        normalized_type = (content_type or "").split(";")[0].strip().lower()
        is_pdf_name = clean_name.lower().endswith(".pdf")

        if not file_bytes.startswith(b"%PDF"):
            raise BusinessRuleError(
                "File is not a valid PDF (missing %PDF header)",
                details=_error("validation", "invalid_format", "Missing PDF magic bytes", retryable=False),
            )
        if normalized_type not in _PDF_CONTENT_TYPES and not is_pdf_name:
            raise BusinessRuleError(
                "Uploaded file must be a PDF",
                details=_error("validation", "invalid_format", "Unsupported content type", retryable=False),
            )

        maximum_bytes = self.settings.input_pdf_max_bytes
        if len(file_bytes) > maximum_bytes:
            raise BusinessRuleError(
                f"PDF is too large: {len(file_bytes)} bytes (maximum {maximum_bytes})",
                details=_error(
                    "validation",
                    "file_too_large",
                    f"File has {len(file_bytes)} bytes; the maximum is {maximum_bytes}",
                    retryable=False,
                ),
            )

        digest = sha256_hex(file_bytes)
        storage_key = f"documents/{datetime.now(UTC).year}/{digest}.pdf"
        self._resolve_storage().save(storage_key, file_bytes, content_type="application/pdf")

        extraction = self._resolve_pdf().extract(file_bytes)
        if not extraction.success:
            self._delete_quietly(storage_key)
            raise BusinessRuleError(
                extraction.error or "PDF could not be read",
                details=_error(
                    "extract",
                    "invalid_format",
                    extraction.error or "PDF could not be read",
                    retryable=False,
                ),
            )

        maximum_pages = self.settings.input_pdf_max_pages
        if extraction.page_count > maximum_pages:
            self._delete_quietly(storage_key)
            raise BusinessRuleError(
                f"PDF has too many pages: {extraction.page_count} (maximum {maximum_pages})",
                details=_error(
                    "validation",
                    "too_many_pages",
                    f"PDF has {extraction.page_count} pages; the maximum is {maximum_pages}",
                    retryable=False,
                ),
            )

        text = (extraction.text or "").strip()
        language = detect_language(text)
        pdf_title = _cap(extraction.metadata.get("title"), 500)
        fallback_title = Path(clean_name).stem if clean_name else None
        title = _cap(payload.title, 500) or _cap(pdf_title, 500) or _cap(fallback_title, 500) or "Untitled document"
        has_text = bool(text)
        status = SourceProcessingStatus.SUCCESS.value if has_text else SourceProcessingStatus.NO_EXTRACTABLE_TEXT.value
        error = (
            None
            if has_text
            else _error(
                "extract",
                "no_text",
                "The PDF was stored but no extractable text was found (scanned documents require OCR)",
                retryable=False,
            )
        )

        raw_metadata: dict[str, Any] = {
            "provider": "pdf",
            "file": {
                "original_filename": clean_name or None,
                "storage_key": storage_key,
                "mime_type": normalized_type or "application/pdf",
                "file_size": len(file_bytes),
                "page_count": extraction.page_count,
                "sha256": digest,
                "text_page_count": extraction.text_page_count,
                "pdf_title": pdf_title,
            },
        }

        prepared: dict[str, Any] = {
            "source_type": SourceType.PDF.value,
            "input_method": InputMethod.MANUAL.value,
            "dedupe_key": canonical_dedupe_key(SourceType.PDF.value, sha256=digest),
            "original_url": None,
            "canonical_url": None,
            "title": title,
            "description": None,
            "author": _cap(extraction.metadata.get("author"), 255),
            "publisher": None,
            "language": language,
            "thumbnail_url": None,
            "published_at": None,
            "content_updated_at": None,
            "raw_metadata": raw_metadata,
            "raw_content": {
                "text": text,
                "content_available": has_text,
                "statistics": {
                    "character_count": character_count(text),
                    "word_count": count_words(text),
                },
                "extraction_method": "pdf_text",
            },
            "user_metadata": self._user_metadata(payload),
            "processing_status": status,
            "error": error,
        }
        return self.input_sources.ingest(category=category, **prepared)

    def _delete_quietly(self, storage_key: str) -> None:
        try:
            self._resolve_storage().delete(storage_key)
        except Exception as exc:
            logger.warning(
                "stored_file_cleanup_failed",
                extra={"extra_fields": {"key": storage_key, "error": type(exc).__name__}},
            )

    # -- retry -------------------------------------------------------------

    def retry(self, source_id: uuid.UUID) -> IngestOutcome:
        source = self.sources.get(source_id)
        if source is None:
            raise NotFoundError("Input source not found")
        if source.source_type not in {SourceType.WEB.value, SourceType.YOUTUBE.value}:
            raise BusinessRuleError(
                f"Retry is not supported for {source.source_type} sources",
                details=_error(
                    "validation",
                    "not_retryable",
                    "Only manual web and YouTube sources can be retried",
                    retryable=False,
                ),
            )
        if source.input_method != InputMethod.MANUAL.value:
            raise BusinessRuleError(
                "Only manual sources can be retried",
                details=_error(
                    "validation",
                    "not_retryable",
                    "Automated sources are refreshed by a discovery run",
                    retryable=False,
                ),
            )
        if not source.original_url:
            raise BusinessRuleError(
                "Source has no original URL to retry",
                details=_error("validation", "not_retryable", "Missing original URL", retryable=False),
            )

        category = self.categories.get(source.category_id)
        if category is None:
            raise NotFoundError("Category not found")

        metadata = dict(source.user_metadata or {})
        note = metadata.get("note")
        tags = list(metadata.get("tags") or [])
        url = source.original_url

        if source.source_type == SourceType.WEB.value:
            payload = ManualWebInput(url=url, category_id=category.id, note=note, tags=tags)
            prepared = self._prepare_web(payload)
        else:
            payload = ManualYouTubeInput(url=url, category_id=category.id, note=note, tags=tags)
            prepared = self._prepare_youtube(payload)

        # Preserve every user-metadata key, not only the ones the manual
        # schemas currently define (downstream tools may add their own).
        prepared["user_metadata"] = {**metadata, "note": note, "tags": tags}

        for field in _PREPARED_FIELDS:
            setattr(source, field, prepared[field])
        if not source.dedupe_key:
            source.dedupe_key = prepared.get("dedupe_key")
        self.db.commit()
        return IngestOutcome(source=source, deduplicated=True, upgraded=False)

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _user_metadata(payload: Any) -> dict[str, Any]:
        return {
            "note": payload.note,
            "tags": list(payload.tags or []),
        }

    @staticmethod
    def _content_block(text: str, extraction_method: str) -> dict[str, Any]:
        return {
            "text": text,
            "content_available": bool(text),
            "statistics": {
                "character_count": character_count(text),
                "word_count": count_words(text),
            },
            "extraction_method": extraction_method,
        }


__all__ = ["ManualInputService"]
