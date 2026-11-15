"""Discovery settings, keyword grouping and schedule tests (no network)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.domain.discovery import SOURCE_KEYS
from app.models.catalog import Category, Keyword
from app.models.sources import SourceDiscoveryRun
from app.repositories.catalog import CategoryRepository, KeywordRepository
from app.schemas.source_discovery import DiscoverySettingsUpdate
from app.seed import seed_all
from app.services.discovery_settings import DiscoverySettingsService


def _category(db: Session, slug: str) -> Category:
    category = CategoryRepository(db).get_by_slug(slug)
    assert category is not None
    return category


def test_defaults_are_created_once_and_are_stable(db: Session, seeded) -> None:
    service = DiscoverySettingsService(db)
    category = Category(name="Defaults", slug="defaults", is_active=True)
    db.add(category)
    db.commit()

    first = service.get_or_create(category)
    second = service.get_or_create(category)

    assert first.id == second.id
    assert first.enabled is True
    assert first.languages == ["fa", "en"]
    assert first.sources == {key: {"enabled": True} for key in SOURCE_KEYS}
    assert first.domains == []
    assert first.schedule_frequency == "weekly"
    assert first.schedule_interval_hours == 168
    assert first.max_results == 20
    assert first.lookback_days == 30
    assert service.next_run_at(first) is None
    assert service.is_due(first) is True


def test_keyword_groups_follow_keyword_target_source(db: Session, seeded) -> None:
    service = DiscoverySettingsService(db)

    academic_setting = service.get_or_create(_category(db, "academic"))
    academic = service.keyword_groups(academic_setting)
    assert len(academic["youtube"]) == 10
    assert {keyword.language for keyword in academic["youtube"]} == {"fa"}
    assert {keyword.target_source for keyword in academic["youtube"]} == {"youtube"}
    assert len(academic["web"]) == 17
    assert {keyword.language for keyword in academic["web"]} == {"en"}
    assert all(keyword.target_source == "duckduckgo" for keyword in academic["web"])
    assert len(service.keywords_for(academic_setting)) == 27

    ai_setting = service.get_or_create(_category(db, "ai"))
    ai = service.keyword_groups(ai_setting)
    assert len(ai["web"]) == 31
    assert ai["youtube"] == []
    assert len(service.keywords_for(ai_setting)) == 31


def test_active_keywords_query_filters_in_sql(db: Session, seeded) -> None:
    academic = _category(db, "academic")
    db.add(
        Keyword(
            category_id=academic.id,
            keyword="inactive-keyword",
            language="en",
            target_source="youtube",
            is_active=False,
        )
    )
    db.commit()
    repository = KeywordRepository(db)

    youtube = repository.list_active_in_category(academic.id, ("youtube",))

    assert {keyword.target_source for keyword in youtube} == {"youtube"}
    assert all(keyword.category_id == academic.id for keyword in youtube)
    assert all(keyword.is_active for keyword in youtube)
    assert "inactive-keyword" not in {keyword.keyword for keyword in youtube}
    assert [(keyword.keyword, keyword.language) for keyword in youtube] == sorted(
        (keyword.keyword, keyword.language) for keyword in youtube
    )

    mixed = repository.list_active_in_category(academic.id, ("youtube", "duckduckgo"))
    assert {keyword.target_source for keyword in mixed} == {"youtube", "duckduckgo"}
    assert len(mixed) == 27
    assert repository.list_active_in_category(academic.id, ("nonexistent",)) == []


def test_update_persists_settings_sources_and_normalized_domains(db: Session, seeded) -> None:
    service = DiscoverySettingsService(db)
    category = _category(db, "academic")

    updated = service.update(
        category,
        DiscoverySettingsUpdate(
            enabled=False,
            languages=["fa", "en"],
            sources={"youtube_latest": {"enabled": False}},
            domains=["https://www.Example.com/path", "example.com", "news.example.org"],
            schedule_frequency="daily",
            max_results=7,
            lookback_days=14,
        ),
    )

    assert updated.enabled is False
    assert updated.languages == ["fa", "en"]
    assert updated.sources["youtube_latest"] == {"enabled": False}
    assert updated.sources["youtube_popular"] == {"enabled": True}
    assert updated.sources["rss"] == {"enabled": True}
    assert updated.domains == ["example.com", "news.example.org"]
    assert updated.schedule_frequency == "daily"
    assert updated.schedule_interval_hours == 24
    assert updated.max_results == 7
    assert updated.lookback_days == 14

    explicit_interval = service.update(
        category,
        DiscoverySettingsUpdate(schedule_frequency="weekly", schedule_interval_hours=48),
    )
    assert explicit_interval.schedule_frequency == "weekly"
    assert explicit_interval.schedule_interval_hours == 48


@pytest.mark.parametrize(
    "payload",
    [
        {"sources": {"unknown_source": {"enabled": True}}},
        {"sources": {"rss": {"enabled": True, "extra": True}}},
        {"domains": ["ftp://example.com"]},
        {"domains": ["localhost"]},
        {"domains": ["not a host"]},
        {"languages": []},
        {"languages": ["a"]},
        {"schedule_frequency": "hourly"},
        {"max_results": 0},
        {"max_results": 101},
        {"lookback_days": 0},
        {"schedule_interval_hours": 0},
    ],
)
def test_update_schema_rejects_invalid_payloads(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        DiscoverySettingsUpdate(**payload)


def test_next_run_and_due_window(db: Session, seeded) -> None:
    service = DiscoverySettingsService(db)
    setting = service.get_or_create(_category(db, "ai"))
    now = datetime(2026, 11, 15, 12, tzinfo=UTC)

    setting.last_run_at = now - timedelta(hours=169)
    db.commit()
    assert service.is_due(setting, now) is True
    assert service.next_run_at(setting) == setting.last_run_at + timedelta(hours=168)

    setting.last_run_at = now - timedelta(hours=1)
    db.commit()
    assert service.is_due(setting, now) is False

    setting.enabled = False
    db.commit()
    assert service.is_due(setting, now) is False


def test_schedule_overview_reports_active_run(db: Session, seeded) -> None:
    service = DiscoverySettingsService(db)
    category = _category(db, "academic")
    run = SourceDiscoveryRun(
        label="run_2026_900",
        status="pending",
        trigger="manual",
        category_ids=[str(category.id)],
        sources_requested=["rss"],
        stats={},
        errors=[],
    )
    db.add(run)
    db.commit()

    entries = {entry["category_id"]: entry for entry in service.schedule_overview()}
    entry = entries[category.id]
    assert entry["category_slug"] == "academic"
    assert entry["category_name"] == "Academic"
    assert entry["active_run_id"] == run.id
    assert entry["due"] is True
    assert service.has_active_run(category.id) is not None
    assert category.id not in {setting.category_id for setting in service.due_settings()}


def test_seed_creates_discovery_defaults_idempotently(db: Session, seeded) -> None:
    assert seeded.categories_created == 2
    assert seeded.keywords_created == 58
    assert seeded.discovery_settings_created == 2

    second = seed_all(db)

    assert second.categories_created == 0
    assert second.keywords_created == 0
    assert second.discovery_settings_created == 0
    assert second.courses_created == 0
    assert second.details["categories_total"] == 2
    assert second.details["keywords_total"] == 58
