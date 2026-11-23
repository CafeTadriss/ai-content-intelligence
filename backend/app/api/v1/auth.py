"""Authentication endpoints: login, current principal, password change, user administration."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.api.deps import DbSession, client_ip, get_current_principal, require_admin
from app.services.auth import AuthService

router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=1024)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: uuid.UUID
    email: str
    role: str
    full_name: str | None
    must_change_password: bool
    category_ids: list[uuid.UUID]


class UserRead(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    role: str
    is_active: bool
    must_change_password: bool
    category_ids: list[uuid.UUID]
    last_login_at: datetime | None
    created_at: datetime


class UserCreateRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=1024)
    role: str
    full_name: str | None = Field(default=None, max_length=255)
    category_ids: list[uuid.UUID] = Field(default_factory=list)


class UserUpdateRequest(BaseModel):
    role: str | None = None
    is_active: bool | None = None
    full_name: str | None = Field(default=None, max_length=255)
    category_ids: list[uuid.UUID] | None = None
    new_password: str | None = Field(default=None, min_length=1, max_length=1024)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


def _read_user(user) -> UserRead:
    return UserRead(
        id=user.id,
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
    user, token = AuthService(db).authenticate(
        email=payload.email,
        password=payload.password,
        client_ip=client_ip(request),
    )
    return LoginResponse(
        access_token=token,
        user_id=user.id,
        email=user.email,
        role=user.role,
        full_name=user.full_name,
        must_change_password=user.must_change_password,
        category_ids=user.category_ids,
    )


@router.get("/auth/me")
def me(principal: Annotated[object, Depends(get_current_principal)]) -> dict:
    if principal is None:
        return {"authenticated": False, "reason": "auth_disabled"}
    allowed = principal.allowed_category_ids()
    return {
        "authenticated": True,
        "user_id": str(principal.user_id),
        "email": principal.email,
        "role": principal.role,
        "full_name": principal.full_name,
        "must_change_password": principal.must_change_password,
        "category_ids": [str(value) for value in allowed] if allowed is not None else None,
        "is_admin": principal.is_admin(),
    }


@router.post("/auth/change-password", response_model=UserRead)
def change_password(
    payload: ChangePasswordRequest,
    db: DbSession,
    principal: Annotated[object, Depends(get_current_principal)],
) -> UserRead:
    if principal is None:
        # Auth disabled in development: nothing to change.
        from app.core.errors import BusinessRuleError

        raise BusinessRuleError("Password change requires authentication to be enabled.")
    user = AuthService(db).change_password(
        user_id=principal.user_id,  # type: ignore[attr-defined]
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    return _read_user(user)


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
    actor = principal.email if principal is not None else "system"
    user = AuthService(db).register(
        email=payload.email,
        password=payload.password,
        role=payload.role,
        full_name=payload.full_name,
        actor=actor,
        category_ids=payload.category_ids,
        # Admin-set passwords are temporary; the owner must choose their own
        # before the API opens up for them.
        must_change_password=True,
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
    actor = principal.email if principal is not None else "system"
    user = AuthService(db).admin_update_user(
        user_id=user_id,
        role=payload.role,
        is_active=payload.is_active,
        full_name=payload.full_name,
        category_ids=payload.category_ids,
        new_password=payload.new_password,
        actor=actor,
    )
    return _read_user(user)


__all__ = ["router"]
