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
        provider = build_search_provider(settings)
        try:
            DiscoveryService(db, provider, settings=settings).execute(workflow)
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
            provider = build_search_provider(settings)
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
            service.ensure_cycle_content(
                workflow.discovery_cycle_id,  # type: ignore[arg-type]
                workflow,
                force=force,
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
            logger.exception("content_workflow_failed", extra={"workflow_id": str(workflow_id)})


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
            service.run_cycle(
                workflow.discovery_cycle_id,  # type: ignore[arg-type]
                workflow,
                force=force,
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
