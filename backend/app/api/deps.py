"""API dependencies: DB session, auth principals, RBAC and category scoping."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AuthenticationError, NotFoundError, PermissionDeniedError
from app.db.session import get_db
from app.domain.permissions import Permission
from app.models.enums import UserRole
from app.services.auth import Principal

DbSession = Annotated[Session, Depends(get_db)]


def get_current_principal(request: Request) -> Principal | None:
    """Resolve the caller's principal when auth is enabled.

    With ``AUTH_ENABLED=false`` (development and the test suite) every request
    is treated as an anonymous administrator and ``None`` is returned. With
    ``AUTH_ENABLED=true`` a valid bearer token is mandatory. The category
    scope is loaded fresh from the database on every request, so role/scope
    changes take effect immediately without waiting for token expiry.
    """

    settings = get_settings()
    if not settings.auth_enabled:
        return None

    cached = getattr(request.state, "principal", None)
    if isinstance(cached, Principal):
        return cached

    authorization = request.headers.get("Authorization") or ""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthenticationError("Authentication is required.")
    principal = _verify(token.strip(), settings)
    request.state.principal = principal
    return principal


# The login endpoint is the only public API when auth is enabled. Everything
# else (including asset downloads) demands a valid bearer token, so a route
# that forgets an explicit role guard still cannot be reached anonymously.
_PUBLIC_PATHS = {"/api/v1/auth/login"}

# Public blog reads stay anonymous: they only ever serve PUBLISHED articles.
_PUBLIC_PREFIXES = ("/api/v1/public/",)


def require_authentication(request: Request) -> None:
    """Router-level gate: authenticate every v1 request when auth is enabled."""

    settings = get_settings()
    if not settings.auth_enabled:
        return
    if request.url.path in _PUBLIC_PATHS:
        return
    if request.url.path.startswith(_PUBLIC_PREFIXES):
        return
    # Reuses the per-request principal cache, so handlers that also depend on
    # ``get_current_principal`` do not verify the token twice.
    get_current_principal(request)


def _verify(token: str, settings) -> Principal:
    from app.db.session import SessionLocal
    from app.services.auth import AuthService

    with SessionLocal() as db:
        service = AuthService(db, settings)
        principal = service.verify_token(token)
        user = service.get(principal.user_id)
        if user is None:
            raise AuthenticationError("Invalid authentication token.")
        if not user.is_active:
            raise AuthenticationError("This account is deactivated.")
        return service.principal_for(user)


def client_ip(request: Request) -> str:
    """Best-effort client IP for rate limiting (proxy-aware, first hop wins)."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else ""


@dataclass(frozen=True)
class CategoryScope:
    """Resolved category scope for the current request.

    ``allowed_ids is None`` means unrestricted (auth disabled or admin).
    """

    principal: Principal | None
    allowed_ids: list[UUID] | None

    @property
    def is_admin(self) -> bool:
        return self.principal is None or self.principal.is_admin()

    @property
    def is_scoped(self) -> bool:
        return self.allowed_ids is not None

    def assert_allowed(self, category_id: UUID | None) -> None:
        """Raise unless the category is inside the caller's scope."""
        if self.allowed_ids is None:
            return
        if category_id is None:
            raise PermissionDeniedError("This resource is not associated with a category you manage.")
        if category_id not in self.allowed_ids:
            raise PermissionDeniedError(
                "You do not have permission to manage this category.",
                details={"required_category": str(category_id)},
            )


def get_category_scope(
    principal: Annotated[Principal | None, Depends(get_current_principal)],
) -> CategoryScope:
    return CategoryScope(principal=principal, allowed_ids=principal.allowed_category_ids() if principal else None)


def assert_topic_ids_allowed(scope: CategoryScope, db: Session, topic_ids: Iterable[UUID]) -> None:
    """Raise unless every topic's category lies inside the caller's scope.

    Unknown topic ids raise ``NotFoundError``; topics belonging to categories
    outside the scope raise ``PermissionDeniedError``. No-op for unscoped
    callers (auth disabled or admins).
    """

    if not scope.is_scoped:
        return
    from app.models.discovery import Topic

    unique_ids = list(dict.fromkeys(topic_ids))
    if not unique_ids:
        return
    rows = db.execute(select(Topic.id, Topic.category_id).where(Topic.id.in_(unique_ids))).all()
    found_ids = {row[0] for row in rows}
    found_categories = {row[1] for row in rows}
    missing = [topic_id for topic_id in unique_ids if topic_id not in found_ids]
    if missing:
        raise NotFoundError(
            "One or more topics were not found",
            details={"topic_ids": [str(topic_id) for topic_id in missing]},
        )
    allowed = set(scope.allowed_ids or [])
    outside = sorted({str(category_id) for category_id in found_categories if category_id not in allowed})
    if outside:
        raise PermissionDeniedError(
            "You do not have permission to manage these categories.",
            details={"required_categories": outside},
        )


def assert_topic_allowed(scope: CategoryScope, db: Session, topic_id: UUID | None) -> None:
    """Single-topic variant of :func:`assert_topic_ids_allowed`."""

    if topic_id is None:
        if scope.is_scoped:
            raise PermissionDeniedError("This resource is not associated with a category you manage.")
        return
    assert_topic_ids_allowed(scope, db, [topic_id])


def require_roles(*roles: str) -> Callable[[Principal | None], Principal | None]:
    """Build a dependency that additionally demands one of ``roles``.

    ``admin`` always passes. The dependency is a no-op gate while auth is
    disabled, so existing tests keep their behavior.
    """

    def _dependency(principal: Annotated[Principal | None, Depends(get_current_principal)]) -> Principal | None:
        if principal is None:
            # Auth disabled: anonymous access retains full permissions.
            return None
        if principal.is_admin() or principal.role in roles:
            return principal
        raise PermissionDeniedError(
            "You do not have permission to perform this action.",
            details={"required_roles": list(roles), "your_role": principal.role},
        )

    return _dependency


def require_permission(permission: Permission | str) -> Callable[[Principal | None], Principal | None]:
    """Build a dependency that demands a named permission (see domain/permissions).

    This is the preferred guard for new endpoints: it keeps the role matrix in
    one place instead of repeating role literals at every route.
    """
    value = permission.value if isinstance(permission, Permission) else permission

    def _dependency(principal: Annotated[Principal | None, Depends(get_current_principal)]) -> Principal | None:
        if principal is None:
            return None
        if principal.is_admin() or principal.has(value):
            return principal
        raise PermissionDeniedError(
            "You do not have permission to perform this action.",
            details={"required_permission": value, "your_role": principal.role},
        )

    return _dependency


# Ready-made guards for common permission levels.
require_admin = require_roles(UserRole.ADMIN.value)
require_editor = require_roles(UserRole.ADMIN.value, UserRole.EDITOR.value)
require_reviewer = require_roles(
    UserRole.ADMIN.value,
    UserRole.EDITOR.value,
    UserRole.REVIEWER.value,
)


__all__ = [
    "CategoryScope",
    "DbSession",
    "assert_topic_allowed",
    "assert_topic_ids_allowed",
    "client_ip",
    "get_category_scope",
    "get_current_principal",
    "require_admin",
    "require_authentication",
    "require_editor",
    "require_permission",
    "require_reviewer",
    "require_roles",
]
