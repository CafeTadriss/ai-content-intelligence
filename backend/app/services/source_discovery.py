"""Automated discovery run orchestration.

The service normalizes every discovered item into the shared Input Contract and
delegates persistence, deduplication and priority promotion to
:class:`~app.services.input_sources.InputSourceService`. Provider adapters are
resolved lazily so a missing YouTube key never prevents web or RSS discovery,
and every external failure is isolated to the item or source that caused it.
"""

from __future__ import annotations

import copy
import json
import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError, ProviderError
from app.domain.discovery import SOURCE_KEYS
from app.models.catalog import Category
from app.models.enums import (
    DiscoveryMethod,
    DiscoveryTrigger,
    InputMethod,
    SourceDiscoveryRunStatus,
    SourceProcessingStatus,
    SourceType,
)
from app.models.sources import CategoryDiscoverySetting, SourceDiscoveryRun
from app.providers.fetch.safe_http import SafeWebFetcher
from app.providers.rss.base import FeedFetch
from app.providers.rss.reader import HttpFeedReader
from app.providers.search import build_search_provider
from app.providers.web.metadata import WebMetadata, WebMetadataExtractor
from app.providers.youtube.base import YouTubeChannel, YouTubeVideo
from app.providers.youtube.data_api import YouTubeDataApiProvider
from app.repositories.catalog import CategoryRepository
from app.repositories.sources import (
    DiscoverySettingRepository,
    RssFeedRepository,
    SourceDiscoveryRunRepository,
)
from app.services.discovery_settings import DiscoverySettingsService
from app.services.input_sources import IngestOutcome, InputSourceService
from app.shared.language import detect_language
from app.shared.urls import canonical_dedupe_key, normalize_url

logger = logging.getLogger(__name__)

_TERMINAL_STATUSES = {
    SourceDiscoveryRunStatus.COMPLETED.value,
    SourceDiscoveryRunStatus.PARTIAL.value,
    SourceDiscoveryRunStatus.FAILED.value,
}
_INFORMATIONAL_CODES = {"category_disabled", "source_disabled"}
_YOUTUBE_FATAL_CODES = {"youtube_quota_exceeded", "youtube_auth_failed"}
_TITLE_LIMIT = 500
_AUTHOR_LIMIT = 255
_DESCRIPTION_LIMIT = 2000
_ERROR_MESSAGE_LIMIT = 500


def _empty_source_stats() -> dict[str, int]:
    return {"found": 0, "created": 0, "duplicates": 0, "failed": 0}


def _empty_stats(sources: Sequence[str]) -> dict[str, Any]:
    stats: dict[str, Any] = {source: _empty_source_stats() for source in sources if source in SOURCE_KEYS}
    stats.update({"quota_units_estimated": 0, "enrichment_used": 0, "enrichment_failed": 0})
    return stats


def _cap(value: str | None, limit: int) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned[:limit] if cleaned else None


