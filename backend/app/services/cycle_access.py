"""Workspace separation rules for discovery cycles.

A cycle either belongs explicitly to one category workspace
(``workspace_category_id``) or is a legacy shared cycle (NULL). Scoped
managers may only reach cycles inside their own category:

* owned cycles: the owner must be in the caller's scope;
* legacy cycles: visible when they have no topics yet, or when at least one
  topic belongs to the caller's scope. This keeps historical data reachable
  without exposing a cycle that belongs exclusively to another workspace.
"""

from __future__ import annotations

import uuid

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.api.deps import CategoryScope
from app.core.errors import PermissionDeniedError
from app.models.discovery import DiscoveryCycle, Topic


def cycle_visibility_filter(scope: CategoryScope) -> ColumnElement[bool] | None:
    """A SQL predicate restricting cycles to the caller's workspace."""

    if not scope.is_scoped:
        return None
    allowed = list(scope.allowed_ids or [])
    if not allowed:
        return DiscoveryCycle.id.is_(None)  # never matches

    has_allowed_topic = exists().where(
        Topic.discovery_cycle_id == DiscoveryCycle.id,
        Topic.category_id.in_(allowed),
    )
    has_any_topic = exists().where(Topic.discovery_cycle_id == DiscoveryCycle.id)
    return or_(
        DiscoveryCycle.workspace_category_id.in_(allowed),
        and_(
            DiscoveryCycle.workspace_category_id.is_(None),
            or_(~has_any_topic, has_allowed_topic),
        ),
    )


def assert_cycle_allowed(scope: CategoryScope, db: Session, cycle: DiscoveryCycle) -> None:
    """Raise ``PermissionDeniedError`` unless ``cycle`` is in the caller's scope."""

    if not scope.is_scoped:
        return
    allowed = list(scope.allowed_ids or [])
    if cycle.workspace_category_id is not None:
        scope.assert_allowed(cycle.workspace_category_id)
        return
    if not allowed:
        raise PermissionDeniedError("This cycle is not in a workspace you manage.")
    topic_categories = set(
        db.scalars(select(Topic.category_id).where(Topic.discovery_cycle_id == cycle.id)).all()
    )
    if topic_categories and topic_categories.isdisjoint(allowed):
        raise PermissionDeniedError(
            "This cycle belongs to a workspace you do not manage.",
            details={"cycle_id": str(cycle.id)},
        )


def scoped_category_ids(scope: CategoryScope) -> list[uuid.UUID] | None:
    return list(scope.allowed_ids or []) if scope.is_scoped else None


__all__ = [
    "assert_cycle_allowed",
    "cycle_visibility_filter",
    "scoped_category_ids",
]
