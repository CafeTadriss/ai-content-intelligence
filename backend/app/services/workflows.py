"""Persisted workflow orchestration for discovery (research/content added later)."""

from __future__ import annotations

import functools
import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.models.enums import (
    DiscoveryCycleStatus,
    WorkflowStatus,
    WorkflowType,
)
from app.models.workflow import WorkflowRun
from app.providers.llm import build_llm_provider
from app.providers.search import build_search_provider
from app.repositories.discovery import (
    DiscoveryCycleRepository,
    TopicRepository,
    WorkflowRunRepository,
)
from app.services.cancellation import CANCEL_MESSAGE, WorkflowCancelled
from app.services.discovery import DiscoveryService
from app.services.runtime_settings import RuntimeSettingsService

logger = logging.getLogger(__name__)


def _elapsed_ms(started: float) -> int:
    return max(0, int((time.perf_counter() - started) * 1000))


def _workflow_status(workflow_id: uuid.UUID) -> str:
    """Final persisted status of a workflow run (telemetry read-only)."""

    from app.db.session import SessionLocal

    try:
        with SessionLocal() as db:
            return db.scalar(select(WorkflowRun.status).where(WorkflowRun.id == workflow_id)) or "unknown"
    except Exception:
        logger.debug("workflow_telemetry_status_unreadable", extra={"workflow_id": str(workflow_id)})
        return "unknown"


def _workflow_telemetry(workflow_type: str) -> Callable[[Callable[..., None]], Callable[..., None]]:
    """Phase 7 observability wrapper for background workflow executors.

    Executors swallow internal failures (they persist the FAILED status and
    return), so the span outcome is read from the workflow row after the call;
    exceptions that do escape are recorded directly. The span carries ids and
    the outcome — never payloads or error message bodies.
    """

    def decorator(func: Callable[..., None]) -> Callable[..., None]:
        @functools.wraps(func)
        def wrapper(workflow_id: uuid.UUID, *args: Any, **kwargs: Any) -> None:
            from app.telemetry import (
                get_tracer,
                record_span_error,
                record_span_error_message,
                record_span_ok,
                record_workflow_duration,
            )

            started = time.perf_counter()
            with get_tracer().start_as_current_span(
                f"workflow.{workflow_type}",
                attributes={
                    "cafetadris.workflow_type": workflow_type,
                    "cafetadris.workflow_id": str(workflow_id),
                },
            ) as span:
                try:
                    func(workflow_id, *args, **kwargs)
                except Exception as exc:
                    record_workflow_duration(workflow_type, ok=False, duration_ms=_elapsed_ms(started))
                    record_span_error(span, exc)
                    raise
                outcome = _workflow_status(workflow_id)
                span.set_attribute("cafetadris.workflow_outcome", outcome)
                failed = outcome == WorkflowStatus.FAILED.value
                record_workflow_duration(workflow_type, ok=not failed, duration_ms=_elapsed_ms(started))
                if failed:
                    record_span_error_message(span, f"workflow {workflow_type} outcome: {outcome}")
                else:
                    record_span_ok(span)

        return wrapper

    return decorator


