"""Cycle monitoring endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.services.monitoring import CycleMonitoringService
from app.services.pipeline_trace import PipelineTraceService

router = APIRouter(tags=["monitoring"])


def _service(db: Annotated[Session, Depends(get_db)]) -> CycleMonitoringService:
    return CycleMonitoringService(db)


ServiceDep = Annotated[CycleMonitoringService, Depends(_service)]


@router.get("/cycles/{cycle_id}/monitoring")
def get_cycle_monitoring(cycle_id: uuid.UUID, service: ServiceDep) -> dict[str, Any]:
    return service.build(cycle_id)


@router.get("/cycles/{cycle_id}/trace")
def get_cycle_trace(
    cycle_id: uuid.UUID,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    return PipelineTraceService(db).build(cycle_id)


__all__ = ["router"]
