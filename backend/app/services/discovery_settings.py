"""Per-category automated discovery settings and schedule calculation."""

from __future__ import annotations

import copy
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError
from app.domain.discovery import (
    FREQUENCY_HOURS,
    SOURCE_KEYS,
    WEB_TARGET_SOURCES,
    YOUTUBE_TARGET_SOURCES,
)
from app.models.catalog import Category, Keyword
from app.models.sources import CategoryDiscoverySetting, SourceDiscoveryRun
from app.repositories.catalog import CategoryRepository, KeywordRepository
from app.repositories.sources import (
    DiscoverySettingRepository,
    SourceDiscoveryRunRepository,
)
from app.schemas.source_discovery import MAX_DOMAINS, DiscoverySettingsUpdate, normalize_domain

DEFAULT_LANGUAGES = ["fa", "en"]
DEFAULT_SOURCES: dict[str, dict[str, bool]] = {key: {"enabled": True} for key in SOURCE_KEYS}
DEFAULT_FREQUENCY = "weekly"
DEFAULT_INTERVAL_HOURS = 168
DEFAULT_MAX_RESULTS = 20
DEFAULT_LOOKBACK_DAYS = 30


class DiscoverySettingsService:
    """Owns validation and lifecycle of per-category discovery settings."""

    def __init__(self, db: Session, *, settings: Settings | None = None) -> None:
        self.db = db
        self.app_settings = settings or get_settings()
        self.categories = CategoryRepository(db)
        self.settings_repo = DiscoverySettingRepository(db)
        self.keywords = KeywordRepository(db)
        self.runs = SourceDiscoveryRunRepository(db)

    # -- defaults ----------------------------------------------------------

    def default_setting(self, category: Category) -> CategoryDiscoverySetting:
        return CategoryDiscoverySetting(
            category_id=category.id,
            enabled=True,
            languages=list(DEFAULT_LANGUAGES),
            sources=copy.deepcopy(DEFAULT_SOURCES),
            domains=[],
            schedule_frequency=DEFAULT_FREQUENCY,
            schedule_interval_hours=DEFAULT_INTERVAL_HOURS,
            max_results=DEFAULT_MAX_RESULTS,
            lookback_days=DEFAULT_LOOKBACK_DAYS,
        )

    def get_or_create(self, category: Category) -> CategoryDiscoverySetting:
        existing = self.settings_repo.get_by_category(category.id)
        if existing is not None:
            return existing

        setting = self.default_setting(category)
        try:
            self.settings_repo.add(setting)
            self.db.commit()
        except IntegrityError:
            # Another request created the row between the read and the insert.
            self.db.rollback()
            existing = self.settings_repo.get_by_category(category.id)
            if existing is None:
                raise
            return existing
        return setting

    # -- reads -------------------------------------------------------------

    def list_for_categories(
        self,
        categories: Sequence[Category] | None = None,
    ) -> list[CategoryDiscoverySetting]:
        if categories is None:
            selected = self.categories.list(active_only=True)
        else:
            selected = sorted(
                (category for category in categories if category.is_active),
                key=lambda category: category.name,
            )

        created_or_found: list[tuple[str, CategoryDiscoverySetting]] = []
        for category in selected:
            created_or_found.append((category.name, self.get_or_create(category)))
        created_or_found.sort(key=lambda pair: pair[0])
        return [setting for _, setting in created_or_found]

    def keywords_for(self, setting: CategoryDiscoverySetting) -> list[Keyword]:
        """Return every keyword of the category for the read-only projection."""
        keywords, _ = self.keywords.list(category_id=setting.category_id, limit=1000)
        return sorted(keywords, key=lambda keyword: (keyword.keyword, keyword.language))

    def active_keywords(
        self,
        setting: CategoryDiscoverySetting,
        target_sources: tuple[str, ...],
    ) -> list[Keyword]:
        return self.keywords.list_active_in_category(
            setting.category_id,
            tuple(sorted(target_sources)),
        )

    def keyword_groups(self, setting: CategoryDiscoverySetting) -> dict[str, list[Keyword]]:
        return {
            "youtube": self.active_keywords(
                setting,
                tuple(sorted(YOUTUBE_TARGET_SOURCES)),
            ),
            "web": self.active_keywords(
                setting,
                tuple(sorted(WEB_TARGET_SOURCES)),
            ),
        }

    # -- updates -----------------------------------------------------------

    def update(
        self,
        category: Category,
        payload: DiscoverySettingsUpdate,
    ) -> CategoryDiscoverySetting:
        setting = self.get_or_create(category)
        data = payload.model_dump(exclude_unset=True)

        if "enabled" in data and data["enabled"] is not None:
            setting.enabled = bool(data["enabled"])

        if "languages" in data and data["languages"] is not None:
            languages = list(data["languages"])
            if not 1 <= len(languages) <= 10:
                raise BusinessRuleError("Between 1 and 10 languages are required")
            setting.languages = languages

        if "sources" in data and data["sources"] is not None:
            current = dict(setting.sources or {})
            merged: dict[str, dict[str, bool]] = {}
            for key in SOURCE_KEYS:
                enabled = bool((current.get(key) or {}).get("enabled", True))
                merged[key] = {"enabled": enabled}
            for key, config in data["sources"].items():
                if key not in SOURCE_KEYS:
                    raise BusinessRuleError(f"Unknown discovery source: {key}")
                merged[key] = {"enabled": bool(config["enabled"])}
            setting.sources = merged
        elif setting.sources is None:
            setting.sources = copy.deepcopy(DEFAULT_SOURCES)

        if "domains" in data and data["domains"] is not None:
            try:
                normalized = [normalize_domain(domain) for domain in data["domains"]]
            except ValueError as exc:
                raise BusinessRuleError(str(exc)) from None
            if len(normalized) > MAX_DOMAINS:
                raise BusinessRuleError(f"At most {MAX_DOMAINS} domains are allowed")
            deduplicated: list[str] = []
            for domain in normalized:
                if domain not in deduplicated:
                    deduplicated.append(domain)
            setting.domains = deduplicated

        if "schedule_frequency" in data and data["schedule_frequency"] is not None:
            frequency = str(data["schedule_frequency"])
            if frequency not in FREQUENCY_HOURS:
                raise BusinessRuleError("Schedule frequency must be daily, weekly or monthly")
            setting.schedule_frequency = frequency
            if "schedule_interval_hours" not in data or data["schedule_interval_hours"] is None:
                setting.schedule_interval_hours = FREQUENCY_HOURS[frequency]

        if "schedule_interval_hours" in data and data["schedule_interval_hours"] is not None:
            interval = int(data["schedule_interval_hours"])
            if not 1 <= interval <= 8760:
                raise BusinessRuleError("Schedule interval must be between 1 and 8760 hours")
            setting.schedule_interval_hours = interval

        if "max_results" in data and data["max_results"] is not None:
            maximum = int(data["max_results"])
            if not 1 <= maximum <= 100:
                raise BusinessRuleError("max_results must be between 1 and 100")
            setting.max_results = maximum

        if "lookback_days" in data and data["lookback_days"] is not None:
            lookback = int(data["lookback_days"])
            if not 1 <= lookback <= 365:
                raise BusinessRuleError("lookback_days must be between 1 and 365")
            setting.lookback_days = lookback

        self.db.commit()
        return setting

    # -- schedule ----------------------------------------------------------

    def next_run_at(self, setting: CategoryDiscoverySetting) -> datetime | None:
        if setting.last_run_at is None:
            return None
        return setting.last_run_at + timedelta(hours=setting.schedule_interval_hours)

    def is_due(
        self,
        setting: CategoryDiscoverySetting,
        now: datetime | None = None,
    ) -> bool:
        if not setting.enabled:
            return False
        if setting.last_run_at is None:
            return True
        moment = now or datetime.now(UTC)
        next_run = self.next_run_at(setting)
        return next_run is not None and next_run <= moment

    def has_active_run(self, category_id: uuid.UUID) -> SourceDiscoveryRun | None:
        newer_than = datetime.now(UTC) - timedelta(hours=self.app_settings.discovery_active_run_timeout_hours)
        return self.runs.active_for_category(category_id, newer_than=newer_than)

    def schedule_entry(
        self,
        setting: CategoryDiscoverySetting,
        active_run: SourceDiscoveryRun | None,
    ) -> dict[str, object]:
        category = setting.category
        return {
            "category_id": setting.category_id,
            "category_slug": category.slug if category else "",
            "category_name": category.name if category else "",
            "enabled": setting.enabled,
            "last_run_at": setting.last_run_at,
            "next_run_at": self.next_run_at(setting),
            "due": self.is_due(setting),
            "active_run_id": active_run.id if active_run else None,
        }

    def schedule_overview(self) -> list[dict[str, object]]:
        overview: list[dict[str, object]] = []
        for setting in self.list_for_categories():
            overview.append(
                self.schedule_entry(
                    setting,
                    self.has_active_run(setting.category_id),
                )
            )
        return overview

    def due_settings(self, now: datetime | None = None) -> list[CategoryDiscoverySetting]:
        due: list[CategoryDiscoverySetting] = []
        for setting in self.list_for_categories():
            if not self.is_due(setting, now):
                continue
            if self.has_active_run(setting.category_id) is not None:
                continue
            due.append(setting)
        return due

    def mark_run(self, setting: CategoryDiscoverySetting, when: datetime) -> None:
        setting.last_run_at = when
        self.db.commit()


__all__ = [
    "DEFAULT_FREQUENCY",
    "DEFAULT_INTERVAL_HOURS",
    "DEFAULT_LANGUAGES",
    "DEFAULT_LOOKBACK_DAYS",
    "DEFAULT_MAX_RESULTS",
    "DEFAULT_SOURCES",
    "FREQUENCY_HOURS",
    "SOURCE_KEYS",
    "DiscoverySettingsService",
]