class WorkflowService:
    """Creates workflow runs and guards against concurrent identical runs.

    The HTTP layer schedules ``execute_*`` functions as background tasks. This
    keeps FastAPI concerns out of the service layer and makes execution testable
    by calling the executor directly.
    """

    def __init__(self, db: Session) -> None:
        self.db = db
        self.workflows = WorkflowRunRepository(db)
        self.cycles = DiscoveryCycleRepository(db)
        self.topics = TopicRepository(db)

    def enqueue_discovery(self, cycle_id: uuid.UUID) -> WorkflowRun:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")
        active = self.workflows.active_for(workflow_type=WorkflowType.DISCOVERY.value, cycle_id=cycle_id)
        if active is not None:
            raise ConflictError("A discovery workflow is already running for this cycle")

        # A pending cycle follows the current writer-config targets. This makes
        # the limits apply to cycles that were created before they were edited,
        # without overwriting a cycle that has already produced topics.
        if cycle.status == DiscoveryCycleStatus.PENDING.value and not self.topics.list_for_cycle(cycle_id):
            targets = RuntimeSettingsService(self.db).discovery_targets()
            if cycle.workspace_category_id is not None:
                from app.models.catalog import Category

                owner = self.db.get(Category, cycle.workspace_category_id)
                if owner is not None:
                    # A workspace cycle never fans out into another category.
                    targets = {
                        owner.slug: targets.get(
                            owner.slug,
                            RuntimeSettingsService(self.db).get("discovery_target_default"),
                        )
                    }
            cycle.category_targets = targets
            cycle.target_ai_count = targets.get("ai", cycle.target_ai_count)
            cycle.target_academic_count = targets.get("academic", cycle.target_academic_count)

        workflow = WorkflowRun(
            workflow_type=WorkflowType.DISCOVERY.value,
            discovery_cycle_id=cycle_id,
            status=WorkflowStatus.PENDING.value,
            progress=0,
            extra_metadata={
                "targets": dict(cycle.category_targets or {}),
                "target_ai": cycle.target_ai_count,
                "target_academic": cycle.target_academic_count,
            },
        )
        self.workflows.add(workflow)
        self.db.commit()
        return workflow

    def enqueue_research(self, cycle_id: uuid.UUID, *, force: bool = False) -> WorkflowRun:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")

        approved = self.topics.list_approved(cycle_id)
        if not approved:
            raise BusinessRuleError(
                "No approved topics are available for research. Submit the approvals first."
            )

        active = self.workflows.active_for(workflow_type=WorkflowType.RESEARCH.value, cycle_id=cycle_id)
        if active is not None:
            raise ConflictError("A research workflow is already running for this cycle")

        workflow = WorkflowRun(
            workflow_type=WorkflowType.RESEARCH.value,
            discovery_cycle_id=cycle_id,
            status=WorkflowStatus.PENDING.value,
            progress=0,
            extra_metadata={"force": force, "topics": len(approved)},
        )
        self.workflows.add(workflow)
        self.db.commit()
        return workflow

    def auto_advance_after_approval(self, cycle_id: uuid.UUID) -> WorkflowRun | None:
        """Start research once approvals are complete.

        Existing or finished research is never restarted automatically, so a
        reviewer editing approvals later does not create duplicate briefs.
        """
        latest = self.workflows.latest_for(
            workflow_type=WorkflowType.RESEARCH.value,
            cycle_id=cycle_id,
        )
        if latest is not None and latest.status in (
            WorkflowStatus.PENDING.value,
            WorkflowStatus.RUNNING.value,
            WorkflowStatus.COMPLETED.value,
            WorkflowStatus.PARTIAL.value,
        ):
            return None
        return self.enqueue_research(cycle_id)

    def auto_advance_after_selections(self, cycle_id: uuid.UUID) -> WorkflowRun | None:
        """Start content generation once selections are submitted (Phase 6).

        Only fires when the admin enabled the ``selections_to_generation``
        policy; submitting selections remains a human gate, this merely removes
        the extra manual start click. The transition waits for the editorial
        state to be *complete*: every selection type whose configured target is
        non-zero must have submitted rows, otherwise an early submit would
        start a partial plan whose missing channels can never be added (the
        automation never restarts a finished run). Existing or finished
        generation is never restarted, mirroring
        :meth:`auto_advance_after_approval`.
        """
        from app.models.automation import SELECTIONS_TO_GENERATION
        from app.services.automation import AutomationPolicyService

        policies = AutomationPolicyService(self.db)
        if not policies.is_enabled(SELECTIONS_TO_GENERATION):
            return None
        if not self._selections_ready(cycle_id):
            return None
        latest = self.workflows.latest_for(
            workflow_type=WorkflowType.CONTENT_GENERATION.value,
            cycle_id=cycle_id,
        )
        if latest is not None and latest.status in (
            WorkflowStatus.PENDING.value,
            WorkflowStatus.RUNNING.value,
            WorkflowStatus.COMPLETED.value,
            WorkflowStatus.PARTIAL.value,
        ):
            return None
        try:
            workflow = self.enqueue_content_generation(cycle_id)
        except (BusinessRuleError, ConflictError):
            # The plan drifted between the readiness check and the enqueue, or
            # a concurrent run exists: the auto-transition simply is not ready.
            self.db.rollback()
            return None
        policies.record_transition(
            SELECTIONS_TO_GENERATION,
            cycle_id=cycle_id,
            to_workflow_id=workflow.id,
        )
        self.db.commit()
        return workflow

    def auto_advance_after_research(self, cycle_id: uuid.UUID) -> WorkflowRun | None:
        """Start generation after research when humans chose channels explicitly.

        Quick topic decisions persist ``topics.selected_channels``; once every
        approved topic has a brief, generation can start without another click.
        Legacy cycles (no explicit channel list) keep the existing selection
        gate, so batch-approval behaviour is unchanged.
        """

        approved = self.topics.list_approved(cycle_id)
        if not approved:
            return None
        from app.repositories.research import ResearchRepository

        research = ResearchRepository(self.db)
        if any(research.latest_brief_for_topic(topic.id) is None for topic in approved):
            return None
        if not any(topic.selected_channels for topic in approved):
            return None
        latest = self.workflows.latest_for(
            workflow_type=WorkflowType.CONTENT_GENERATION.value,
            cycle_id=cycle_id,
        )
        if latest is not None and latest.status in (
            WorkflowStatus.PENDING.value,
            WorkflowStatus.RUNNING.value,
            WorkflowStatus.COMPLETED.value,
            WorkflowStatus.PARTIAL.value,
        ):
            return None
        try:
            return self.enqueue_content_generation(cycle_id)
        except (BusinessRuleError, ConflictError):
            self.db.rollback()
            return None

    def _selections_ready(self, cycle_id: uuid.UUID) -> bool:
        """True when no further selection work is pending for this cycle.

        A type with a configured target must have submitted rows; a type with
        rows must have them all submitted. Deliberately empty selections under
        a non-zero target keep the manual start (the automation never guesses
        that an editor is "done" against the configured targets).
        """
        from app.models.enums import SelectionType
        from app.repositories.editorial import ContentSelectionRepository

        selections = ContentSelectionRepository(self.db)
        for selection_type in (SelectionType.REELS.value, SelectionType.LONG_FORM.value):
            try:
                targets = RuntimeSettingsService(self.db).selection_targets(selection_type)
            except Exception:
                targets = {}
            rows = selections.list_for_cycle(cycle_id, selection_type)
            has_target = sum(int(value) for value in targets.values()) > 0
            if (has_target or rows) and not (rows and all(row.is_submitted for row in rows)):
                return False
        return True

    def enqueue_content_generation(self, cycle_id: uuid.UUID, *, force: bool = False) -> WorkflowRun:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")

        from app.providers.llm import build_llm_provider
        from app.services.content import ContentGenerationService

        settings = get_settings()
        planner = ContentGenerationService(
            self.db,
            llm_provider=build_llm_provider(settings),
            settings=settings,
        )
        tasks = planner.build_plan(cycle_id)

        active = self.workflows.active_for(
            workflow_type=WorkflowType.CONTENT_GENERATION.value,
            cycle_id=cycle_id,
        )
        if active is not None:
            raise ConflictError("A content generation workflow is already running for this cycle")

        # Persist the plan snapshot the moment generation is requested so the
        # plan is reviewable (GET /cycles/{id}/plan) before anything is written.
        planner.persist_plan(cycle_id, tasks, created_by="enqueue")

        by_channel: dict[str, int] = {}
        for task in tasks:
            by_channel[task.channel.value] = by_channel.get(task.channel.value, 0) + 1

        workflow = WorkflowRun(
            workflow_type=WorkflowType.CONTENT_GENERATION.value,
            discovery_cycle_id=cycle_id,
            status=WorkflowStatus.PENDING.value,
            progress=0,
            extra_metadata={"force": force, "tasks": len(tasks), "by_channel": by_channel},
        )
        self.workflows.add(workflow)
        self.db.commit()
        return workflow

    def enqueue_quality_check(self, cycle_id: uuid.UUID, *, force: bool = False) -> WorkflowRun:
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")
        active = self.workflows.active_for(
            workflow_type=WorkflowType.QUALITY_CHECK.value,
            cycle_id=cycle_id,
        )
        if active is not None:
            raise ConflictError("A quality check workflow is already running for this cycle")

        workflow = WorkflowRun(
            workflow_type=WorkflowType.QUALITY_CHECK.value,
            discovery_cycle_id=cycle_id,
            status=WorkflowStatus.PENDING.value,
            progress=0,
            extra_metadata={"force": force},
        )
        self.workflows.add(workflow)
        self.db.commit()
        return workflow

    def get(self, workflow_id: uuid.UUID) -> WorkflowRun:
        workflow = self.workflows.get(workflow_id)
        if workflow is None:
            raise NotFoundError("Workflow not found")
        return workflow

    def list(
        self,
        *,
        cycle_id: uuid.UUID | None = None,
        workflow_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[WorkflowRun], int]:
        return self.workflows.list(
            cycle_id=cycle_id,
            workflow_type=workflow_type,
            limit=limit,
            offset=offset,
        )


