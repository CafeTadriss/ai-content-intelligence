"""Dispatch a persisted workflow run to an executor.

Two execution modes exist:

``background``
    The HTTP request schedules the run on FastAPI's ``BackgroundTasks``. This
    keeps the zero-infrastructure developer experience and is the default.

``worker``
    The request only persists the run as ``pending``; a separate
    ``app.worker.WorkflowWorker`` process claims it. Production must use this
    mode: a background task dies with the API process and cannot be retried.

The choice is configuration, never per-request, so deploys are predictable.
"""

from __future__ import annotations

import logging
import uuid

from fastapi import BackgroundTasks

from app.core.config import get_settings
from app.models.enums import WorkflowType
from app.services.workflows import (
    execute_content_generation_workflow,
    execute_discovery_workflow,
    execute_quality_check_workflow,
    execute_research_workflow,
)

logger = logging.getLogger(__name__)

EXECUTORS = {
    WorkflowType.DISCOVERY.value: execute_discovery_workflow,
    WorkflowType.RESEARCH.value: execute_research_workflow,
    WorkflowType.CONTENT_GENERATION.value: execute_content_generation_workflow,
    WorkflowType.QUALITY_CHECK.value: execute_quality_check_workflow,
}


class UnknownWorkflowTypeError(ValueError):
    pass


def dispatch_workflow(
    background_tasks: BackgroundTasks,
    workflow_id: uuid.UUID,
    workflow_type: str,
) -> str:
    """Schedule ``workflow_id`` and return the mode used (``background``/``worker``)."""

    executor = EXECUTORS.get(workflow_type)
    if executor is None:
        raise UnknownWorkflowTypeError(f"No executor registered for workflow type '{workflow_type}'")

    settings = get_settings()
    if settings.workflow_execution_mode == "worker":
        # The pending row is the durable queue entry; the worker will pick it up.
        logger.info(
            "workflow_dispatched_to_worker",
            extra={"extra_fields": {"workflow_id": str(workflow_id), "workflow_type": workflow_type}},
        )
        return "worker"

    background_tasks.add_task(executor, workflow_id)
    return "background"


__all__ = ["EXECUTORS", "UnknownWorkflowTypeError", "dispatch_workflow"]
