"""Request and response schemas for automated discovery."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

from app.domain.discovery import SOURCE_KEYS
from app.schemas.common import ORMModel

MAX_DOMAINS = 20


def normalize_domain(value: str) -> str:
    """Normalize a preferred web domain to a bare lowercase host.

    Accepts ``example.com``, ``www.example.com`` and full URLs such as
    ``https://example.com/path``. No DNS resolution happens here.
    """
    text = str(value).strip()
    if not text:
        raise ValueError("Domain cannot be empty")

    candidate = text if "://" in text else f"https://{text}"
    parsed = urlsplit(candidate)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ValueError("Only http and https domains are allowed")

    host = (parsed.hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    if not host or host == "localhost" or "." not in host:
        raise ValueError("Domain must contain a public hostname")
    if any(character.isspace() for character in host) or "/" in host:
        raise ValueError("Domain must be a valid hostname")
    return host


def _normalize_domains(values: list[str]) -> list[str]:
    if len(values) > MAX_DOMAINS:
        raise ValueError(f"At most {MAX_DOMAINS} domains are allowed")
    normalized: list[str] = []
    for value in values:
        domain = normalize_domain(value)
        if domain not in normalized:
            normalized.append(domain)
    return normalized


class KeywordProjection(ORMModel):
    id: uuid.UUID
    keyword: str
    language: str
    target_source: str
    is_active: bool


class DiscoveryScheduleRead(BaseModel):
    frequency: str
    interval_hours: int
    last_run_at: datetime | None = None
    next_run_at: datetime | None = None
    due: bool


class DiscoverySettingsRead(BaseModel):
    category_id: uuid.UUID
    category_slug: str
    category_name: str
    enabled: bool
    languages: list[str]
    keywords: list[KeywordProjection]
    sources: dict[str, dict[str, bool]]
    domains: list[str]
    schedule: DiscoveryScheduleRead
    max_results: int
    lookback_days: int


class DiscoverySettingsUpdate(BaseModel):
    enabled: bool | None = None
    languages: list[str] | None = None
    sources: dict[str, dict[str, bool]] | None = None
    domains: list[str] | None = None
    schedule_frequency: Literal["daily", "weekly", "monthly"] | None = None
    schedule_interval_hours: int | None = Field(default=None, ge=1, le=8760)
    max_results: int | None = Field(default=None, ge=1, le=100)
    lookback_days: int | None = Field(default=None, ge=1, le=365)

    @field_validator("languages")
    @classmethod
    def _validate_languages(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        normalized: list[str] = []
        for raw in value:
            code = str(raw).strip().lower()
            if not 2 <= len(code) <= 8:
                raise ValueError("Language codes must be between 2 and 8 characters")
            if code not in normalized:
                normalized.append(code)
        if not 1 <= len(normalized) <= 10:
            raise ValueError("Between 1 and 10 languages are required")
        return normalized

    @field_validator("sources")
    @classmethod
    def _validate_sources(cls, value: dict[str, dict[str, bool]] | None) -> dict[str, dict[str, bool]] | None:
        if value is None:
            return None
        cleaned: dict[str, dict[str, bool]] = {}
        for key, config in value.items():
            if key not in SOURCE_KEYS:
                raise ValueError(f"Unknown discovery source: {key}")
            if not isinstance(config, dict) or set(config) != {"enabled"}:
                raise ValueError("Each source must be configured as {'enabled': bool}")
            if not isinstance(config["enabled"], bool):
                raise ValueError("Source 'enabled' must be a boolean")
            cleaned[key] = {"enabled": config["enabled"]}
        return cleaned

    @field_validator("domains")
    @classmethod
    def _validate_domains(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return _normalize_domains(value)


class SourceDiscoveryRunCreate(BaseModel):
    category_ids: list[uuid.UUID] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    trigger: Literal["manual", "scheduled"] = "manual"


class SourceDiscoveryRunRead(ORMModel):
    id: uuid.UUID
    label: str
    status: str
    trigger: str
    category_ids: list[str]
    sources_requested: list[str]
    stats: dict[str, Any]
    errors: list[dict[str, Any]]
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class ScheduleCategoryRead(BaseModel):
    category_id: uuid.UUID
    category_slug: str
    category_name: str
    enabled: bool
    last_run_at: datetime | None = None
    next_run_at: datetime | None = None
    due: bool
    active_run_id: uuid.UUID | None = None


class ScheduleOverviewRead(BaseModel):
    categories: list[ScheduleCategoryRead]


class RunDueResponse(BaseModel):
    runs: list[SourceDiscoveryRunRead]
    skipped: list[dict[str, Any]]


class RssFeedCreate(BaseModel):
    category_id: uuid.UUID
    feed_url: str = Field(min_length=1, max_length=2048)
    source_name: str = Field(min_length=1, max_length=255)
    enabled: bool = True
    check_interval_minutes: int = Field(default=1440, ge=5, le=10080)
    max_items: int = Field(default=20, ge=1, le=100)

    @field_validator("feed_url")
    @classmethod
    def _validate_feed_url(cls, value: str) -> str:
        text = value.strip()
        parsed = urlsplit(text)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Feed URL must be an absolute http(s) URL")
        return text


class RssFeedUpdate(BaseModel):
    source_name: str | None = Field(default=None, min_length=1, max_length=255)
    enabled: bool | None = None
    check_interval_minutes: int | None = Field(default=None, ge=5, le=10080)
    max_items: int | None = Field(default=None, ge=1, le=100)


class RssFeedRead(ORMModel):
    id: uuid.UUID
    category_id: uuid.UUID
    feed_url: str
    source_name: str
    enabled: bool
    check_interval_minutes: int
    max_items: int
    last_checked_at: datetime | None = None
    etag: str | None = None
    last_modified: str | None = None
    last_status: str | None = None
    last_error: str | None = None
    consecutive_failures: int
    created_at: datetime
    updated_at: datetime


__all__ = [
    "DiscoveryScheduleRead",
    "DiscoverySettingsRead",
    "DiscoverySettingsUpdate",
    "KeywordProjection",
    "RssFeedCreate",
    "RssFeedRead",
    "RssFeedUpdate",
    "RunDueResponse",
    "ScheduleCategoryRead",
    "ScheduleOverviewRead",
    "SourceDiscoveryRunCreate",
    "SourceDiscoveryRunRead",
    "normalize_domain",
]