def _finalize_cancelled(
    db: Session,
    workflows: WorkflowRunRepository,
    workflow_id: uuid.UUID,
) -> None:
    """Keep the user's cancellation from being overwritten by the worker."""

    workflow = workflows.get(workflow_id)
    if workflow is None:
        return
    if workflow.status != WorkflowStatus.CANCELLED.value:
        workflow.status = WorkflowStatus.CANCELLED.value
        workflow.completed_at = datetime.now(UTC)
        workflow.error_message = None
    workflow.extra_metadata = {
        **(workflow.extra_metadata or {}),
        "cancelled": True,
        "cancel_message": CANCEL_MESSAGE,
    }
    db.commit()
    logger.info("workflow_cancelled_worker_stopped", extra={"workflow_id": str(workflow_id)})


@_workflow_telemetry(WorkflowType.DISCOVERY.value)
def execute_discovery_workflow(workflow_id: uuid.UUID) -> None:
    """Background entry point. Safe to call twice: finished runs are skipped."""

    from app.db.session import SessionLocal

    with SessionLocal() as db:
        workflows = WorkflowRunRepository(db)
        workflow = workflows.get(workflow_id)
        if workflow is None:
            logger.error("discovery_workflow_missing", extra={"workflow_id": str(workflow_id)})
            return
        if workflow.status not in (
            WorkflowStatus.PENDING.value,
            WorkflowStatus.RUNNING.value,
        ):
            logger.info(
                "discovery_workflow_already_finished",
                extra={"workflow_id": str(workflow_id)},
            )
            return

        workflow.status = WorkflowStatus.RUNNING.value
        workflow.started_at = datetime.now(UTC)
        cycle = DiscoveryCycleRepository(db).get(workflow.discovery_cycle_id) if workflow.discovery_cycle_id else None
        if cycle is not None:
            if cycle.status == DiscoveryCycleStatus.COMPLETED.value:
                raise BusinessRuleError("Completed discovery cycles cannot be re-run; create a new cycle.")
            cycle.status = DiscoveryCycleStatus.RUNNING.value
            cycle.started_at = cycle.started_at or datetime.now(UTC)
        db.commit()

        settings = get_settings()
        provider = build_search_provider(
            settings, max_credits=RuntimeSettingsService(db).get("search_max_credits_per_run")
        )
        try:
            DiscoveryService(db, provider, settings=settings).execute(workflow)
            refreshed = workflows.get(workflow_id)
            if (
                refreshed is not None
                and refreshed.status
                in (WorkflowStatus.COMPLETED.value, WorkflowStatus.PARTIAL.value)
                and refreshed.discovery_cycle_id is not None
            ):
                from app.services.notifications import NotificationService, emit_safely

                finished_cycle = DiscoveryCycleRepository(db).get(refreshed.discovery_cycle_id)
                emit_safely(
                    lambda: NotificationService(db).notify_roles(
                        ["editor", "reviewer"],
                        kind="discovery.completed",
                        title="کشف موضوعات آماده بازبینی است",
                        body=(
                            f"چرخه «{finished_cycle.name if finished_cycle and finished_cycle.name else 'بدون نام'}» "
                            "موضوعات پیشنهادی را تولید کرد. تأیید یا رد موضوعات را انجام دهید."
                        ),
                        link=f"/cycles/{refreshed.discovery_cycle_id}/topics",
                        category_id=finished_cycle.workspace_category_id if finished_cycle else None,
                        cycle_id=refreshed.discovery_cycle_id,
                        dedupe_key=f"discovery-completed:{refreshed.discovery_cycle_id}",
                    )
                )
        except WorkflowCancelled:
            db.rollback()
            _finalize_cancelled(db, workflows, workflow_id)
        except Exception as exc:
            db.rollback()
            workflow = workflows.get(workflow_id)
            if workflow is None or workflow.status == WorkflowStatus.CANCELLED.value:
                db.commit()
                return
            workflow.status = WorkflowStatus.FAILED.value
            workflow.completed_at = datetime.now(UTC)
            workflow.error_message = str(exc)[:2000]
            cycle = (
                DiscoveryCycleRepository(db).get(workflow.discovery_cycle_id)
                if workflow.discovery_cycle_id
                else None
            )
            if cycle is not None:
                cycle.status = DiscoveryCycleStatus.FAILED.value
                cycle.completed_at = datetime.now(UTC)
                cycle.error_message = str(exc)[:2000]
            db.commit()
            logger.exception("discovery_workflow_failed", extra={"workflow_id": str(workflow_id)})