def _quota_used(provider: Any) -> int:
    try:
        return int(getattr(provider, "quota_units_used", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _next_label_sequence(label: str | None, year: int) -> int:
    if not label:
        return 1
    prefix = f"run_{year}_"
    if not label.startswith(prefix):
        return 1
    try:
        return int(label.removeprefix(prefix)) + 1
    except ValueError:
        return 1


class SourceDiscoveryService:
    """Create and execute automated discovery runs."""

    def __init__(
        self,
        db: Session,
        *,
        settings: Settings | None = None,
        youtube: Any = None,
        search: Any = None,
        feed_reader: Any = None,
        fetcher: Any = None,
        web_metadata: Any = None,
        settings_service: DiscoverySettingsService | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.input_sources = InputSourceService(db)
        self.runs = SourceDiscoveryRunRepository(db)
        self.settings_repo = DiscoverySettingRepository(db)
        self.feeds = RssFeedRepository(db)
        self.categories = CategoryRepository(db)
        self.settings_service = settings_service or DiscoverySettingsService(db, settings=self.settings)
        self._youtube = youtube
        self._search = search
        self._feed_reader = feed_reader
        self._fetcher = fetcher
        self._web_metadata = web_metadata
        self._seen_web_urls: set[str] = set()

    # -- lazy provider resolution -----------------------------------------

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

    def _resolve_search(self) -> Any:
        if self._search is None:
            # Phase 9: the per-run search budget is runtime-editable.
            from app.services.runtime_settings import RuntimeSettingsService

            budget = RuntimeSettingsService(self.db).get("search_max_credits_per_run")
            self._search = build_search_provider(self.settings, max_credits=budget)
        return self._search

    def _resolve_feed_reader(self) -> Any:
        if self._feed_reader is None:
            self._feed_reader = HttpFeedReader(settings=self.settings)
        return self._feed_reader

    def _resolve_fetcher(self) -> Any:
        if self._fetcher is None:
            self._fetcher = SafeWebFetcher(settings=self.settings)
        return self._fetcher

    def _resolve_web_metadata(self) -> Any:
        if self._web_metadata is None:
            self._web_metadata = WebMetadataExtractor()
        return self._web_metadata

    # -- run creation ------------------------------------------------------

    def _resolve_categories(self, category_ids: list[uuid.UUID] | None) -> list[Category]:
        if not category_ids:
            return self.categories.list(active_only=True)

        resolved: list[Category] = []
        seen: set[uuid.UUID] = set()
        for category_id in category_ids:
            if category_id in seen:
                continue
            category = self.categories.get(category_id)
            if category is None or not category.is_active:
                raise NotFoundError("Category not found or inactive")
            seen.add(category_id)
            resolved.append(category)
        return resolved

    def _resolve_sources(
        self,
        categories: Sequence[Category],
        sources: list[str] | None,
    ) -> list[str]:
        if sources:
            cleaned: list[str] = []
            for raw in sources:
                key = str(raw).strip()
                if key and key not in cleaned:
                    cleaned.append(key)
            unknown = [key for key in cleaned if key not in SOURCE_KEYS]
            if unknown:
                raise BusinessRuleError(
                    "Unknown discovery source",
                    details={"sources": unknown, "allowed": list(SOURCE_KEYS)},
                )
            return [key for key in SOURCE_KEYS if key in cleaned]

        enabled: list[str] = []
        for category in categories:
            setting = self.settings_service.get_or_create(category)
            for key in SOURCE_KEYS:
                if key in enabled:
                    continue
                configured = (setting.sources or {}).get(key)
                if configured is None or bool(configured.get("enabled", True)):
                    enabled.append(key)
        return enabled

    def create_run(
        self,
        *,
        category_ids: list[uuid.UUID] | None,
        sources: list[str] | None,
        trigger: str,
    ) -> SourceDiscoveryRun:
        if trigger not in {DiscoveryTrigger.MANUAL.value, DiscoveryTrigger.SCHEDULED.value}:
            raise BusinessRuleError("Discovery trigger must be manual or scheduled")

        categories = self._resolve_categories(category_ids)
        requested_sources = self._resolve_sources(categories, sources)
        if not requested_sources:
            raise BusinessRuleError(
                "No discovery sources are enabled for the selected categories",
                details={"category_ids": [str(category.id) for category in categories]},
            )

        now = datetime.now(UTC)
        year = now.year
        sequence = _next_label_sequence(self.runs.latest_label_for_year(year), year)

        last_error: Exception | None = None
        for _ in range(5):
            label = f"run_{year}_{sequence:03d}"
            run = SourceDiscoveryRun(
                label=label,
                status=SourceDiscoveryRunStatus.PENDING.value,
                trigger=trigger,
                category_ids=[str(category.id) for category in categories],
                sources_requested=list(requested_sources),
                stats=_empty_stats(requested_sources),
                errors=[],
            )
            try:
                self.runs.add(run)
                self.db.commit()
                return run
            except IntegrityError as exc:
                last_error = exc
                self.db.rollback()
                sequence += 1

        raise ConflictError("Could not allocate a unique discovery run label") from last_error

    # -- run execution -----------------------------------------------------

    def execute(self, run_id: uuid.UUID) -> SourceDiscoveryRun:
        run = self.runs.get(run_id)
        if run is None:
            raise NotFoundError("Discovery run not found")
        if run.status in _TERMINAL_STATUSES:
            return run

        now = datetime.now(UTC)
        run.status = SourceDiscoveryRunStatus.RUNNING.value
        run.started_at = run.started_at or now
        self.db.commit()

        category_ids = list(run.category_ids or [])

        # Persist the attempt time before doing any work. If a top-level failure
        # aborts the run, the scheduler must still see that the category was
        # attempted instead of immediately re-scheduling it in a hot loop.
        for raw_category_id in category_ids:
            try:
                category_id = uuid.UUID(str(raw_category_id))
            except (ValueError, AttributeError):
                continue
            category = self.categories.get(category_id)
            if category is None or not category.is_active:
                continue
            setting = self.settings_service.get_or_create(category)
            setting.last_run_at = now
        self.db.commit()

        requested_sources = [key for key in SOURCE_KEYS if key in (run.sources_requested or [])]
        stats: dict[str, Any] = copy.deepcopy(run.stats or {})
        for key in requested_sources:
            stats.setdefault(key, _empty_source_stats())
        stats.setdefault("quota_units_estimated", 0)
        stats.setdefault("enrichment_used", 0)
        stats.setdefault("enrichment_failed", 0)

        self._seen_web_urls = set()
        state: dict[str, Any] = {
            "run": run,
            "stats": stats,
            "quota_state": {"used": 0, "limit": self.settings.youtube_daily_quota_units},
            "matched": {},
            "video_methods": {},
            "videos": {},
            "channels": {},
            "missing_reported": set(),
            "source_ids": {},
        }
        enrich_budget = {"remaining": self.settings.web_discovery_enrich_limit}
        processed_settings: list[CategoryDiscoverySetting] = []

        for raw_category_id in category_ids:
            try:
                category_id = uuid.UUID(str(raw_category_id))
            except (ValueError, AttributeError):
                continue

            category = self.categories.get(category_id)
            if category is None:
                continue

            setting = self.settings_service.get_or_create(category)
            if not setting.enabled:
                self._append_error(
                    run,
                    source="settings",
                    category_id=category.id,
                    code="category_disabled",
                    message="Discovery is disabled for this category",
                    retryable=False,
                )
                continue

            processed_settings.append(setting)
            groups = self.settings_service.keyword_groups(setting)

            for source_key in requested_sources:
                configured = (setting.sources or {}).get(source_key)
                source_enabled = True if configured is None else bool(configured.get("enabled", True))
                if not source_enabled:
                    self._append_error(
                        run,
                        source=source_key,
                        category_id=category.id,
                        code="source_disabled",
                        message=f"Source {source_key} is disabled for this category",
                        retryable=False,
                    )
                    continue

                try:
                    if source_key == "youtube_latest":
                        self._discover_youtube(setting, "latest", groups["youtube"], state)
                    elif source_key == "youtube_popular":
                        self._discover_youtube(setting, "popular", groups["youtube"], state)
                    elif source_key == "web_search":
                        self._discover_web(
                            setting,
                            groups["web"],
                            enrich_budget,
                            stats,
                            run,
                        )
                    elif source_key == "rss":
                        self._discover_rss(setting, run.trigger, stats, run)
                except Exception:
                    self.db.rollback()
                    self._append_error(
                        run,
                        source=source_key,
                        category_id=category.id,
                        code="source_failed",
                        message="The source failed unexpectedly",
                        retryable=True,
                    )
                    logger.exception(
                        "source_discovery_source_failed",
                        extra={
                            "extra_fields": {
                                "run_id": str(run.id),
                                "source": source_key,
                                "category_id": str(category.id),
                            }
                        },
                    )

        completed_at = datetime.now(UTC)
        for setting in processed_settings:
            setting.last_run_at = completed_at

        run.stats = stats
        run.status = self._final_status(stats, run.errors or [])
        run.completed_at = completed_at
        self.db.commit()
        return run

    @staticmethod
    def _final_status(stats: dict[str, Any], errors: list[dict[str, Any]]) -> str:
        produced = 0
        for key in SOURCE_KEYS:
            source_stats = stats.get(key) or {}
            produced += int(source_stats.get("created", 0)) + int(source_stats.get("duplicates", 0))

        # Disabled categories/sources explain an empty run but are not failures.
        # Any other error means the run could not do its work; an empty run is
        # then failed even if the caller marked the error non-retryable.
        actionable = [error for error in errors if str(error.get("code")) not in _INFORMATIONAL_CODES]
        if produced == 0 and actionable:
            return SourceDiscoveryRunStatus.FAILED.value
        if produced > 0 and actionable:
            return SourceDiscoveryRunStatus.PARTIAL.value
        return SourceDiscoveryRunStatus.COMPLETED.value

    def _append_error(
        self,
        run: SourceDiscoveryRun,
        *,
        source: str,
        code: str,
        message: str,
        retryable: bool,
        category_id: uuid.UUID | None = None,
        keyword: str | None = None,
        feed_id: uuid.UUID | None = None,
    ) -> None:
        errors = list(run.errors or [])
        errors.append(
            {
                "source": source,
                "category_id": str(category_id) if category_id is not None else None,
                "keyword": keyword,
                "feed_id": str(feed_id) if feed_id is not None else None,
                "code": code,
                "message": str(message)[:_ERROR_MESSAGE_LIMIT],
                "retryable": retryable,
                "at": datetime.now(UTC).isoformat(),
            }
        )
        run.errors = errors

    # -- YouTube -----------------------------------------------------------

    def _discover_youtube(
        self,
        setting: CategoryDiscoverySetting,
        method: str,
        group_keywords: list[Any] | None,
        state: dict[str, Any],
    ) -> None:
        source_key = f"youtube_{method}"
        stats = state["stats"]
        run: SourceDiscoveryRun = state["run"]
        quota = state["quota_state"]

        keywords = group_keywords
        if keywords is None:
            keywords = self.settings_service.keyword_groups(setting)["youtube"]

        unique: dict[str, Any] = {}
        for keyword in keywords:
            key = keyword.keyword.strip().casefold()
            if key and key not in unique:
                unique[key] = keyword
        ordered = sorted(unique.values(), key=lambda keyword: (keyword.keyword, keyword.language))
        limited = ordered[: self.settings.youtube_max_search_calls_per_run]

        if not limited:
            self._append_error(
                run,
                source=source_key,
                category_id=setting.category_id,
                code="no_keywords",
                message="No active YouTube keywords are configured for this category",
                retryable=False,
            )
            return

        provider = self._resolve_youtube()
        if provider is None:
            self._append_error(
                run,
                source=source_key,
                category_id=setting.category_id,
                code="youtube_not_configured",
                message="A YouTube API key is required for YouTube discovery",
                retryable=False,
            )
            return

        now = datetime.now(UTC)
        order = "date" if method == "latest" else "viewCount"
        published_after = now - timedelta(days=setting.lookback_days) if method == "latest" else None

        call_ids: list[str] = []
        call_keywords: dict[str, list[str]] = {}
        source_seen = state["source_ids"].setdefault(source_key, set())

        for keyword in limited:
            if quota["used"] + 100 > quota["limit"]:
                self._append_error(
                    run,
                    source=source_key,
                    category_id=setting.category_id,
                    keyword=keyword.keyword,
                    code="quota_exceeded",
                    message="The YouTube daily quota budget would be exceeded",
                    retryable=False,
                )
                # Stop searching but keep videos already collected by earlier
                # keywords; they are still persisted below.
                break

            try:
                found_ids = provider.search_video_ids(
                    keyword.keyword,
                    order=order,
                    max_results=min(setting.max_results, 25),
                    published_after=published_after,
                    relevance_language=keyword.language if keyword.language in {"fa", "en"} else None,
                )
            except ProviderError as exc:
                self._append_error(
                    run,
                    source=source_key,
                    category_id=setting.category_id,
                    keyword=keyword.keyword,
                    code=exc.code,
                    message=exc.message,
                    retryable=True,
                )
                if exc.code in _YOUTUBE_FATAL_CODES:
                    # A fatal provider error stops this source, but earlier
                    # keyword results are still ingested below.
                    break
                continue
            except Exception:
                self._append_error(
                    run,
                    source=source_key,
                    category_id=setting.category_id,
                    keyword=keyword.keyword,
                    code="youtube_search_failed",
                    message="YouTube search failed unexpectedly",
                    retryable=True,
                )
                continue

            quota["used"] += 100
            stats["quota_units_estimated"] = int(stats.get("quota_units_estimated", 0)) + 100

            for video_id in found_ids:
                if not video_id:
                    continue
                if video_id not in source_seen:
                    source_seen.add(video_id)
                    stats[source_key]["found"] += 1
                if video_id not in call_keywords:
                    call_keywords[video_id] = []
                    call_ids.append(video_id)
                if keyword.keyword not in call_keywords[video_id]:
                    call_keywords[video_id].append(keyword.keyword)

                matched = state["matched"].setdefault(video_id, [])
                if keyword.keyword not in matched:
                    matched.append(keyword.keyword)
                methods = state["video_methods"].setdefault(video_id, [])
                if method not in methods:
                    methods.append(method)

        if not call_ids:
            return

        new_ids = [video_id for video_id in call_ids if video_id not in state["videos"]]
        if new_ids:
            before_units = _quota_used(provider)
            try:
                fetched_videos: dict[str, YouTubeVideo] = provider.get_videos(new_ids)
                channel_ids = sorted({video.channel_id for video in fetched_videos.values() if video.channel_id})
                fetched_channels: dict[str, YouTubeChannel] = provider.get_channels(channel_ids) if channel_ids else {}
            except ProviderError as exc:
                self._append_error(
                    run,
                    source=source_key,
                    category_id=setting.category_id,
                    code=exc.code,
                    message=exc.message,
                    retryable=True,
                )
                return
            except Exception:
                self._append_error(
                    run,
                    source=source_key,
                    category_id=setting.category_id,
                    code="youtube_metadata_failed",
                    message="YouTube metadata retrieval failed unexpectedly",
                    retryable=True,
                )
                return
            finally:
                units = max(_quota_used(provider) - before_units, 0)
                if units:
                    quota["used"] += units
                    stats["quota_units_estimated"] = int(stats.get("quota_units_estimated", 0)) + units

            state["videos"].update(fetched_videos)
            state["channels"].update(fetched_channels)

        lookback_boundary = now - timedelta(days=setting.lookback_days)
        for video_id in call_ids:
            video = state["videos"].get(video_id)
            if video is None:
                continue

            if method == "popular" and video.published_at is not None and video.published_at < lookback_boundary:
                continue

            methods = state["video_methods"].get(video_id, [method])
            primary_method = "latest" if "latest" in methods else "popular"
            channel = state["channels"].get(video.channel_id) if video.channel_id else None
            matched_keywords = sorted(state["matched"].get(video_id, []))
            description = video.description
            language = (video.default_language or None) or detect_language(f"{video.title or ''} {description or ''}")

            channel_block: dict[str, Any] | None = None
            if channel is not None or video.channel_id:
                channel_block = {
                    "channel_id": video.channel_id,
                    "title": (channel.title if channel else None) or video.channel_title,
                    "custom_url": channel.custom_url if channel else None,
                    "subscriber_count": channel.subscriber_count if channel else None,
                    "thumbnail_url": channel.thumbnail_url if channel else None,
                }

            raw_metadata = {
                "provider": "youtube",
                "video_id": video_id,
                "channel": channel_block,
                "duration": video.duration_iso,
                "duration_seconds": video.duration_seconds,
                "statistics": dict(video.statistics or {}),
                "statistics_captured_at": now.isoformat(),
                "metadata_source": "youtube_data_api",
            }
            discovery = {
                "discovery_method": primary_method,
                "discovery_methods": sorted(methods),
                "discovery_run_id": run.label,
                "matched_keywords": matched_keywords,
            }

            outcome = self.input_sources.ingest(
                source_type=SourceType.YOUTUBE.value,
                input_method=InputMethod.AUTOMATED.value,
                category=setting.category,
                original_url=f"https://www.youtube.com/watch?v={video_id}",
                canonical_url=f"https://www.youtube.com/watch?v={video_id}",
                title=_cap(video.title, _TITLE_LIMIT),
                description=description,
                author=_cap(video.channel_title or (channel.title if channel else None), _AUTHOR_LIMIT),
                publisher="YouTube",
                language=language,
                thumbnail_url=video.thumbnail_url,
                published_at=video.published_at,
                raw_metadata=raw_metadata,
                raw_content={
                    "text": description or "",
                    "content_available": bool(description),
                    "extraction_method": "youtube_metadata",
                },
                discovery=discovery,
                dedupe_key=canonical_dedupe_key(SourceType.YOUTUBE.value, video_id=video_id),
                processing_status=SourceProcessingStatus.PENDING.value,
                discovered_at=now,
            )
            self._count_outcome(stats[source_key], outcome)
            if outcome.deduplicated:
                self._merge_youtube_discovery(
                    outcome,
                    primary_method=primary_method,
                    methods=methods,
                    run_label=run.label,
                    matched_keywords=matched_keywords,
                )

        for video_id in call_ids:
            if video_id in state["videos"] or video_id in state["missing_reported"]:
                continue
            state["missing_reported"].add(video_id)
            stats[source_key]["failed"] += 1
            self._append_error(
                run,
                source=source_key,
                category_id=setting.category_id,
                code="youtube_video_unavailable",
                message="The YouTube video metadata is unavailable, private or deleted",
                retryable=False,
            )

    def _merge_youtube_discovery(
        self,
        outcome: IngestOutcome,
        *,
        primary_method: str,
        methods: list[str],
        run_label: str,
        matched_keywords: list[str],
    ) -> None:
        """Merge method/keyword history into an existing automated row.

        Automated duplicates normally stay unchanged. Discovery is the one
        caller that owns the ``discovery`` payload, so merging here lets a
        Latest+Popular overlap keep both methods on a single row without
        changing the shared ingestion contract.
        """
        source = outcome.source
        if source.input_method != InputMethod.AUTOMATED.value:
            return

        current = dict(source.discovery or {})
        merged_methods = set(current.get("discovery_methods") or [])
        if current.get("discovery_method"):
            merged_methods.add(str(current["discovery_method"]))
        merged_methods.update(methods)
        merged_keywords = set(current.get("matched_keywords") or [])
        merged_keywords.update(matched_keywords)

        # A later run that rediscovers an existing video is a duplicate, not its
        # creator. Keep the original run label so run-to-source provenance stays
        # stable; only method/keyword history is extended.
        source.discovery = {
            "discovery_method": "latest" if "latest" in merged_methods else "popular",
            "discovery_methods": sorted(merged_methods),
            "discovery_run_id": str(current.get("discovery_run_id") or run_label),
            "matched_keywords": sorted(merged_keywords),
        }
        self.db.commit()

    @staticmethod
    def _count_outcome(source_stats: dict[str, int], outcome: IngestOutcome) -> None:
        if outcome.deduplicated:
            source_stats["duplicates"] += 1
        else:
            source_stats["created"] += 1

    # -- Web search --------------------------------------------------------

    def _discover_web(
        self,
        setting: CategoryDiscoverySetting,
        group_keywords: list[Any] | None,
        enrich_budget: dict[str, int],
        stats: dict[str, Any],
        run: SourceDiscoveryRun,
    ) -> None:
        """Index search results and persist them without article extraction.

        Full-article extraction belongs to Input Processing/Research; discovery
        stores the search snippet plus optional bounded metadata enrichment.
        """
        source_key = "web_search"
        keywords = group_keywords
        if keywords is None:
            keywords = self.settings_service.keyword_groups(setting)["web"]

        unique: dict[str, Any] = {}
        for keyword in keywords:
            key = keyword.keyword.strip().casefold()
            if key and key not in unique:
                unique[key] = keyword
        ordered = sorted(unique.values(), key=lambda keyword: (keyword.keyword, keyword.language))
        limited = ordered[: self.settings.web_discovery_max_queries_per_run]

        if not limited:
            self._append_error(
                run,
                source=source_key,
                category_id=setting.category_id,
                code="no_keywords",
                message="No active web keywords are configured for this category",
                retryable=False,
            )
            return

        try:
            provider = self._resolve_search()
        except Exception:
            self._append_error(
                run,
                source=source_key,
                category_id=setting.category_id,
                code="search_failed",
                message="The search provider could not be initialized",
                retryable=True,
            )
            return

        now = datetime.now(UTC)
        domains = [domain for domain in (setting.domains or []) if domain]

        for index, keyword in enumerate(limited):
            domain = domains[index % len(domains)] if domains else None
            query = keyword.keyword if not domain else f"{keyword.keyword} site:{domain}"

            try:
                results = provider.search(
                    query,
                    max_results=setting.max_results,
                    language=keyword.language,
                )
            except ProviderError as exc:
                self._append_error(
                    run,
                    source=source_key,
                    category_id=setting.category_id,
                    keyword=keyword.keyword,
                    code="search_failed",
                    message=exc.message,
                    retryable=True,
                )
                continue
            except Exception:
                self._append_error(
                    run,
                    source=source_key,
                    category_id=setting.category_id,
                    keyword=keyword.keyword,
                    code="search_failed",
                    message="Web search failed unexpectedly",
                    retryable=True,
                )
                continue

            for result in results or []:
                try:
                    parsed = urlsplit(result.url)
                except ValueError:
                    # Malformed authorities (for example an unterminated IPv6
                    # literal) are dropped without failing the whole source.
                    continue
                if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
                    continue

                canonical = normalize_url(result.url) or None
                dedupe_key = canonical_dedupe_key(SourceType.WEB.value, url=result.url)
                stats[source_key]["found"] += 1
                if dedupe_key is not None:
                    already_seen = dedupe_key in self._seen_web_urls
                    already_stored = self.input_sources.sources.find_by_dedupe_key(dedupe_key) is not None
                    self._seen_web_urls.add(dedupe_key)
                    if already_seen or already_stored:
                        # Skip stored URLs before enrichment: discovery does not
                        # re-fetch pages that are already part of the backlog.
                        stats[source_key]["duplicates"] += 1
                        continue

                metadata: WebMetadata | None = None
                enrichment: dict[str, Any] | None = None
                if enrich_budget["remaining"] > 0:
                    # Consume the budget per attempt so a failing fetcher cannot
                    # trigger unbounded fetches across the whole run.
                    enrich_budget["remaining"] -= 1
                    try:
                        fetched = self._resolve_fetcher().fetch(result.url)
                        metadata = self._resolve_web_metadata().extract(
                            fetched.text or "",
                            url=fetched.final_url or result.url,
                        )
                    except Exception:
                        stats["enrichment_failed"] = int(stats.get("enrichment_failed", 0)) + 1
                    else:
                        stats["enrichment_used"] = int(stats.get("enrichment_used", 0)) + 1
                        enrichment = {
                            "title": metadata.title,
                            "description": metadata.description,
                            "author": metadata.author,
                            "publisher": metadata.publisher,
                            "published_at": (metadata.published_at.isoformat() if metadata.published_at else None),
                            "thumbnail_url": metadata.thumbnail_url,
                            "canonical_url": metadata.canonical_url,
                        }

                title = _cap(result.title, _TITLE_LIMIT) or (_cap(metadata.title, _TITLE_LIMIT) if metadata else None)
                description = (metadata.description if metadata else None) or result.snippet or None
                if description:
                    description = str(description).strip()[:_DESCRIPTION_LIMIT] or None
                language = detect_language(description or title)

                raw_metadata = {
                    "provider": result.provider,
                    "search_query": keyword.keyword,
                    "snippet": result.snippet,
                    "search_domain": domain,
                    "enrichment": enrichment,
                }
                discovery = {
                    "discovery_method": DiscoveryMethod.WEB_SEARCH.value,
                    "discovery_methods": [DiscoveryMethod.WEB_SEARCH.value],
                    "discovery_run_id": run.label,
                    "matched_keywords": [keyword.keyword],
                    "search_domain": domain,
                }

                outcome = self.input_sources.ingest(
                    source_type=SourceType.WEB.value,
                    input_method=InputMethod.AUTOMATED.value,
                    category=setting.category,
                    original_url=result.url,
                    canonical_url=canonical,
                    title=title,
                    description=description,
                    author=_cap(metadata.author, _AUTHOR_LIMIT) if metadata else None,
                    publisher=_cap(metadata.publisher, _AUTHOR_LIMIT) if metadata else None,
                    language=language,
                    thumbnail_url=metadata.thumbnail_url if metadata else None,
                    published_at=metadata.published_at if metadata else None,
                    raw_metadata=raw_metadata,
                    raw_content={
                        "text": None,
                        "content_available": False,
                        "extraction_method": None,
                    },
                    discovery=discovery,
                    dedupe_key=dedupe_key,
                    processing_status=SourceProcessingStatus.PENDING.value,
                    discovered_at=now,
                )
                self._count_outcome(stats[source_key], outcome)

    # -- RSS ---------------------------------------------------------------

    def _discover_rss(
        self,
        setting: CategoryDiscoverySetting,
        trigger: str,
        stats: dict[str, Any],
        run: SourceDiscoveryRun,
    ) -> None:
        source_key = "rss"
        feeds, _ = self.feeds.list(category_id=setting.category_id, limit=100)
        enabled_feeds = [feed for feed in feeds if feed.enabled]
        now = datetime.now(UTC)

        if trigger == DiscoveryTrigger.SCHEDULED.value:
            enabled_feeds = [
                feed
                for feed in enabled_feeds
                if feed.last_checked_at is None
                or feed.last_checked_at + timedelta(minutes=feed.check_interval_minutes) <= now
            ]

        reader = self._resolve_feed_reader()

        for feed in enabled_feeds:
            try:
                result: FeedFetch = reader.fetch(
                    feed.feed_url,
                    etag=feed.etag,
                    last_modified=feed.last_modified,
                    max_items=feed.max_items,
                )
            except Exception as exc:
                result = FeedFetch(
                    url=feed.feed_url,
                    error=f"feed_failed: {str(exc)[:_ERROR_MESSAGE_LIMIT]}",
                )

            if result.error:
                feed.last_status = "error"
                feed.last_error = str(result.error)[:_ERROR_MESSAGE_LIMIT]
                feed.consecutive_failures = int(feed.consecutive_failures or 0) + 1
                feed.last_checked_at = now
                self.db.commit()
                stats[source_key]["failed"] += 1
                self._append_error(
                    run,
                    source=source_key,
                    category_id=setting.category_id,
                    feed_id=feed.id,
                    code="feed_failed",
                    message=str(result.error),
                    retryable=True,
                )
                continue

            if result.not_modified:
                feed.last_status = "not_modified"
                if result.etag:
                    feed.etag = result.etag
                if result.last_modified:
                    feed.last_modified = result.last_modified
                feed.consecutive_failures = 0
                feed.last_checked_at = now
                self.db.commit()
                continue

            items = list(result.items or [])[: feed.max_items]
            for item in items:
                item_id = (item.item_id or "").strip() or None
                link = (item.link or "").strip() or None
                if not item_id and not link:
                    continue

                stats[source_key]["found"] += 1
                try:
                    summary = _cap(item.summary, _DESCRIPTION_LIMIT)
                    title = _cap(item.title, _TITLE_LIMIT)
                    canonical = normalize_url(link) if link else None
                    dedupe_key = (
                        canonical_dedupe_key(SourceType.RSS.value, item_id=item_id)
                        if item_id
                        else canonical_dedupe_key(SourceType.WEB.value, url=link)
                    )
                    raw_json = json.dumps(item.raw or {}, ensure_ascii=False, default=str)[:4000]

                    outcome = self.input_sources.ingest(
                        source_type=SourceType.RSS.value,
                        input_method=InputMethod.AUTOMATED.value,
                        category=setting.category,
                        original_url=link,
                        canonical_url=canonical,
                        title=title,
                        description=summary,
                        author=_cap(item.author, _AUTHOR_LIMIT),
                        publisher=_cap(feed.source_name, _AUTHOR_LIMIT),
                        language=detect_language(f"{title or ''} {summary or ''}"),
                        thumbnail_url=item.thumbnail_url,
                        published_at=item.published_at,
                        raw_metadata={
                            "provider": "rss",
                            "feed_id": str(feed.id),
                            "feed_url": feed.feed_url,
                            "source_name": feed.source_name,
                            "item_id": item_id,
                            "link": link,
                            "raw": raw_json,
                        },
                        raw_content={
                            "text": summary,
                            "content_available": bool(summary),
                            "extraction_method": "rss_summary",
                        },
                        discovery={
                            "discovery_method": DiscoveryMethod.RSS.value,
                            "discovery_methods": [DiscoveryMethod.RSS.value],
                            "discovery_run_id": run.label,
                            "matched_keywords": [],
                        },
                        dedupe_key=dedupe_key,
                        processing_status=SourceProcessingStatus.PENDING.value,
                        discovered_at=now,
                    )
                except Exception:
                    self.db.rollback()
                    stats[source_key]["failed"] += 1
                    logger.exception(
                        "rss_item_ingest_failed",
                        extra={
                            "extra_fields": {
                                "run_id": str(run.id),
                                "feed_id": str(feed.id),
                                "item_id": item_id,
                            }
                        },
                    )
                    continue
                self._count_outcome(stats[source_key], outcome)

            feed.last_status = "ok"
            feed.last_error = None
            feed.consecutive_failures = 0
            feed.last_checked_at = now
            if result.etag:
                feed.etag = result.etag
            if result.last_modified:
                feed.last_modified = result.last_modified
            self.db.commit()


def execute_source_discovery(run_id: uuid.UUID) -> None:
    """Background entry point. Never lets the worker thread fail silently."""
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        service = SourceDiscoveryService(db)
        try:
            service.execute(run_id)
        except Exception:
            db.rollback()
            run = service.runs.get(run_id)
            if run is not None:
                errors = list(run.errors or [])
                errors.append(
                    {
                        "source": "runner",
                        "category_id": None,
                        "keyword": None,
                        "feed_id": None,
                        "code": "run_failed",
                        "message": "The discovery run failed unexpectedly",
                        "retryable": True,
                        "at": datetime.now(UTC).isoformat(),
                    }
                )
                run.errors = errors
                run.status = SourceDiscoveryRunStatus.FAILED.value
                run.completed_at = datetime.now(UTC)
                db.commit()

                # Best-effort attempt stamp so a failed run cannot make the
                # scheduler re-select the same category on the next tick.
                try:
                    failure_now = datetime.now(UTC)
                    for raw_category_id in run.category_ids or []:
                        try:
                            category_id = uuid.UUID(str(raw_category_id))
                        except (ValueError, AttributeError):
                            continue
                        setting = service.settings_repo.get_by_category(category_id)
                        if setting is not None:
                            setting.last_run_at = failure_now
                    db.commit()
                except Exception:
                    db.rollback()
                    logger.warning(
                        "discovery_run_last_run_update_failed",
                        extra={"extra_fields": {"run_id": str(run_id)}},
                    )
            logger.exception("source_discovery_run_failed", extra={"extra_fields": {"run_id": str(run_id)}})


__all__ = ["SourceDiscoveryService", "execute_source_discovery"]
