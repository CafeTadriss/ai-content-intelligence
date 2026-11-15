"""Due-run selection and the optional in-process discovery scheduler."""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError
from app.models.catalog import Category
from app.models.sources import SourceDiscoveryRun
from app.services.discovery_settings import DiscoverySettingsService
from app.services.source_discovery import SourceDiscoveryService, execute_source_discovery

logger = logging.getLogger(__name__)


def run_due(
    db: Session,
    *,
    trigger: str = "scheduled",
    categories: Sequence[Category] | None = None,
) -> tuple[list[SourceDiscoveryRun], list[dict[str, object]]]:
    """Create one run per due category; active runs suppress duplicates.

    The check is based on persisted state, not wall-clock precision, so calling
    this twice in the same minute cannot create two runs for one category.
    """
    settings_service = DiscoverySettingsService(db)
    discovery = SourceDiscoveryService(db, settings_service=settings_service)

    selected = settings_service.list_for_categories(categories)

    created: list[SourceDiscoveryRun] = []
    skipped: list[dict[str, object]] = []

    for setting in selected:
        category = setting.category
        reason: str | None = None
        if not setting.enabled:
            reason = "disabled"
        elif settings_service.has_active_run(setting.category_id) is not None:
            reason = "active_run"
        elif not settings_service.is_due(setting, datetime.now(UTC)):
            reason = "not_due"

        if reason is not None:
            skipped.append(
                {
                    "category_id": str(setting.category_id),
                    "category_slug": category.slug if category else "",
                    "reason": reason,
                }
            )
            continue

        try:
            run = discovery.create_run(
                category_ids=[setting.category_id],
                sources=None,
                trigger=trigger,
            )
        except BusinessRuleError:
            # A category can be enabled while all of its sources are disabled.
            # Skip it without aborting the tick so later categories still run.
            skipped.append(
                {
                    "category_id": str(setting.category_id),
                    "category_slug": category.slug if category else "",
                    "reason": "no_sources",
                }
            )
            continue
        created.append(run)

    return created, skipped


class DiscoveryScheduler:
    """Opt-in daemon loop that reuses the same due-run service as the API."""

    def __init__(self, *, settings: Settings | None = None, tick_seconds: int | None = None) -> None:
        self.settings = settings or get_settings()
        self.tick_seconds = tick_seconds or self.settings.discovery_scheduler_tick_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="discovery-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is None:
            return
        thread.join(timeout=5)
        if thread.is_alive():
            # Never block shutdown for a full tick; the thread is a daemon and
            # will exit once it observes the stop event.
            logger.warning(
                "discovery_scheduler_thread_still_alive",
                extra={"extra_fields": {"tick_seconds": self.tick_seconds}},
            )
            return
        self._thread = None

    def _loop(self) -> None:
        while not self._stop.wait(self.tick_seconds):
            self.tick()

    def tick(self) -> None:
        from app.db.session import SessionLocal

        try:
            with SessionLocal() as db:
                runs, _ = run_due(db)
            for run in runs:
                execute_source_discovery(run.id)
        except Exception:
            logger.exception("discovery_scheduler_tick_failed")


__all__ = ["DiscoveryScheduler", "run_due"]