@_workflow_telemetry(WorkflowType.RESEARCH.value)
def execute_research_workflow(workflow_id: uuid.UUID) -> None:
    """Background entry point for research of all approved topics."""

    from app.db.session import SessionLocal
    from app.providers.extraction.trafilatura import TrafilaturaExtractor
    from app.providers.fetch.safe_http import SafeWebFetcher
    from app.services.research import ResearchService

    with SessionLocal() as db:
        workflows = WorkflowRunRepository(db)
        workflow = workflows.get(workflow_id)
        if workflow is None:
            logger.error("research_workflow_missing", extra={"workflow_id": str(workflow_id)})
            return
        if workflow.status not in (
            WorkflowStatus.PENDING.value,
            WorkflowStatus.RUNNING.value,
        ):
            logger.info(
                "research_workflow_already_finished",
                extra={"workflow_id": str(workflow_id)},
            )
            return

        workflow.status = WorkflowStatus.RUNNING.value
        workflow.started_at = datetime.now(UTC)
        db.commit()

        settings = get_settings()
        force = bool((workflow.extra_metadata or {}).get("force"))
        try:
            provider = build_search_provider(
                settings, max_credits=RuntimeSettingsService(db).get("search_max_credits_per_run")
            )
            llm_provider = build_llm_provider(settings)
            service = ResearchService(
                db,
                search_provider=provider,
                fetcher=SafeWebFetcher(settings=settings),
                extractor=TrafilaturaExtractor(),
                llm_provider=llm_provider,
                settings=settings,
                sleep_between_queries=True,
            )
            service.ensure_cycle_research(
                workflow.discovery_cycle_id,  # type: ignore[arg-type]
                workflow,
                force=force,
            )
            # Quick topic decisions persist explicit channels. When research is
            # the only remaining prerequisite, continue into generation rather
            # than waiting for another manual click.
            refreshed = workflows.get(workflow_id)
            if (
                refreshed is not None
                and refreshed.status in (WorkflowStatus.COMPLETED.value, WorkflowStatus.PARTIAL.value)
                and refreshed.discovery_cycle_id is not None
            ):
                generation = WorkflowService(db).auto_advance_after_research(
                    refreshed.discovery_cycle_id
                )
                if generation is not None and settings.workflow_execution_mode != "worker":
                    execute_content_generation_workflow(generation.id)
            if (
                refreshed is not None
                and refreshed.status
                in (WorkflowStatus.COMPLETED.value, WorkflowStatus.PARTIAL.value)
                and refreshed.discovery_cycle_id is not None
            ):
                from app.services.notifications import NotificationService, emit_safely

                cycle_row = DiscoveryCycleRepository(db).get(refreshed.discovery_cycle_id)
                emit_safely(
                    lambda: NotificationService(db).notify_roles(
                        ["editor", "reviewer"],
                        kind="research.completed",
                        title="پژوهش تکمیل شد",
                        body="خلاصه‌های تحقیق آماده‌اند و مرحله تولید محتوا می‌تواند آغاز شود.",
                        link=f"/cycles/{refreshed.discovery_cycle_id}/research",
                        category_id=cycle_row.workspace_category_id if cycle_row else None,
                        cycle_id=refreshed.discovery_cycle_id,
                        dedupe_key=f"research-completed:{refreshed.id}",
                    )
                )
        except WorkflowCancelled:
            db.rollback()
            _finalize_cancelled(db, workflows, workflow_id)
        except Exception as exc:
            db.rollback()
            workflow = workflows.get(workflow_id)
            if workflow is not None and workflow.status not in (
                WorkflowStatus.COMPLETED.value,
                WorkflowStatus.PARTIAL.value,
                WorkflowStatus.CANCELLED.value,
            ):
                workflow.status = WorkflowStatus.FAILED.value
                workflow.completed_at = datetime.now(UTC)
                workflow.error_message = str(exc)[:2000]
            db.commit()
            logger.exception("research_workflow_failed", extra={"workflow_id": str(workflow_id)})


