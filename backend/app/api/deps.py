"""Shared API dependencies."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.db.session import get_db
from app.models.enums import UserRole
from app.services.auth import Principal

DbSession = Annotated[Session, Depends(get_db)]


def get_current_principal(request: Request) -> Principal | None:
    """Resolve the caller's principal when auth is enabled.

    With ``AUTH_ENABLED=false`` (development and the test suite) every request
    is treated as an anonymous administrator and ``None`` is returned. With
    ``AUTH_ENABLED=true`` a valid bearer token is mandatory.
    """

    settings = get_settings()
    if not settings.auth_enabled:
        return None

    authorization = request.headers.get("Authorization") or ""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthenticationError("Authentication is required.")
    return _verify(token.strip(), settings)


def _verify(token: str, settings) -> Principal:
    from app.db.session import SessionLocal
    from app.services.auth import AuthService

    with SessionLocal() as db:
        return AuthService(db, settings).verify_token(token)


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


# Ready-made guards for common permission levels.
require_admin = require_roles(UserRole.ADMIN.value)
require_editor = require_roles(UserRole.ADMIN.value, UserRole.EDITOR.value)
require_reviewer = require_roles(
    UserRole.ADMIN.value,
    UserRole.EDITOR.value,
    UserRole.REVIEWER.value,
)


__all__ = [
    "DbSession",
    "get_current_principal",
    "require_admin",
    "require_editor",
    "require_reviewer",
    "require_roles",
]
