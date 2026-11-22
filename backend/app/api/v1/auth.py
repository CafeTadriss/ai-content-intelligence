"""Authentication endpoints: login, current principal, user administration."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import DbSession, get_current_principal, require_admin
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


class UserRead(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    role: str
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime


class UserCreateRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=1024)
    role: str
    full_name: str | None = Field(default=None, max_length=255)


@router.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: DbSession) -> LoginResponse:
    user, token = AuthService(db).authenticate(email=payload.email, password=payload.password)
    return LoginResponse(access_token=token, user_id=user.id, email=user.email, role=user.role)


@router.get("/auth/me")
def me(principal: Annotated[object, Depends(get_current_principal)]) -> dict:
    if principal is None:
        return {"authenticated": False, "reason": "auth_disabled"}
    return {"authenticated": True, "email": principal.email, "role": principal.role}


@router.get("/auth/users", response_model=list[UserRead])
def list_users(
    db: DbSession,
    _guard: Annotated[None, Depends(require_admin)],
) -> list[UserRead]:
    return [
        UserRead(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            is_active=user.is_active,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
        )
        for user in AuthService(db).list_users()
    ]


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
    )
    return UserRead(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


__all__ = ["router"]