def _auto_quality_after_generation(db: Session, workflow: WorkflowRun, result: Any) -> None:
    """Phase 6: enqueue (and run) the quality check after generation finishes.

    Only fires when the admin enabled the ``generation_to_quality`` policy and
    the generation actually produced something (completed or partial). A
    failed or cancelled generation never auto-advances. Auditing and the
    transition itself are best-effort: an automation failure must never turn a
    finished generation into a failed workflow.
    """
    from app.models.automation import GENERATION_TO_QUALITY
    from app.services.automation import AutomationPolicyService

    if result.status not in (WorkflowStatus.COMPLETED.value, WorkflowStatus.PARTIAL.value):
        return
    if workflow.discovery_cycle_id is None:
        return
    try:
        policies = AutomationPolicyService(db)
        if not policies.is_enabled(GENERATION_TO_QUALITY):
            return
        service = WorkflowService(db)
        quality = service.enqueue_quality_check(workflow.discovery_cycle_id)
        policies.record_transition(
            GENERATION_TO_QUALITY,
            cycle_id=workflow.discovery_cycle_id,
            from_workflow_id=workflow.id,
            to_workflow_id=quality.id,
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "automation_generation_to_quality_failed",
            extra={"workflow_id": str(workflow.id)},
        )
        return

    if get_settings().workflow_execution_mode == "worker":
        # The pending quality row is the durable queue entry; the worker
        # claims it independently of this executor.
        return
    # Background mode has no request-scoped BackgroundTasks here, so the
    # quality executor is chained inline: it opens its own session and
    # persists its own status as it runs.
    execute_quality_check_workflow(quality.id)


