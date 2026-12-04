"""Content generation orchestration.

The service derives every generation task from persisted editorial state. API
callers cannot ask for an arbitrary number of items: every approved topic gets
one Telegram item, every submitted Reels selection gets one Reels script, and
the single submitted Long-form selection produces both Blog and YouTube items.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError, NotFoundError
from app.models.content import ContentItem, ContentPackage
from app.models.discovery import Topic
from app.models.enums import (
    ContentChannel,
    ContentItemStatus,
    ContentPackageStatus,
    SelectionType,
    WorkflowStatus,
)
from app.models.research import ResearchBrief
from app.models.workflow import LLMUsage, WorkflowRun
from app.providers.llm.base import LLMProvider
from app.repositories.content import ContentRepository
from app.repositories.discovery import TopicRepository, WorkflowRunRepository
from app.repositories.editorial import ContentSelectionRepository
from app.repositories.intelligence import ContentPlanRepository
from app.repositories.research import ResearchRepository
from app.services.cancellation import CANCEL_MESSAGE, WorkflowCancelled, ensure_not_cancelled
from app.services.runtime_settings import RuntimeSettingsService
from app.writers import build_writer
from app.writers.base.context import BriefContext, WriterContext, WriterResult

logger = logging.getLogger(__name__)

TERMINAL_ITEM_STATUSES = {
    ContentItemStatus.GENERATED.value,
    ContentItemStatus.QUALITY_CHECK.value,
    ContentItemStatus.REVIEW.value,
    ContentItemStatus.APPROVED.value,
}

READY_ITEM_STATUSES = TERMINAL_ITEM_STATUSES


def refresh_package_statuses(db: Session, cycle_id: uuid.UUID) -> None:
    """Recompute stored package statuses from the current item rows."""

    content = ContentRepository(db)
    packages = content.list_packages(cycle_id)
    expected_channels: dict[uuid.UUID, set[str]] = defaultdict(set)
    for item in content.list_cycle_items(cycle_id):
        expected_channels[item.topic_id].add(item.channel)

    for package in packages:
        items = package.items
        channels = expected_channels.get(package.topic_id, set())
        statuses = {item.channel: item.status for item in items}
        if not items:
            package.status = ContentPackageStatus.PENDING.value
            continue

        failed = any(
            status in {ContentItemStatus.FAILED.value, ContentItemStatus.REJECTED.value} for status in statuses.values()
        ) or len(statuses) < len(channels)
        ready = sum(1 for status in statuses.values() if status in READY_ITEM_STATUSES)
        if failed:
            package.status = ContentPackageStatus.PARTIAL.value
        elif ready == len(channels):
            package.status = ContentPackageStatus.COMPLETED.value
        else:
            package.status = ContentPackageStatus.IN_PROGRESS.value


@dataclass
class ContentTask:
    topic: Topic
    channel: ContentChannel
    brief: ResearchBrief


@dataclass
class ParallelUnit:
    """A prepared, session-independent description of one generation task.

    The parallel path reloads everything by id inside its own per-thread
    session, so ORM objects from the planning session are never shared across
    threads.
    """

    topic_id: uuid.UUID
    topic_title: str
    category_slug: str
    channel: str
    brief_id: uuid.UUID
    item_id: uuid.UUID


@dataclass
class GenerationItemResult:
    topic_id: uuid.UUID
    topic_title: str
    channel: str
    category_slug: str
    status: str
    item_id: uuid.UUID | None = None
    prompt_version: int | None = None
    error: str | None = None


@dataclass
class ContentCycleResult:
    cycle_id: uuid.UUID
    status: str
    results: list[GenerationItemResult] = field(default_factory=list)

    @property
    def counts(self) -> dict[str, int]:
        counter = Counter(result.status for result in self.results)
        by_channel: dict[str, dict[str, int]] = defaultdict(dict)
        for result in self.results:
            by_channel.setdefault(result.channel, {}).setdefault(result.status, 0)
            by_channel[result.channel][result.status] += 1
        return {
            "generated": counter.get("generated", 0),
            "skipped": counter.get("skipped", 0),
            "failed": counter.get("failed", 0),
            "total": len(self.results),
            "telegram": sum(1 for result in self.results if result.channel == ContentChannel.TELEGRAM.value),
            "reels": sum(1 for result in self.results if result.channel == ContentChannel.INSTAGRAM_REELS.value),
            "blog": sum(1 for result in self.results if result.channel == ContentChannel.BLOG.value),
            "youtube": sum(1 for result in self.results if result.channel == ContentChannel.YOUTUBE.value),
        }


class ContentGenerationService:
    def __init__(
        self,
        db: Session,
        *,
        llm_provider: LLMProvider,
        settings: Settings | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.llm_provider = llm_provider
        self.topics = TopicRepository(db)
        self.research = ResearchRepository(db)
        self.selections = ContentSelectionRepository(db)
        self.content = ContentRepository(db)
        self.workflows = WorkflowRunRepository(db)

    # -------------------------------------------------------------- planning

    def build_plan(self, cycle_id: uuid.UUID) -> list[ContentTask]:
        approved = self.topics.list_approved(cycle_id)
        if not approved:
            raise BusinessRuleError("No approved topics are available for content generation.")

        # The configured targets in writer-config are editorial goals; the plan
        # follows the actual approved batch and submitted selections so lowered
        # numbers (e.g. for faster test runs) keep the pipeline end-to-end
        # usable.
        reels_topics = self._submitted_selection_topics(cycle_id, SelectionType.REELS.value)
        long_form_topics = self._submitted_selection_topics(cycle_id, SelectionType.LONG_FORM.value)

        approved_by_id = {topic.id: topic for topic in approved}
        for topic in reels_topics:
            if topic.id not in approved_by_id:
                raise BusinessRuleError(f"Reels topic '{topic.title}' is not an approved topic in this cycle.")
        for topic in long_form_topics:
            if topic.id not in approved_by_id:
                raise BusinessRuleError(f"Long-form topic '{topic.title}' is not an approved topic in this cycle.")
        briefs: dict[uuid.UUID, ResearchBrief] = {}
        missing: list[str] = []
        for topic in approved:
            brief = self.research.latest_brief_for_topic(topic.id)
            if brief is None:
                missing.append(topic.title)
            else:
                briefs[topic.id] = brief
        if missing:
            raise BusinessRuleError(
                f"All {len(approved)} approved topics need a Research Brief before content generation",
                details={"missing_count": len(missing), "missing_topics": missing[:10]},
            )

        tasks: list[ContentTask] = []
        reels_ids = {topic.id for topic in reels_topics}
        long_form_ids = {topic.id for topic in long_form_topics}
        for topic in approved:
            for channel in self._topic_channels(topic, reels_ids, long_form_ids):
                tasks.append(ContentTask(topic=topic, channel=channel, brief=briefs[topic.id]))

        self._validate_plan_counts(cycle_id, tasks)
        return tasks

    @staticmethod
    def _topic_channels(
        topic: Topic,
        reels_ids: set[uuid.UUID],
        long_form_ids: set[uuid.UUID],
    ) -> list[ContentChannel]:
        """Channels for one approved topic.

        An explicit human choice (``selected_channels``) is authoritative. A
        ``NULL`` value keeps the legacy plan: Telegram for every approved topic
        plus Reels/Blog/YouTube when the corresponding selection contains it.
        """

        if topic.selected_channels is not None:
            wanted = set(topic.selected_channels)
            return [channel for channel in ContentChannel if channel.value in wanted]

        channels = [ContentChannel.TELEGRAM]
        if topic.id in reels_ids:
            channels.append(ContentChannel.INSTAGRAM_REELS)
        if topic.id in long_form_ids:
            channels.extend([ContentChannel.BLOG, ContentChannel.YOUTUBE])
        return channels

    def plan_snapshot(self, cycle_id: uuid.UUID, tasks: list[ContentTask]) -> dict[str, Any]:
        """Serialize the derived plan so it can be persisted and inspected."""

        expected = self._expected_counts(cycle_id)
        return {
            "cycle_id": str(cycle_id),
            "total_tasks": len(tasks),
            "expected_counts": expected,
            "tasks": [
                {
                    "topic_id": str(task.topic.id),
                    "topic_title": task.topic.title,
                    "category_slug": task.topic.category.slug if task.topic.category else "",
                    "channel": task.channel.value,
                    "brief_id": str(task.brief.id),
                    "brief_version": task.brief.version,
                    "brief_validation_status": task.brief.validation_status,
                }
                for task in tasks
            ],
        }

    def persist_plan(
        self,
        cycle_id: uuid.UUID,
        tasks: list[ContentTask],
        *,
        created_by: str | None = None,
    ) -> dict[str, Any]:
        """Upsert the plan snapshot. Committing stays the caller's decision."""

        snapshot = self.plan_snapshot(cycle_id, tasks)
        ContentPlanRepository(self.db).upsert(cycle_id, snapshot, created_by=created_by)
        return snapshot

    def _submitted_selection_topics(self, cycle_id: uuid.UUID, selection_type: str) -> list[Topic]:
        rows = self.selections.list_for_cycle(cycle_id, selection_type)
        if not rows:
            # No selection rows: that channel is simply not part of this cycle.
            return []
        if not all(row.is_submitted for row in rows):
            raise BusinessRuleError(f"The {selection_type} selection must be submitted before content generation.")
        return [row.topic for row in rows]

    def _expected_counts(self, cycle_id: uuid.UUID) -> dict[str, int]:
        """Expected items per channel, derived from the actual editorial state.

        The counts follow what is really approved and submitted in this cycle
        instead of the configured targets, so the packages view stays
        consistent with generation when the writer-config numbers change.
        """
        approved = self.topics.list_approved(cycle_id)
        reels_rows = self.selections.list_for_cycle(cycle_id, SelectionType.REELS.value)
        long_form_rows = self.selections.list_for_cycle(cycle_id, SelectionType.LONG_FORM.value)
        reels_ids = {row.topic_id for row in reels_rows if row.is_submitted}
        long_form_ids = {row.topic_id for row in long_form_rows if row.is_submitted}
        counts: Counter[str] = Counter()
        for topic in approved:
            for channel in self._topic_channels(topic, reels_ids, long_form_ids):
                counts[channel.value] += 1
        return {
            channel.value: counts.get(channel.value, 0)
            for channel in ContentChannel
        }

    def _validate_plan_counts(self, cycle_id: uuid.UUID, tasks: list[ContentTask]) -> None:
        counts = Counter(task.channel.value for task in tasks)
        expected = self._expected_counts(cycle_id)
        # Zero-count channels are absent from the Counter; normalize both sides.
        derived = {channel.value: counts.get(channel.value, 0) for channel in ContentChannel}
        if derived != expected or len(tasks) != sum(expected.values()):
            raise BusinessRuleError(
                "Derived generation plan does not match the current editorial state.",
                details={"derived": derived, "expected": expected, "total": len(tasks)},
            )

    # ------------------------------------------------------------ execution

    def ensure_cycle_content(
        self,
        cycle_id: uuid.UUID,
        workflow: WorkflowRun,
        *,
        force: bool = False,
    ) -> ContentCycleResult:
        tasks = self.build_plan(cycle_id)
        # The plan that drove this run is persisted before the first item is
        # generated, so an interrupted run can be audited against its plan.
        self.persist_plan(cycle_id, tasks, created_by="workflow")
        self.db.commit()
        result = ContentCycleResult(cycle_id=cycle_id, status=WorkflowStatus.RUNNING.value)
        total = len(tasks)

        # Phase A (planning session): resolve packages/items and record skips.
        # Cheap DB bookkeeping — always sequential, on this session.
        units: list[ParallelUnit] = []
        for task in tasks:
            ensure_not_cancelled(self.db, workflow.id)
            try:
                prepared = self._prepare_task(cycle_id, task, workflow=workflow, force=force)
            except WorkflowCancelled:
                raise
            except Exception as exc:
                logger.exception(
                    "content_generation_prepare_failed",
                    extra={
                        "topic_id": str(task.topic.id),
                        "extra_fields": {"channel": task.channel.value, "error": str(exc)},
                    },
                )
                prepared = GenerationItemResult(
                    topic_id=task.topic.id,
                    topic_title=task.topic.title,
                    channel=task.channel.value,
                    category_slug=task.topic.category.slug if task.topic.category else "",
                    status="failed",
                    error=str(exc)[:2000],
                )
            if isinstance(prepared, GenerationItemResult):
                result.results.append(prepared)
            else:
                units.append(prepared)
            self.db.commit()

        # Phase B (generation): bounded parallelism sized by the runtime
        # ``content_processes`` setting. With 1 worker (or a single task) the
        # sequential path from before this phase runs unchanged.
        generated_results = self._run_generation_units(units, workflow)
        for item_result in generated_results:
            if item_result.status == "cancelled":
                # A cancelled unit means cancellation was requested after the
                # planning phase; finalize as cancelled like the sequential
                # path does.
                raise WorkflowCancelled(CANCEL_MESSAGE)
            result.results.append(item_result)

        index = len(result.results) - 1
        workflow.progress = min(95, int(95 * (index + 1) / max(1, total)))
        workflow.extra_metadata = result.counts
        refresh_package_statuses(self.db, cycle_id)
        self.db.commit()

        generated = result.counts["generated"]
        skipped = result.counts["skipped"]
        failed = result.counts["failed"]
        if generated + skipped == 0:
            result.status = WorkflowStatus.FAILED.value
        elif failed > 0:
            result.status = WorkflowStatus.PARTIAL.value
        else:
            result.status = WorkflowStatus.COMPLETED.value

        workflow.status = result.status
        workflow.progress = 100
        workflow.completed_at = datetime.now(UTC)
        workflow.extra_metadata = result.counts
        self._refresh_package_statuses(cycle_id)
        self.db.commit()
        return result

    def _parallel_workers(self, unit_count: int) -> int:
        """Worker count from the runtime ``content_processes`` setting."""
        try:
            configured = RuntimeSettingsService(self.db).get("content_processes")
        except Exception:
            configured = 1
        workers = max(1, min(int(configured), unit_count)) if unit_count else 0
        return workers

    def _run_generation_units(self, units: list[ParallelUnit], workflow: WorkflowRun) -> list[GenerationItemResult]:
        """Generate every prepared unit, in order, with bounded parallelism."""
        if not units:
            return []
        workers = self._parallel_workers(len(units))
        if workers <= 1 or len(units) == 1:
            results: list[GenerationItemResult] = []
            for index, unit in enumerate(units):
                ensure_not_cancelled(self.db, workflow.id)
                item_result = self._generate_unit_sequential(unit, workflow)
                results.append(item_result)
                workflow.progress = min(95, int(95 * (index + 1) / len(units)))
                self.db.commit()
            return results

        return self._generate_parallel(units, workflow, workers=workers)

    def _generate_unit_sequential(self, unit: ParallelUnit, workflow: WorkflowRun) -> GenerationItemResult:
        """Generate one prepared unit on the planning session (workers = 1)."""
        topic = self.db.get(Topic, unit.topic_id)
        brief = self.db.get(ResearchBrief, unit.brief_id)
        item = self.db.get(ContentItem, unit.item_id)
        if topic is None or brief is None or item is None:
            return GenerationItemResult(
                topic_id=unit.topic_id,
                topic_title=unit.topic_title,
                channel=unit.channel,
                category_slug=unit.category_slug,
                status="failed",
                item_id=unit.item_id,
                error="Task rows disappeared during generation",
            )
        try:
            return self._run_generation(unit=unit, item=item, topic=topic, brief=brief, workflow=workflow)
        except WorkflowCancelled:
            raise
        except Exception as exc:
            logger.exception(
                "content_generation_task_failed",
                extra={
                    "topic_id": str(unit.topic_id),
                    "extra_fields": {"channel": unit.channel, "error": str(exc)},
                },
            )
            return GenerationItemResult(
                topic_id=unit.topic_id,
                topic_title=unit.topic_title,
                channel=unit.channel,
                category_slug=unit.category_slug,
                status="failed",
                item_id=unit.item_id,
                error=str(exc)[:2000],
            )

    def _generate_parallel(
        self,
        units: list[ParallelUnit],
        workflow: WorkflowRun,
        *,
        workers: int,
    ) -> list[GenerationItemResult]:
        """Run units on a bounded thread pool, one session per task.

        Every worker opens its own short-lived session and reloads its rows by
        id, so ORM sessions are never shared across threads. Results are
        collected in submission order to keep deterministic output; progress is
        bumped as futures complete. Per-item failures are isolated: one broken
        writer never aborts the remaining units.
        """

        results: dict[int, GenerationItemResult] = {}
        done_count = 0
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="content-gen") as pool:
            futures = {
                pool.submit(self._generate_unit_in_thread, unit, workflow.id): index
                for index, unit in enumerate(units)
            }
            for future in as_completed(futures):
                index = futures[future]
                results[index] = future.result()
                done_count += 1
                workflow.progress = min(95, int(95 * done_count / len(units)))
                self.db.commit()
        return [results[index] for index in range(len(units))]

    def _generate_unit_in_thread(self, unit: ParallelUnit, workflow_id: uuid.UUID) -> GenerationItemResult:
        """Worker body: own session, fresh rows, isolated failure handling."""
        from app.db.session import SessionLocal

        try:
            with SessionLocal() as task_db:
                ensure_not_cancelled(task_db, workflow_id)
                topic = task_db.get(Topic, unit.topic_id)
                brief = task_db.get(ResearchBrief, unit.brief_id)
                item = task_db.get(ContentItem, unit.item_id)
                if topic is None or brief is None or item is None:
                    return GenerationItemResult(
                        topic_id=unit.topic_id,
                        topic_title=unit.topic_title,
                        channel=unit.channel,
                        category_slug=unit.category_slug,
                        status="failed",
                        item_id=unit.item_id,
                        error="Task rows disappeared during generation",
                    )
                task_service = ContentGenerationService(
                    task_db,
                    llm_provider=self.llm_provider,
                    settings=self.settings,
                )
                workflow = task_db.get(WorkflowRun, workflow_id)
                if workflow is None:
                    return GenerationItemResult(
                        topic_id=unit.topic_id,
                        topic_title=unit.topic_title,
                        channel=unit.channel,
                        category_slug=unit.category_slug,
                        status="failed",
                        item_id=unit.item_id,
                        error="Workflow disappeared during generation",
                    )
                return task_service._run_generation(unit=unit, item=item, topic=topic, brief=brief, workflow=workflow)
        except WorkflowCancelled:
            return GenerationItemResult(
                topic_id=unit.topic_id,
                topic_title=unit.topic_title,
                channel=unit.channel,
                category_slug=unit.category_slug,
                status="cancelled",
                item_id=unit.item_id,
            )
        except Exception as exc:
            logger.exception(
                "content_generation_task_failed",
                extra={
                    "topic_id": str(unit.topic_id),
                    "extra_fields": {"channel": unit.channel, "error": str(exc)},
                },
            )
            return GenerationItemResult(
                topic_id=unit.topic_id,
                topic_title=unit.topic_title,
                channel=unit.channel,
                category_slug=unit.category_slug,
                status="failed",
                item_id=unit.item_id,
                error=str(exc)[:2000],
            )

    def _run_generation(
        self,
        *,
        unit: ParallelUnit,
        item: ContentItem,
        topic: Topic,
        brief: ResearchBrief,
        workflow: WorkflowRun,
    ) -> GenerationItemResult:
        """Writer call plus persistence for one prepared unit (caller's session)."""
        category = topic.category
        category_slug = category.slug if category else unit.category_slug
        content_profile = category.content_profile if category else None
        writer = build_writer(
            channel=ContentChannel(unit.channel),
            category_slug=category_slug,
            content_profile=content_profile,
            llm_provider=self.llm_provider,
            settings=self.settings,
        )
        context = WriterContext(
            topic_id=topic.id,
            topic_title=topic.title,
            category_slug=category_slug,
            category_name=category.name if category else category_slug,
            brief=self._brief_context(topic, brief),
        )
        try:
            generated = writer.generate(context)
            self._persist_generated(item, generated, workflow)
            return GenerationItemResult(
                topic_id=topic.id,
                topic_title=topic.title,
                channel=unit.channel,
                category_slug=category_slug,
                status="generated",
                item_id=item.id,
                prompt_version=generated.prompt_version,
            )
        except Exception as exc:
            self._persist_failure(item, exc)
            return GenerationItemResult(
                topic_id=topic.id,
                topic_title=topic.title,
                channel=unit.channel,
                category_slug=category_slug,
                status="failed",
                item_id=item.id,
                prompt_version=item.prompt_version,
                error=str(exc),
            )

    def _prepare_task(
        self,
        cycle_id: uuid.UUID,
        task: ContentTask,
        *,
        workflow: WorkflowRun,
        force: bool = False,
    ) -> ParallelUnit | GenerationItemResult:
        """Create/refresh package + item rows and record skips (no LLM call)."""
        category = task.topic.category
        category_slug = category.slug if category else ""
        content_profile = category.content_profile if category else None
        prompt_name = self._prompt_name(task.channel, category_slug, content_profile)

        package = self.content.get_package_for_topic(task.topic.id)
        if package is None:
            package = self.content.add_package(
                ContentPackage(
                    topic_id=task.topic.id,
                    research_brief_id=task.brief.id,
                    status=ContentPackageStatus.IN_PROGRESS.value,
                )
            )
        else:
            package.research_brief_id = task.brief.id
            package.status = ContentPackageStatus.IN_PROGRESS.value
        self.db.flush()

        item = self.content.get_item_for_package_channel(package.id, task.channel.value)
        if item is None:
            item = self.content.add_item(
                ContentItem(
                    content_package_id=package.id,
                    topic_id=task.topic.id,
                    discovery_cycle_id=cycle_id,
                    channel=task.channel.value,
                    status=ContentItemStatus.PENDING.value,
                    prompt_name=prompt_name,
                    prompt_version=1,
                    body="",
                    structured_output={},
                    token_usage={},
                    content_hash=hashlib.sha256(b"").hexdigest(),
                    research_brief_id=task.brief.id,
                    research_brief_version=task.brief.version,
                )
            )
        else:
            if not force and item.status in {
                ContentItemStatus.APPROVED.value,
                ContentItemStatus.REJECTED.value,
            }:
                return GenerationItemResult(
                    topic_id=task.topic.id,
                    topic_title=task.topic.title,
                    channel=task.channel.value,
                    category_slug=category_slug,
                    status="skipped",
                    item_id=item.id,
                    prompt_version=item.prompt_version,
                )
            if not force and item.status in TERMINAL_ITEM_STATUSES:
                return GenerationItemResult(
                    topic_id=task.topic.id,
                    topic_title=task.topic.title,
                    channel=task.channel.value,
                    category_slug=category_slug,
                    status="skipped",
                    item_id=item.id,
                    prompt_version=item.prompt_version,
                )

        item.status = ContentItemStatus.GENERATING.value
        item.research_brief_id = task.brief.id
        item.research_brief_version = task.brief.version
        item.error_message = None
        self.db.commit()

        return ParallelUnit(
            topic_id=task.topic.id,
            topic_title=task.topic.title,
            category_slug=category_slug,
            channel=task.channel.value,
            brief_id=task.brief.id,
            item_id=item.id,
        )

    def generate_task(
        self,
        cycle_id: uuid.UUID,
        task: ContentTask,
        *,
        workflow: WorkflowRun,
        force: bool = False,
    ) -> GenerationItemResult:
        """Sequential single-task path kept for direct callers and tests."""
        category = task.topic.category
        category_slug = category.slug if category else ""
        prepared = self._prepare_task(cycle_id, task, workflow=workflow, force=force)
        if isinstance(prepared, GenerationItemResult):
            return prepared
        item = self.db.get(ContentItem, prepared.item_id)
        if item is None:  # pragma: no cover - prepare just created/loaded it
            raise BusinessRuleError("Content item disappeared right after preparation")
        try:
            return self._run_generation(
                unit=prepared,
                item=item,
                topic=task.topic,
                brief=task.brief,
                workflow=workflow,
            )
        except WorkflowCancelled:
            raise
        except Exception as exc:
            self._persist_failure(self.db.get(ContentItem, prepared.item_id), exc)
            return GenerationItemResult(
                topic_id=task.topic.id,
                topic_title=task.topic.title,
                channel=task.channel.value,
                category_slug=category_slug,
                status="failed",
                item_id=prepared.item_id,
                prompt_version=None,
                error=str(exc),
            )

    def _persist_generated(self, item: ContentItem, generated: WriterResult, workflow: WorkflowRun) -> None:
        item.title = generated.title
        item.body = generated.body
        item.structured_output = generated.structured_output
        item.prompt_name = generated.prompt_name
        item.prompt_version = generated.prompt_version
        item.generation_model = generated.model
        item.generation_provider = generated.provider
        item.token_usage = generated.token_usage
        item.content_hash = hashlib.sha256(f"{generated.title}\n{generated.body}".encode()).hexdigest()
        item.status = ContentItemStatus.GENERATED.value
        item.error_message = None
        self.db.add(
            LLMUsage(
                workflow_run_id=workflow.id,
                content_item_id=item.id,
                research_run_id=None,
                provider=generated.provider,
                model=generated.model,
                prompt_name=generated.prompt_name,
                prompt_version=generated.prompt_version,
                input_tokens=generated.token_usage.get("input_tokens"),
                output_tokens=generated.token_usage.get("output_tokens"),
                request_duration_ms=generated.token_usage.get("request_duration_ms"),
                estimated_cost_usd=generated.token_usage.get("estimated_cost_usd"),
            )
        )
        self.db.commit()

    def _persist_failure(self, item: ContentItem, exc: Exception) -> None:
        item.status = ContentItemStatus.FAILED.value
        item.error_message = str(exc)[:2000]
        self.db.commit()

    # --------------------------------------------------------------- status

    def progress(self, cycle_id: uuid.UUID) -> dict[str, Any]:
        from app.repositories.discovery import DiscoveryCycleRepository

        cycle = DiscoveryCycleRepository(self.db).get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")

        items = self.content.list_cycle_items(cycle_id)
        by_channel: dict[str, dict[str, int]] = {}
        channels = (
            ContentChannel.TELEGRAM,
            ContentChannel.INSTAGRAM_REELS,
            ContentChannel.BLOG,
            ContentChannel.YOUTUBE,
        )
        for item_type in channels:
            by_channel[item_type.value] = {"total": 0, "ready": 0, "by_status": {}}
        for item in items:
            bucket = by_channel.setdefault(item.channel, {"total": 0, "ready": 0, "by_status": {}})
            bucket["total"] += 1
            if item.status in READY_ITEM_STATUSES:
                bucket["ready"] += 1
            bucket["by_status"][item.status] = bucket["by_status"].get(item.status, 0) + 1

        expected = self._expected_counts(cycle_id)
        workflow = self.workflows.latest_for(workflow_type="content_generation", cycle_id=cycle_id)
        totals = {channel: bucket["total"] for channel, bucket in by_channel.items()}
        ready_total = sum(bucket["ready"] for bucket in by_channel.values())
        failed_total = sum(bucket["by_status"].get(ContentItemStatus.FAILED.value, 0) for bucket in by_channel.values())
        expected_total = sum(expected.values())
        return {
            "cycle_id": cycle_id,
            "expected_total": expected_total,
            "generated_total": len(items),
            "ready_total": ready_total,
            "failed_total": failed_total,
            "expected_by_channel": expected,
            "by_channel": by_channel,
            "totals": totals,
            "is_complete": totals == expected and ready_total == expected_total,
            "workflow": workflow,
        }

    def export_items(
        self,
        cycle_id: uuid.UUID,
        *,
        channel: str | None = None,
        statuses: list[str] | None = None,
    ) -> list[ContentItem]:
        items = self.content.list_cycle_items(cycle_id)
        allowed_statuses = set(statuses or [ContentItemStatus.APPROVED.value])
        return [
            item for item in items if (channel is None or item.channel == channel) and item.status in allowed_statuses
        ]

    # -------------------------------------------------------------- helpers

    @staticmethod
    def _prompt_name(
        channel: ContentChannel, category_slug: str, content_profile: str | None = None
    ) -> str:
        if channel == ContentChannel.TELEGRAM:
            profile = content_profile if content_profile in {"ai", "academic"} else category_slug
            return "telegram_ai" if profile == "ai" else "telegram_academic"
        return {
            ContentChannel.INSTAGRAM_REELS: "reels",
            ContentChannel.BLOG: "blog",
            ContentChannel.YOUTUBE: "youtube",
        }[channel]

    @staticmethod
    def _brief_context(topic: Topic, brief: ResearchBrief) -> BriefContext:
        return BriefContext(
            topic_title=topic.title,
            category_slug=topic.category.slug if topic.category else "",
            summary=brief.summary,
            why_matters=brief.why_matters or "",
            key_facts=list(brief.key_facts or []),
            claims=list(brief.claims or []),
            evidence=list(brief.evidence or []),
            examples=list(brief.examples or []),
            statistics=list(brief.statistics or []),
            audience_questions=list(brief.audience_questions or []),
            content_angle=brief.content_angle or "",
            suggested_cta=str((brief.structured_data or {}).get("suggested_cta") or ""),
            sources=list(brief.sources or []),
            course=brief.course_reference,
            version=brief.version,
        )

    def _refresh_package_statuses(self, cycle_id: uuid.UUID) -> None:
        refresh_package_statuses(self.db, cycle_id)


__all__ = ["ContentCycleResult", "ContentGenerationService", "ContentTask", "GenerationItemResult"]
