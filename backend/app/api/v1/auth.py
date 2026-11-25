"""Authentication endpoints: username login, current principal, user administration.

Credentials are administered centrally by the super admin; there is deliberately
no self-service password change endpoint.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import DbSession, client_ip, get_current_principal, require_admin
from app.domain.permissions import permissions_for
from app.services.auth import AuthService

router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    # Username is the login identity. Email is accepted only for backwards
    # compatibility with older clients; it resolves to the same account.
    username: str | None = Field(default=None, min_length=1, max_length=150)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=1024)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: uuid.UUID
    username: str
    email: str | None
    role: str
    full_name: str | None
    must_change_password: bool
    category_ids: list[uuid.UUID]
    is_admin: bool
    permissions: list[str]


class UserRead(BaseModel):
    id: uuid.UUID
    username: str
    email: str | None
    full_name: str | None
    role: str
    is_active: bool
    must_change_password: bool
    category_ids: list[uuid.UUID]
    last_login_at: datetime | None
    created_at: datetime


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=150)
    password: str = Field(min_length=1, max_length=1024)
    role: str
    email: str | None = Field(default=None, max_length=255)
    full_name: str | None = Field(default=None, max_length=255)
    category_ids: list[uuid.UUID] = Field(default_factory=list)


class UserUpdateRequest(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=150)
    role: str | None = None
    is_active: bool | None = None
    full_name: str | None = Field(default=None, max_length=255)
    category_ids: list[uuid.UUID] | None = None
    new_password: str | None = Field(default=None, min_length=1, max_length=1024)


def _read_user(user) -> UserRead:
    return UserRead(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        category_ids=user.category_ids,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


@router.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: DbSession, request: Request) -> LoginResponse:
    if not payload.username and not payload.email:
        from app.core.errors import BusinessRuleError

        raise BusinessRuleError("Username is required.")
    user, token = AuthService(db).authenticate(
        username=payload.username,
        email=payload.email,
        password=payload.password,
        client_ip=client_ip(request),
    )
    return LoginResponse(
        access_token=token,
        user_id=user.id,
        username=user.username,
        email=user.email,
        role=user.role,
        full_name=user.full_name,
        must_change_password=user.must_change_password,
        category_ids=user.category_ids,
        is_admin=user.role == "admin",
        permissions=permissions_for(user.role),
    )


@router.get("/auth/me")
def me(principal: Annotated[object, Depends(get_current_principal)]) -> dict:
    if principal is None:
        return {"authenticated": False, "reason": "auth_disabled"}
    allowed = principal.allowed_category_ids()
    return {
        "authenticated": True,
        "user_id": str(principal.user_id),
        "username": principal.username,
        "email": principal.email,
        "role": principal.role,
        "full_name": principal.full_name,
        "must_change_password": principal.must_change_password,
        "category_ids": [str(value) for value in allowed] if allowed is not None else None,
        "is_admin": principal.is_admin(),
        "permissions": principal.permissions,
    }


@router.get("/auth/users", response_model=list[UserRead])
def list_users(
    db: DbSession,
    _guard: Annotated[None, Depends(require_admin)],
) -> list[UserRead]:
    return [_read_user(user) for user in AuthService(db).list_users()]


@router.post("/auth/users", response_model=UserRead, status_code=201)
def create_user(
    payload: UserCreateRequest,
    db: DbSession,
    principal: Annotated[object, Depends(get_current_principal)],
    _guard: Annotated[None, Depends(require_admin)],
) -> UserRead:
    actor = principal.username if principal is not None else "system"
    user = AuthService(db).register(
        username=payload.username,
        email=payload.email,
        password=payload.password,
        role=payload.role,
        full_name=payload.full_name,
        actor=actor,
        category_ids=payload.category_ids,
        # Credentials are administered by the super admin; no forced change.
        must_change_password=False,
    )
    return _read_user(user)


@router.patch("/auth/users/{user_id}", response_model=UserRead)
def update_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    db: DbSession,
    principal: Annotated[object, Depends(get_current_principal)],
    _guard: Annotated[None, Depends(require_admin)],
) -> UserRead:
    actor = principal.username if principal is not None else "system"
    user = AuthService(db).admin_update_user(
        user_id=user_id,
        username=payload.username,
        role=payload.role,
        is_active=payload.is_active,
        full_name=payload.full_name,
        category_ids=payload.category_ids,
        new_password=payload.new_password,
        actor=actor,
    )
    return _read_user(user)


@router.delete("/auth/users/{user_id}", status_code=204)
def delete_user(
    user_id: uuid.UUID,
    db: DbSession,
    principal: Annotated[object, Depends(get_current_principal)],
    _guard: Annotated[None, Depends(require_admin)],
) -> Response:
    actor = principal.username if principal is not None else "system"
    AuthService(db).delete_user(
        user_id=user_id,
        actor=actor,
        acting_user_id=principal.user_id if principal is not None else None,
    )
    return Response(status_code=204)


__all__ = ["router"]
