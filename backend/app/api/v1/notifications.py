"""In-app notification endpoints (per authenticated user)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_principal, get_db
from app.core.errors import NotFoundError
from app.services.auth import Principal
from app.services.notifications import NotificationService

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _service(db: Annotated[Session, Depends(get_db)]) -> NotificationService:
    return NotificationService(db)


ServiceDep = Annotated[NotificationService, Depends(_service)]
PrincipalDep = Annotated[Principal | None, Depends(get_current_principal)]


class NotificationRead(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    body: str | None
    link: str | None
    category_id: uuid.UUID | None
    cycle_id: uuid.UUID | None
    read_at: datetime | None
    created_at: datetime


class NotificationList(BaseModel):
    items: list[NotificationRead]
    total: int
    unread: int


class UnreadCount(BaseModel):
    unread: int


class ReadAllResult(BaseModel):
    marked: int
    unread: int


def _read(row) -> NotificationRead:
    return NotificationRead(
        id=row.id,
        kind=row.kind,
        title=row.title,
        body=row.body,
        link=row.link,
        category_id=row.category_id,
        cycle_id=row.cycle_id,
        read_at=row.read_at,
        created_at=row.created_at,
    )


@router.get("", response_model=NotificationList)
def list_notifications(
    service: ServiceDep,
    principal: PrincipalDep,
    unread_only: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> NotificationList:
    if principal is None:
        return NotificationList(items=[], total=0, unread=0)
    rows, total = service.list(
        principal.user_id,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
    )
    return NotificationList(
        items=[_read(row) for row in rows],
        total=total,
        unread=service.unread_count(principal.user_id),
    )


@router.get("/unread-count", response_model=UnreadCount)
def unread_count(service: ServiceDep, principal: PrincipalDep) -> UnreadCount:
    if principal is None:
        return UnreadCount(unread=0)
    return UnreadCount(unread=service.unread_count(principal.user_id))


@router.post("/{notification_id}/read", response_model=NotificationRead)
def mark_read(
    notification_id: uuid.UUID,
    service: ServiceDep,
    principal: PrincipalDep,
) -> NotificationRead:
    if principal is None:
        raise NotFoundError("Notification not found")
    row = service.mark_read(principal.user_id, notification_id)
    if row is None:
        raise NotFoundError("Notification not found")
    return _read(row)


@router.post("/read-all", response_model=ReadAllResult)
def mark_all_read(service: ServiceDep, principal: PrincipalDep) -> ReadAllResult:
    if principal is None:
        return ReadAllResult(marked=0, unread=0)
    marked = service.mark_all_read(principal.user_id)
    return ReadAllResult(marked=marked, unread=service.unread_count(principal.user_id))


__all__ = ["router"]
