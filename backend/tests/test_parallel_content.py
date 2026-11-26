"""Phase 6: bounded parallel content generation.

``content_processes`` (runtime setting, bounds 1–8) sizes a thread pool for
the per-item generation phase. Each unit runs in its own database session and
one failing writer never aborts the other units. With ``content_processes=1``
the exact pre-Phase-6 sequential behaviour is preserved.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ProviderError
from app.models.content import ContentItem
from app.models.discovery import DiscoveryCycle
from app.models.editorial import ContentSelection
from app.models.enums import ContentItemStatus, DiscoveryCycleStatus, WorkflowStatus, WorkflowType
from app.models.research import ResearchBrief
from app.models.workflow import WorkflowRun
from app.providers.llm.base import LLMRequest, LLMResponse
from app.providers.llm.mock import MockLLMProvider
from app.services.content import ContentGenerationService
from app.services.runtime_settings import RuntimeSettingsService
from tests.factories import _brief, _category, _topic

# -------------------------------------------------------------------- helpers


def _settings() -> Settings:
    return Settings(environment="test")


def _cycle_with_telegram_topics(db: Session, count: int) -> tuple[DiscoveryCycle, list[ResearchBrief]]:
    category = _category(db, "ai")
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.COMPLETED.value,
        target_ai_count=count,
        target_academic_count=0,
        category_targets={},
    )
    db.add(cycle)
    db.flush()
    briefs: list[ResearchBrief] = []
    for index in range(1, count + 1):
        topic = _topic(db, cycle, category, f"موضوع موازی شماره‌ی {index}", 90.0 - index)
        briefs.append(_brief(db, topic))
    db.commit()
    return cycle, briefs


def _mixed_cycle(db: Session) -> DiscoveryCycle:
    """Two approved topics: one on reels, one on long-form (blog + youtube)."""
    category = _category(db, "ai")
    cycle = DiscoveryCycle(
        status=DiscoveryCycleStatus.COMPLETED.value,
        target_ai_count=2,
        target_academic_count=0,
        category_targets={},
    )
    db.add(cycle)
    db.flush()
    topics = [
        _topic(db, cycle, category, "موضوع ترکیبی یک", 91.0),
        _topic(db, cycle, category, "موضوع ترکیبی دو", 90.0),
    ]
    for topic in topics:
        _brief(db, topic)
    db.add(
        ContentSelection(
            topic_id=topics[0].id,
            discovery_cycle_id=cycle.id,
            selection_type="reels",
            category_id=topics[0].category_id,
            is_submitted=True,
            selected_at=datetime.now(UTC),
        )
    )
    db.add(
        ContentSelection(
            topic_id=topics[1].id,
            discovery_cycle_id=cycle.id,
            selection_type="long_form",
            category_id=topics[1].category_id,
            is_submitted=True,
            selected_at=datetime.now(UTC),
        )
    )
    db.commit()
    return cycle


class RendezvousProvider(MockLLMProvider):
    """Tracks real concurrency and blocks until ``expected`` calls overlap."""

    def __init__(self, expected: int) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._concurrent = 0
        self._release = threading.Event()
        self._expected = expected
        self.max_concurrent = 0

    def generate_structured(self, request: LLMRequest) -> LLMResponse:
        with self._lock:
            self._concurrent += 1
            self.max_concurrent = max(self.max_concurrent, self._concurrent)
            if self._concurrent >= self._expected:
                self._release.set()
        # Without real parallelism this wait times out and the run still
        # finishes — the assertions below detect the broken bound instead.
        self._release.wait(timeout=15)
        try:
            return super().generate_structured(request)
        finally:
            with self._lock:
                self._concurrent -= 1


class TelegramFailingProvider(MockLLMProvider):
    def generate_structured(self, request: LLMRequest) -> LLMResponse:
        if str(request.metadata.get("task", "")).startswith("telegram"):
            raise ProviderError("telegram writer boom")
        return super().generate_structured(request)


def _run(db: Session, cycle: DiscoveryCycle, provider: MockLLMProvider) -> tuple:
    workflow = WorkflowRun(
        workflow_type=WorkflowType.CONTENT_GENERATION.value,
        discovery_cycle_id=cycle.id,
        status=WorkflowStatus.PENDING.value,
        progress=0,
        extra_metadata={},
    )
    db.add(workflow)
    db.commit()
    service = ContentGenerationService(db, llm_provider=provider, settings=_settings())
    result = service.ensure_cycle_content(cycle.id, workflow)
    return result, workflow


# ---------------------------------------------------------------------- tests


def test_parallel_generation_respects_the_configured_bound(db: Session, seeded) -> None:
    cycle, _briefs = _cycle_with_telegram_topics(db, 4)
    RuntimeSettingsService(db).update_limits({"content_processes": 2})
    provider = RendezvousProvider(expected=2)

    result, workflow = _run(db, cycle, provider)

    assert result.counts["generated"] == 4, result.counts
    assert result.status == WorkflowStatus.COMPLETED.value
    # Both parallelism (>= 2 observed) and the bound (never more than 2).
    assert provider.max_concurrent >= 2, "generation did not run in parallel"
    assert provider.max_concurrent <= 2, "the content_processes bound was exceeded"
    assert workflow.status == WorkflowStatus.COMPLETED.value


def test_extra_processes_are_clamped_to_unit_count(db: Session, seeded) -> None:
    cycle, _briefs = _cycle_with_telegram_topics(db, 2)
    RuntimeSettingsService(db).update_limits({"content_processes": 8})
    provider = RendezvousProvider(expected=2)

    result, _workflow = _run(db, cycle, provider)

    assert result.counts["generated"] == 2
    assert provider.max_concurrent == 2


def test_sequential_path_when_content_processes_is_one(db: Session, seeded) -> None:
    cycle, _briefs = _cycle_with_telegram_topics(db, 4)
    RuntimeSettingsService(db).update_limits({"content_processes": 1})
    provider = RendezvousProvider(expected=1)

    result, _workflow = _run(db, cycle, provider)

    assert result.counts["generated"] == 4
    assert result.status == WorkflowStatus.COMPLETED.value
    assert provider.max_concurrent == 1, "workers=1 must behave exactly like the pre-Phase-6 path"


def test_per_item_isolation_one_writer_failure_does_not_abort_the_rest(db: Session, seeded) -> None:
    cycle = _mixed_cycle(db)
    RuntimeSettingsService(db).update_limits({"content_processes": 3})

    result, workflow = _run(db, cycle, TelegramFailingProvider())

    # 2 telegram (fail) + 1 reels + 1 blog + 1 youtube (generated).
    assert result.counts == {
        "generated": 3,
        "skipped": 0,
        "failed": 2,
        "total": 5,
        "telegram": 2,
        "reels": 1,
        "blog": 1,
        "youtube": 1,
    }, result.counts
    assert result.status == WorkflowStatus.PARTIAL.value
    assert workflow.status == WorkflowStatus.PARTIAL.value

    items = list(db.scalars(select(ContentItem).where(ContentItem.discovery_cycle_id == cycle.id)))
    by_channel = {item.channel: item for item in items}
    assert by_channel["telegram"].status == ContentItemStatus.FAILED.value
    assert "boom" in (by_channel["telegram"].error_message or "")
    assert by_channel["blog"].body
    assert by_channel["youtube"].body
    assert by_channel["instagram_reels"].body


def test_parallel_units_persist_independent_sessions(db: Session, seeded) -> None:
    """Every unit's rows are visible after the run — no lost writes."""
    cycle, _briefs = _cycle_with_telegram_topics(db, 6)
    RuntimeSettingsService(db).update_limits({"content_processes": 4})
    provider = RendezvousProvider(expected=4)

    result, _workflow = _run(db, cycle, provider)

    assert result.counts["generated"] == 6
    db.expire_all()
    items = list(db.scalars(select(ContentItem).where(ContentItem.discovery_cycle_id == cycle.id)))
    assert len(items) == 6
    assert all(item.status == ContentItemStatus.GENERATED.value for item in items)
    assert all(item.body for item in items)
    assert len({item.content_hash for item in items}) == 6
