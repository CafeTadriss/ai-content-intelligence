"""Durable workflow worker.

Why a worker process exists
---------------------------
FastAPI ``BackgroundTasks`` run inside the API process. If the container is
restarted, every accepted-but-unfinished job disappears and the workflow row
stays ``pending``/``running`` forever. That is unacceptable for a pipeline a
human approved.

The worker turns ``workflow_runs`` into a durable queue:

* **start** — ``python -m app.worker`` (recommended) or set
  ``WORKFLOW_WORKER_EMBEDDED=true`` for a single-container deployment.
* **claim** — ``SELECT ... FOR UPDATE SKIP LOCKED`` so N workers never run the
  same row. Claiming increments ``attempts`` and sets ``claimed_by``.
* **heartbeat** — while a job runs, a heartbeat thread refreshes
  ``heartbeat_at`` so other workers can tell a live job from an abandoned one.
* **recover** — every poll, runs whose heartbeat is older than
  ``WORKFLOW_WORKER_LEASE_SECONDS`` are requeued, up to
  ``WORKFLOW_WORKER_MAX_ATTEMPTS``; after that they are failed with a clear
  message instead of looping.
* **stop** — ``SIGINT``/``SIGTERM`` stop the poll loop. A job in flight is
  allowed to finish; if the process must exit, its lease expires and another
  worker recovers it.
* **monitor** — ``GET /api/v1/workflows/queue`` returns per-status counts and
  the configured execution mode.

Run exactly as many workers as you need; the claim is concurrency-safe.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import threading
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.models.enums import WorkflowStatus
from app.models.publishing import PublishingJob
from app.models.workflow import WorkflowRun
from app.repositories.discovery import WorkflowRunRepository
from app.services.dispatch import EXECUTORS

logger = logging.getLogger(__name__)


def _default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


class WorkflowWorker:
    """Claims and executes pending workflow runs."""

    def __init__(self, settings: Settings | None = None, *, worker_id: str | None = None) -> None:
        self.settings = settings or get_settings()
        self.worker_id = worker_id or _default_worker_id()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.current_workflow_id: uuid.UUID | None = None
        self.last_poll_at: datetime | None = None
        self.processed = 0
        self.requeued = 0
        self.failed_leases = 0

    # --------------------------------------------------------------- lifecycle

    def start(self) -> None:
        """Start the worker on a daemon thread (embedded mode)."""

        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self.run_forever, name="workflow-worker", daemon=True)
        self._thread.start()
        logger.info("workflow_worker_started", extra={"extra_fields": {"worker_id": self.worker_id}})

    def stop(self, *, timeout: float = 30.0) -> None:
        """Signal the loop to stop and wait briefly for the in-flight job."""

        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        logger.info("workflow_worker_stopped", extra={"extra_fields": {"worker_id": self.worker_id}})

    # --------------------------------------------------------------- main loop

    def run_forever(self) -> None:
        while not self._stop.is_set():
            try:
                processed = self.run_once()
            except Exception:
                logger.exception("workflow_worker_poll_failed")
                processed = False
            if not processed:
                # ``wait`` returns immediately when stopped, so shutdown is fast.
                self._stop.wait(self.settings.workflow_worker_poll_seconds)

    def run_once(self) -> bool:
        """Recover stale leases, then claim and execute at most one run."""

        from app.telemetry import get_tracer, set_queue_depth

        with get_tracer().start_as_current_span(
            "worker.poll",
            attributes={"worker.id": self.worker_id},
        ) as span:
            published = self._process_publishing()

            with SessionLocal() as db:
                recovered = WorkflowRunRepository(db).recover_stale(
                    lease_seconds=self.settings.workflow_worker_lease_seconds,
                    max_attempts=self.settings.workflow_worker_max_attempts,
                )
                if recovered["requeued"] or recovered["failed"]:
                    self.requeued += recovered["requeued"]
                    self.failed_leases += recovered["failed"]
                    logger.warning(
                        "workflow_leases_recovered",
                        extra={"extra_fields": {"worker_id": self.worker_id, **recovered}},
                    )

                workflow = WorkflowRunRepository(db).claim_next(worker_id=self.worker_id)
                self.last_poll_at = datetime.now(UTC)
                # Phase 7: durable queue depth gauge (workflows + publishing).
                workflows_pending = (
                    db.scalar(
                        select(func.count())
                        .select_from(WorkflowRun)
                        .where(WorkflowRun.status.in_([WorkflowStatus.PENDING.value, WorkflowStatus.RUNNING.value]))
                    )
                    or 0
                )
                publishing_pending = (
                    db.scalar(
                        select(func.count())
                        .select_from(PublishingJob)
                        .where(PublishingJob.status.in_(["pending", "scheduled"]))
                    )
                    or 0
                )
                set_queue_depth(int(workflows_pending), int(publishing_pending))
                if workflow is None:
                    span.set_attribute("worker.claimed", False)
                    return published
                workflow_id = workflow.id
                workflow_type = workflow.workflow_type
                span.set_attribute("worker.claimed", True)
                span.set_attribute("worker.claimed_workflow_type", workflow_type)

            executor = EXECUTORS.get(workflow_type)
            if executor is None:
                self._fail_unknown_type(workflow_id, workflow_type)
                return True

            logger.info(
                "workflow_claimed",
                extra={
                    "extra_fields": {
                        "worker_id": self.worker_id,
                        "workflow_id": str(workflow_id),
                        "workflow_type": workflow_type,
                    }
                },
            )
            self.current_workflow_id = workflow_id
            heartbeat_stop, heartbeat_thread = self._start_heartbeat(workflow_id)
            try:
                executor(workflow_id)
            except Exception:
                logger.exception(
                    "workflow_executor_crashed",
                    extra={"extra_fields": {"worker_id": self.worker_id, "workflow_id": str(workflow_id)}},
                )
            finally:
                heartbeat_stop.set()
                heartbeat_thread.join(timeout=5)
                self.current_workflow_id = None
                self.processed += 1
            return True

    # ---------------------------------------------------------------- helpers

    def _process_publishing(self) -> bool:
        """Publish due Telegram jobs (Phase 6 outbox tick).

        Runs on every poll, before workflow claiming, in its own session so a
        publishing failure can never block or roll back a workflow. Returns
        ``True`` when at least one job was processed (the loop then skips the
        sleep and keeps draining).
        """

        try:
            from app.services.telegram_publishing import TelegramPublishingService

            with SessionLocal() as db:
                processed = TelegramPublishingService(db).process_due(limit=5)
        except Exception:
            logger.exception(
                "publishing_tick_failed",
                extra={"extra_fields": {"worker_id": self.worker_id}},
            )
            return False
        if processed:
            logger.info(
                "publishing_jobs_processed",
                extra={"extra_fields": {"worker_id": self.worker_id, "count": len(processed)}},
            )
        return bool(processed)

    def _start_heartbeat(self, workflow_id: uuid.UUID) -> tuple[threading.Event, threading.Thread]:
        stop_event = threading.Event()
        interval = max(1, self.settings.workflow_worker_heartbeat_seconds)

        def beat() -> None:
            while not stop_event.wait(interval):
                try:
                    with SessionLocal() as db:
                        owned = WorkflowRunRepository(db).heartbeat(workflow_id, worker_id=self.worker_id)
                    if not owned:
                        logger.warning(
                            "workflow_heartbeat_lost",
                            extra={"extra_fields": {"workflow_id": str(workflow_id), "worker_id": self.worker_id}},
                        )
                        return
                except Exception:
                    logger.exception("workflow_heartbeat_failed")

        thread = threading.Thread(target=beat, name=f"heartbeat-{workflow_id}", daemon=True)
        thread.start()
        return stop_event, thread

    def _fail_unknown_type(self, workflow_id: uuid.UUID, workflow_type: str) -> None:
        with SessionLocal() as db:
            workflow = db.get(WorkflowRun, workflow_id)
            if workflow is not None:
                workflow.status = WorkflowStatus.FAILED.value
                workflow.completed_at = datetime.now(UTC)
                workflow.error_message = f"No executor registered for workflow type '{workflow_type}'."
                db.commit()

    def status(self) -> dict[str, object]:
        with SessionLocal() as db:
            stats = WorkflowRunRepository(db).queue_stats()
        return {
            "worker_id": self.worker_id,
            "execution_mode": self.settings.workflow_execution_mode,
            "running": self._thread.is_alive() if self._thread else False,
            "current_workflow_id": str(self.current_workflow_id) if self.current_workflow_id else None,
            "last_poll_at": self.last_poll_at.isoformat() if self.last_poll_at else None,
            "processed": self.processed,
            "requeued": self.requeued,
            "failed_leases": self.failed_leases,
            "queue": stats,
        }


def _install_signal_handlers(worker: WorkflowWorker) -> None:
    def _handle(signum: int, _frame: object) -> None:
        logger.info("workflow_worker_signal", extra={"extra_fields": {"signal": signum}})
        worker.stop()

    signal.signal(signal.SIGINT, _handle)
    signal.signal(signal.SIGTERM, _handle)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CafeTadris durable workflow worker")
    parser.add_argument("--once", action="store_true", help="Process at most one workflow and exit.")
    parser.add_argument("--worker-id", default=None, help="Stable identifier for this worker.")
    parser.add_argument("--poll-seconds", type=float, default=None, help="Override the poll interval.")
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings)
    worker = WorkflowWorker(settings, worker_id=args.worker_id)

    if args.once:
        processed = worker.run_once()
        logger.info("workflow_worker_once", extra={"extra_fields": {"processed": processed}})
        return 0 if processed else 1

    if args.poll_seconds is not None:
        settings.workflow_worker_poll_seconds = args.poll_seconds
    _install_signal_handlers(worker)
    logger.info("workflow_worker_starting", extra={"extra_fields": {"worker_id": worker.worker_id}})
    worker.run_forever()
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised via CLI
    raise SystemExit(main())
