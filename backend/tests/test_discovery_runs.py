"""Run orchestration, schedule and automated-discovery API tests."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.v1.source_discovery import build_runner
from app.core.config import Settings
from app.core.errors import BusinessRuleError
from app.domain.discovery import SOURCE_KEYS
from app.main import app
from app.models.catalog import Category
from app.models.sources import SourceDiscoveryRun
from app.repositories.catalog import CategoryRepository
from app.services.discovery_scheduler import DiscoveryScheduler, run_due
from app.services.discovery_settings import DiscoverySettingsService
from app.services.input_sources import InputSourceService
from app.services.source_discovery import SourceDiscoveryService, execute_source_discovery
from tests.discovery_fakes import (
    FakeDiscoveryFetcher,
    FakeDiscoverySearchProvider,
    FakeFeedReader,
    FakeWebMetadataExtractor,
)


def _category(db: Session, slug: str = "runs-tests", name: str = "Runs Tests") -> Category:
    category = Category(name=name, slug=slug, is_active=True)
    db.add(category)
    db.commit()
    return category


def _seeded_category(db: Session, slug: str) -> Category:
    category = CategoryRepository(db).get_by_slug(slug)
    assert category is not None
    return category


def _service(db: Session, reader: FakeFeedReader | None = None) -> SourceDiscoveryService:
    return SourceDiscoveryService(
        db,
        settings=Settings(
            environment="test",
            youtube_api_key=None,
            web_discovery_enrich_limit=0,
        ),
        youtube=None,
        search=FakeDiscoverySearchProvider(),
        feed_reader=reader or FakeFeedReader(),
        fetcher=FakeDiscoveryFetcher(),
        web_metadata=FakeWebMetadataExtractor(),
    )


def _add_run(
    db: Session,
    label: str,
    *,
    status: str = "pending",
    category_ids: list[str] | None = None,
    created_at: datetime | None = None,
) -> SourceDiscoveryRun:
    values: dict[str, object] = {
        "label": label,
        "status": status,
        "trigger": "manual",
        "category_ids": category_ids or [],
        "sources_requested": ["rss"],
        "stats": {},
        "errors": [],
    }
    if created_at is not None:
        values["created_at"] = created_at
    run = SourceDiscoveryRun(**values)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _stats(*, created: int = 0, duplicates: int = 0) -> dict[str, object]:
    stats: dict[str, object] = {key: {"found": 0, "created": 0, "duplicates": 0, "failed": 0} for key in SOURCE_KEYS}
    stats["rss"] = {"found": created + duplicates, "created": created, "duplicates": duplicates, "failed": 0}
    stats.update({"quota_units_estimated": 0, "enrichment_used": 0, "enrichment_failed": 0})
    return stats


# -- service --------------------------------------------------------------


def test_run_labels_increment_per_year(db: Session) -> None:
    category = _category(db)
    service = _service(db)

    first = service.create_run(category_ids=[category.id], sources=["rss"], trigger="manual")
    second = service.create_run(category_ids=[category.id], sources=["rss"], trigger="manual")

    year = datetime.now(UTC).year
    assert first.label == f"run_{year}_001"
    assert second.label == f"run_{year}_002"
    assert first.status == "pending"
    assert first.trigger == "manual"
    assert first.category_ids == [str(category.id)]
    assert first.sources_requested == ["rss"]
    assert first.stats["rss"] == {"found": 0, "created": 0, "duplicates": 0, "failed": 0}
    assert first.stats["quota_units_estimated"] == 0


def test_terminal_run_is_not_executed_twice(db: Session) -> None:
    category = _category(db)
    service = _service(db)
    run = service.create_run(category_ids=[category.id], sources=["rss"], trigger="manual")

    first = service.execute(run.id)
    completed_at = first.completed_at
    stats = dict(first.stats)

    second = service.execute(run.id)

    assert first.status == "completed"
    assert second.status == "completed"
    assert second.completed_at == completed_at
    assert second.stats == stats


def test_final_status_rules() -> None:
    retryable = [{"code": "feed_failed", "retryable": True}]
    non_retryable = [{"code": "no_keywords", "retryable": False}]
    informational = [
        {"code": "source_disabled", "retryable": False},
        {"code": "category_disabled", "retryable": False},
    ]

    assert SourceDiscoveryService._final_status(_stats(), []) == "completed"
    assert SourceDiscoveryService._final_status(_stats(), retryable) == "failed"
    assert SourceDiscoveryService._final_status(_stats(created=1), retryable) == "partial"
    assert SourceDiscoveryService._final_status(_stats(duplicates=1), retryable) == "partial"
    # A non-retryable, non-informational error still means the run did no work.
    assert SourceDiscoveryService._final_status(_stats(), non_retryable) == "failed"
    assert SourceDiscoveryService._final_status(_stats(created=1), non_retryable) == "partial"
    assert SourceDiscoveryService._final_status(_stats(), informational) == "completed"
    assert SourceDiscoveryService._final_status(_stats(created=1), informational) == "completed"
    assert SourceDiscoveryService._final_status(_stats(), [{"code": "quota_exceeded", "retryable": False}]) == "failed"


def test_run_with_only_disabled_sources_is_completed(db: Session) -> None:
    category = _category(db)
    setting = DiscoverySettingsService(db).get_or_create(category)
    setting.sources = {key: {"enabled": False} for key in SOURCE_KEYS}
    db.commit()
    service = _service(db)

    run = service.create_run(category_ids=[category.id], sources=["rss"], trigger="manual")
    result = service.execute(run.id)

    assert result.status == "completed"
    assert [error["code"] for error in result.errors] == ["source_disabled"]
    assert result.stats["rss"] == {"found": 0, "created": 0, "duplicates": 0, "failed": 0}


def test_create_run_rejects_zero_enabled_sources(db: Session) -> None:
    category = _category(db)
    setting = DiscoverySettingsService(db).get_or_create(category)
    setting.sources = {key: {"enabled": False} for key in SOURCE_KEYS}
    db.commit()

    with pytest.raises(BusinessRuleError) as excinfo:
        _service(db).create_run(category_ids=[category.id], sources=None, trigger="manual")

    assert excinfo.value.details == {"category_ids": [str(category.id)]}


def test_failed_run_advances_last_run_at(db: Session, seeded, monkeypatch) -> None:
    academic = _seeded_category(db, "academic")
    setting = DiscoverySettingsService(db).get_or_create(academic)
    setting.last_run_at = None
    db.commit()
    service = _service(db)
    run_id = service.create_run(category_ids=[academic.id], sources=["rss"], trigger="scheduled").id

    def boom(self, ignored_run_id):
        raise RuntimeError("boom")

    monkeypatch.setattr(SourceDiscoveryService, "execute", boom)

    execute_source_discovery(run_id)

    db.expire_all()
    refreshed = DiscoverySettingsService(db).get_or_create(academic)
    assert refreshed.last_run_at is not None
    failed = service.runs.get(run_id)
    assert failed is not None
    assert failed.status == "failed"

    created, skipped = run_due(db, categories=[academic])
    assert created == []
    assert skipped == [
        {
            "category_id": str(academic.id),
            "category_slug": "academic",
            "reason": "not_due",
        }
    ]


def test_run_due_ignores_stale_pending_runs(db: Session, seeded) -> None:
    academic = _seeded_category(db, "academic")
    setting = DiscoverySettingsService(db).get_or_create(academic)
    setting.last_run_at = None
    db.commit()
    _add_run(
        db,
        "run_2026_800",
        status="pending",
        category_ids=[str(academic.id)],
        created_at=datetime.now(UTC) - timedelta(hours=7),
    )

    created, skipped = run_due(db, categories=[academic])

    assert len(created) == 1
    assert skipped == []

    suppressed, skipped_again = run_due(db, categories=[academic])
    assert suppressed == []
    assert skipped_again == [
        {
            "category_id": str(academic.id),
            "category_slug": "academic",
            "reason": "active_run",
        }
    ]


def test_run_due_skips_a_zero_source_category_without_aborting(db: Session, seeded) -> None:
    service = DiscoverySettingsService(db)
    ai = _seeded_category(db, "ai")
    academic = _seeded_category(db, "academic")

    ai_setting = service.get_or_create(ai)
    ai_setting.sources = {key: {"enabled": False} for key in SOURCE_KEYS}
    ai_setting.last_run_at = None
    academic_setting = service.get_or_create(academic)
    academic_setting.last_run_at = None
    db.commit()

    created, skipped = run_due(db)

    assert [run.category_ids for run in created] == [[str(academic.id)]]
    assert skipped == [
        {
            "category_id": str(ai.id),
            "category_slug": "ai",
            "reason": "no_sources",
        }
    ]


def test_scheduler_stop_does_not_wait_for_a_full_tick() -> None:
    scheduler = DiscoveryScheduler(tick_seconds=3600)
    scheduler.start()
    thread = scheduler._thread
    assert thread is not None

    started = time.monotonic()
    scheduler.stop()
    elapsed = time.monotonic() - started

    assert elapsed < 5
    assert not thread.is_alive()
    assert scheduler._thread is None


def test_run_due_creates_one_run_and_suppresses_active_runs(db: Session, seeded) -> None:
    academic = _seeded_category(db, "academic")

    created, skipped = run_due(db, categories=[academic])

    assert len(created) == 1
    assert skipped == []
    run = created[0]
    assert run.trigger == "scheduled"
    assert run.category_ids == [str(academic.id)]
    assert set(run.sources_requested) == set(SOURCE_KEYS)

    suppressed, skipped_again = run_due(db, categories=[academic])

    assert suppressed == []
    assert skipped_again == [
        {
            "category_id": str(academic.id),
            "category_slug": "academic",
            "reason": "active_run",
        }
    ]


def test_run_due_skips_disabled_and_not_due_categories(db: Session, seeded) -> None:
    service = DiscoverySettingsService(db)
    academic = _seeded_category(db, "academic")
    ai = _seeded_category(db, "ai")

    academic_setting = service.get_or_create(academic)
    academic_setting.last_run_at = datetime.now(UTC)
    ai_setting = service.get_or_create(ai)
    ai_setting.enabled = False
    db.commit()

    created, skipped = run_due(db)

    assert created == []
    reasons = {entry["category_slug"]: entry["reason"] for entry in skipped}
    assert reasons == {"academic": "not_due", "ai": "disabled"}


# -- settings API ---------------------------------------------------------


def test_settings_endpoints_return_and_update_category_settings(client: TestClient, db: Session, seeded) -> None:
    academic = _seeded_category(db, "academic")

    listing = client.get("/api/v1/discovery/settings")
    assert listing.status_code == 200
    payload = listing.json()
    assert {item["category_slug"] for item in payload} == {"academic", "ai"}

    detail = client.get(f"/api/v1/discovery/settings/{academic.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["category_slug"] == "academic"
    assert len(body["keywords"]) == 27
    assert set(body["sources"]) == set(SOURCE_KEYS)
    assert body["schedule"] == {
        "frequency": "weekly",
        "interval_hours": 168,
        "last_run_at": None,
        "next_run_at": None,
        "due": True,
    }

    updated = client.put(
        f"/api/v1/discovery/settings/{academic.id}",
        json={
            "enabled": False,
            "domains": ["https://www.Example.com/path", "example.com"],
            "schedule_frequency": "daily",
            "sources": {"youtube_popular": {"enabled": False}},
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["enabled"] is False
    assert body["domains"] == ["example.com"]
    assert body["schedule"]["frequency"] == "daily"
    assert body["schedule"]["interval_hours"] == 24
    assert body["sources"]["youtube_popular"] == {"enabled": False}
    assert body["sources"]["rss"] == {"enabled": True}

    invalid_source = client.put(
        f"/api/v1/discovery/settings/{academic.id}",
        json={"sources": {"bogus": {"enabled": True}}},
    )
    assert invalid_source.status_code == 422
    assert invalid_source.json()["error"]["code"] == "validation_error"

    invalid_domain = client.put(
        f"/api/v1/discovery/settings/{academic.id}",
        json={"domains": ["localhost"]},
    )
    assert invalid_domain.status_code == 422
    assert invalid_domain.json()["error"]["code"] == "validation_error"

    invalid_max = client.put(
        f"/api/v1/discovery/settings/{academic.id}",
        json={"max_results": 500},
    )
    assert invalid_max.status_code == 422
    assert invalid_max.json()["error"]["code"] == "validation_error"

    missing = client.get(f"/api/v1/discovery/settings/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


# -- runs API -------------------------------------------------------------


def test_runs_endpoint_paginates_and_returns_404(client: TestClient, db: Session, seeded) -> None:
    run_one = _add_run(db, "run_2026_900", status="completed")
    run_two = _add_run(db, "run_2026_901", status="partial")
    run_three = _add_run(db, "run_2026_902", status="failed")

    first_page = client.get("/api/v1/discovery/runs", params={"limit": 2, "offset": 0})
    assert first_page.status_code == 200
    body = first_page.json()
    assert body["total"] == 3
    assert body["limit"] == 2
    assert body["offset"] == 0
    assert len(body["items"]) == 2

    second_page = client.get("/api/v1/discovery/runs", params={"limit": 2, "offset": 2})
    assert second_page.status_code == 200
    assert len(second_page.json()["items"]) == 1

    seen = {item["id"] for item in body["items"]} | {item["id"] for item in second_page.json()["items"]}
    assert seen == {str(run_one.id), str(run_two.id), str(run_three.id)}

    missing = client.get(f"/api/v1/discovery/runs/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    bad_limit = client.get("/api/v1/discovery/runs", params={"limit": 0})
    assert bad_limit.status_code == 422
    assert bad_limit.json()["error"]["code"] == "validation_error"


def test_create_run_endpoint_uses_the_injected_runner(client: TestClient, db: Session, seeded) -> None:
    academic = _seeded_category(db, "academic")
    recorded: list[uuid.UUID] = []

    def runner(run_id: uuid.UUID) -> None:
        recorded.append(run_id)

    app.dependency_overrides[build_runner] = lambda: runner
    try:
        response = client.post(
            "/api/v1/discovery/runs",
            json={
                "category_ids": [str(academic.id)],
                "sources": ["rss"],
                "trigger": "manual",
            },
        )
        assert response.status_code == 202, response.text
        body = response.json()
        run_id = uuid.UUID(body["id"])
        assert body["status"] == "pending"
        assert body["sources_requested"] == ["rss"]
        assert body["stats"]["rss"] == {"found": 0, "created": 0, "duplicates": 0, "failed": 0}
        assert recorded == [run_id]

        detail = client.get(f"/api/v1/discovery/runs/{run_id}")
        assert detail.status_code == 200
        assert detail.json()["status"] == "pending"
    finally:
        app.dependency_overrides.pop(build_runner, None)


def test_create_run_endpoint_validates_input(client: TestClient, db: Session, seeded) -> None:
    academic = _seeded_category(db, "academic")

    unknown_source = client.post(
        "/api/v1/discovery/runs",
        json={"category_ids": [str(academic.id)], "sources": ["bogus"], "trigger": "manual"},
    )
    assert unknown_source.status_code == 422
    assert unknown_source.json()["error"]["code"] == "business_rule_violation"

    missing_category = client.post(
        "/api/v1/discovery/runs",
        json={"category_ids": [str(uuid.uuid4())], "sources": ["rss"], "trigger": "manual"},
    )
    assert missing_category.status_code == 404
    assert missing_category.json()["error"]["code"] == "not_found"

    invalid_trigger = client.post(
        "/api/v1/discovery/runs",
        json={"category_ids": [], "sources": ["rss"], "trigger": "hourly"},
    )
    assert invalid_trigger.status_code == 422
    assert invalid_trigger.json()["error"]["code"] == "validation_error"


def test_create_run_endpoint_rejects_zero_enabled_sources(client: TestClient, db: Session, seeded) -> None:
    academic = _seeded_category(db, "academic")
    disabled = {key: {"enabled": False} for key in SOURCE_KEYS}
    updated = client.put(
        f"/api/v1/discovery/settings/{academic.id}",
        json={"sources": disabled},
    )
    assert updated.status_code == 200, updated.text

    response = client.post(
        "/api/v1/discovery/runs",
        json={"category_ids": [str(academic.id)], "trigger": "manual"},
    )

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "business_rule_violation"
    assert body["error"]["details"] == {"category_ids": [str(academic.id)]}


def test_run_sources_endpoint_paginates_and_validates_run(client: TestClient, db: Session, seeded) -> None:
    academic = _seeded_category(db, "academic")
    run = _add_run(
        db,
        "run_2026_777",
        status="completed",
        category_ids=[str(academic.id)],
    )
    ingest = InputSourceService(db)
    for index in range(3):
        ingest.ingest(
            source_type="rss",
            input_method="automated",
            category=academic,
            dedupe_key=f"rss:run-source-{index}",
            title=f"Run source {index}",
            discovery={"discovery_run_id": run.label},
        )

    first_page = client.get(f"/api/v1/discovery/runs/{run.id}/sources", params={"limit": 2})
    assert first_page.status_code == 200
    body = first_page.json()
    assert body["total"] == 3
    assert len(body["items"]) == 2

    second_page = client.get(
        f"/api/v1/discovery/runs/{run.id}/sources",
        params={"limit": 2, "offset": 2},
    )
    assert second_page.status_code == 200
    assert len(second_page.json()["items"]) == 1

    source_ids = {item["source_id"] for item in body["items"]}
    source_ids |= {item["source_id"] for item in second_page.json()["items"]}
    assert len(source_ids) == 3
    assert all(item["discovery"]["discovery_run_id"] == run.label for item in body["items"])

    missing = client.get(f"/api/v1/discovery/runs/{uuid.uuid4()}/sources")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


# -- RSS feed API ---------------------------------------------------------


def test_rss_feed_crud_and_conflict(client: TestClient, db: Session, seeded) -> None:
    academic = _seeded_category(db, "academic")
    payload = {
        "category_id": str(academic.id),
        "feed_url": "https://example.com/feed.xml",
        "source_name": "Example Feed",
        "check_interval_minutes": 120,
        "max_items": 10,
    }

    created = client.post("/api/v1/discovery/rss-feeds", json=payload)
    assert created.status_code == 201, created.text
    feed = created.json()
    feed_id = feed["id"]
    assert feed["source_name"] == "Example Feed"
    assert feed["enabled"] is True
    assert feed["consecutive_failures"] == 0
    assert feed["last_status"] is None

    duplicate = client.post("/api/v1/discovery/rss-feeds", json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"

    listing = client.get(
        "/api/v1/discovery/rss-feeds",
        params={"category_id": str(academic.id)},
    )
    assert listing.status_code == 200
    assert listing.json()["total"] == 1

    patched = client.patch(
        f"/api/v1/discovery/rss-feeds/{feed_id}",
        json={"enabled": False, "max_items": 5, "source_name": "Updated Feed"},
    )
    assert patched.status_code == 200
    assert patched.json()["enabled"] is False
    assert patched.json()["max_items"] == 5
    assert patched.json()["source_name"] == "Updated Feed"

    invalid = client.post(
        "/api/v1/discovery/rss-feeds",
        json={
            "category_id": str(academic.id),
            "feed_url": "ftp://example.com/feed.xml",
            "source_name": "Invalid",
        },
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"

    deleted = client.delete(f"/api/v1/discovery/rss-feeds/{feed_id}")
    assert deleted.status_code == 204
    assert client.get("/api/v1/discovery/rss-feeds").json()["total"] == 0

    missing = client.patch(
        f"/api/v1/discovery/rss-feeds/{uuid.uuid4()}",
        json={"enabled": True},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_rss_feed_urls_are_canonicalized_and_conflict(client: TestClient, db: Session, seeded) -> None:
    academic = _seeded_category(db, "academic")

    created = client.post(
        "/api/v1/discovery/rss-feeds",
        json={
            "category_id": str(academic.id),
            "feed_url": "https://Example.com/feed?utm_source=x#frag",
            "source_name": "Canonical Feed",
        },
    )
    assert created.status_code == 201, created.text
    feed = created.json()
    feed_id = feed["id"]
    assert feed["feed_url"] == "https://example.com/feed"

    duplicate = client.post(
        "/api/v1/discovery/rss-feeds",
        json={
            "category_id": str(academic.id),
            "feed_url": "https://example.com/feed",
            "source_name": "Same Feed",
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"

    patched = client.patch(
        f"/api/v1/discovery/rss-feeds/{feed_id}",
        json={"max_items": 5},
    )
    assert patched.status_code == 200
    assert patched.json()["feed_url"] == "https://example.com/feed"
    assert patched.json()["max_items"] == 5

    deleted = client.delete(f"/api/v1/discovery/rss-feeds/{feed_id}")
    assert deleted.status_code == 204
    assert client.get("/api/v1/discovery/rss-feeds").json()["total"] == 0


# -- schedule API ---------------------------------------------------------


def test_run_due_endpoint_schedules_and_suppresses_duplicates(client: TestClient, db: Session, seeded) -> None:
    recorded: list[uuid.UUID] = []

    def runner(run_id: uuid.UUID) -> None:
        recorded.append(run_id)

    app.dependency_overrides[build_runner] = lambda: runner
    try:
        first = client.post("/api/v1/discovery/schedule/run-due")
        assert first.status_code == 202, first.text
        first_body = first.json()
        assert len(first_body["runs"]) == 2
        assert first_body["skipped"] == []
        assert len(recorded) == 2

        second = client.post("/api/v1/discovery/schedule/run-due")
        assert second.status_code == 202
        second_body = second.json()
        assert second_body["runs"] == []
        assert {entry["reason"] for entry in second_body["skipped"]} == {"active_run"}
        assert len(recorded) == 2

        schedule = client.get("/api/v1/discovery/schedule")
        assert schedule.status_code == 200
        entries = schedule.json()["categories"]
        assert len(entries) == 2
        assert all(entry["active_run_id"] is not None for entry in entries)
        assert all(entry["due"] is True for entry in entries)
    finally:
        app.dependency_overrides.pop(build_runner, None)