@_workflow_telemetry(WorkflowType.CONTENT_GENERATION.value)
def execute_content_generation_workflow(workflow_id: uuid.UUID) -> None:
    """Background entry point for the four channel writers."""

    from app.db.session import SessionLocal
    from app.providers.llm import build_llm_provider
    from app.services.content import ContentGenerationService

    with SessionLocal() as db:
        workflows = WorkflowRunRepository(db)
        workflow = workflows.get(workflow_id)
        if workflow is None:
            logger.error("content_workflow_missing", extra={"workflow_id": str(workflow_id)})
            return
        if workflow.status not in (
            WorkflowStatus.PENDING.value,
            WorkflowStatus.RUNNING.value,
        ):
            logger.info(
                "content_workflow_already_finished",
                extra={"workflow_id": str(workflow_id)},
            )
            return

        workflow.status = WorkflowStatus.RUNNING.value
        workflow.started_at = datetime.now(UTC)
        db.commit()

        settings = get_settings()
        force = bool((workflow.extra_metadata or {}).get("force"))
        try:
            service = ContentGenerationService(
                db,
                llm_provider=build_llm_provider(settings),
                settings=settings,
            )
            result = service.ensure_cycle_content(
                workflow.discovery_cycle_id,  # type: ignore[arg-type]
                workflow,
                force=force,
            )
        except WorkflowCancelled:
            db.rollback()
            _finalize_cancelled(db, workflows, workflow_id)
            return
        except Exception as exc:
            db.rollback()
            workflow = workflows.get(workflow_id)
            if workflow is not None and workflow.status not in (
                WorkflowStatus.COMPLETED.value,
                WorkflowStatus.PARTIAL.value,
                WorkflowStatus.CANCELLED.value,
            ):
                workflow.status = WorkflowStatus.FAILED.value
                workflow.completed_at = datetime.now(UTC)
                workflow.error_message = str(exc)[:2000]
            db.commit()
            logger.exception("content_workflow_failed", extra={"workflow_id": str(workflow_id)})
            return

        from app.services.notifications import NotificationService, emit_safely

        cycle_row = DiscoveryCycleRepository(db).get(workflow.discovery_cycle_id)
        needs_review = result.status == WorkflowStatus.PARTIAL.value or result.counts.get("failed", 0) > 0
        emit_safely(
            lambda: NotificationService(db).notify_roles(
                ["editor", "reviewer"],
                kind="content.generation_completed" if not needs_review else "content.review_needed",
                title="تولید محتوا تکمیل شد" if not needs_review else "محتوا نیازمند بازبینی است",
                body=(
                    f"{result.counts.get('generated', 0)} مورد تولید شد و "
                    f"{result.counts.get('failed', 0)} مورد ناموفق بود."
                ),
                link=f"/cycles/{workflow.discovery_cycle_id}/content",
                category_id=cycle_row.workspace_category_id if cycle_row else None,
                cycle_id=workflow.discovery_cycle_id,
                dedupe_key=f"content-generated:{workflow.id}",
            )
        )
        _auto_quality_after_generation(db, workflow, result)


@_workflow_telemetry(WorkflowType.QUALITY_CHECK.value)
def execute_quality_check_workflow(workflow_id: uuid.UUID) -> None:
    """Background entry point for deterministic quality control."""

    from app.db.session import SessionLocal
    from app.services.quality import QualityControlService

    with SessionLocal() as db:
        workflows = WorkflowRunRepository(db)
        workflow = workflows.get(workflow_id)
        if workflow is None:
            logger.error("quality_workflow_missing", extra={"workflow_id": str(workflow_id)})
            return
        if workflow.status not in (
            WorkflowStatus.PENDING.value,
            WorkflowStatus.RUNNING.value,
        ):
            logger.info(
                "quality_workflow_already_finished",
                extra={"workflow_id": str(workflow_id)},
            )
            return

        workflow.status = WorkflowStatus.RUNNING.value
        workflow.started_at = datetime.now(UTC)
        db.commit()

        force = bool((workflow.extra_metadata or {}).get("force"))
        try:
            service = QualityControlService(db, settings=get_settings())
            qc_result = service.run_cycle(
                workflow.discovery_cycle_id,  # type: ignore[arg-type]
                workflow,
                force=force,
            )
            from app.services.notifications import NotificationService, emit_safely

            qc_cycle = DiscoveryCycleRepository(db).get(workflow.discovery_cycle_id)
            emit_safely(
                lambda: NotificationService(db).notify_roles(
                    ["editor", "reviewer"],
                    kind="quality.completed",
                    title="کنترل کیفیت انجام شد",
                    body=(
                        f"{qc_result.passed} مورد بدون ایراد و {qc_result.failed} مورد نیازمند اصلاح است."
                    ),
                    link=f"/cycles/{workflow.discovery_cycle_id}/quality",
                    category_id=qc_cycle.workspace_category_id if qc_cycle else None,
                    cycle_id=workflow.discovery_cycle_id,
                    dedupe_key=f"quality-completed:{workflow.id}",
                )
            )
        except WorkflowCancelled:
            db.rollback()
            _finalize_cancelled(db, workflows, workflow_id)
        except Exception as exc:
            db.rollback()
            workflow = workflows.get(workflow_id)
            if workflow is not None and workflow.status not in (
                WorkflowStatus.COMPLETED.value,
                WorkflowStatus.PARTIAL.value,
                WorkflowStatus.CANCELLED.value,
            ):
                workflow.status = WorkflowStatus.FAILED.value
                workflow.completed_at = datetime.now(UTC)
                workflow.error_message = str(exc)[:2000]
            db.commit()
            logger.exception("quality_workflow_failed", extra={"workflow_id": str(workflow_id)})
