"""Authentication and RBAC.

Design notes
------------
* Passwords: PBKDF2-HMAC-SHA256 with a per-user random salt, stored as
  ``pbkdf2_sha256$<iterations>$<salt_hex>$<hash_hex>``. Plaintext is never
  persisted and verification is constant-time.
* Tokens: stateless HMAC-SHA256 signed blobs ``v1.<payload_b64url>.<sig_hex>``
  carrying ``sub`` (user id), ``role`` and ``exp``. No server-side session
  store is needed; revocation is achieved by rotating ``AUTH_SECRET_KEY``.
* Enforcement: ``AUTH_ENABLED=false`` (dev/test) lets every request through so
  the existing suite and local workflow are unaffected. ``AUTH_ENABLED=true``
  requires a valid bearer token; role checks are opt-in per endpoint.
* Secret handling: the signing key lives only in configuration. Bootstrap
  credentials come from the environment, never from code defaults.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError, BusinessRuleError
from app.models.enums import UserRole
from app.models.intelligence import User
from app.repositories.intelligence import AuditRepository

_TOKEN_VERSION = "v1"
_ALGORITHM = "pbkdf2_sha256"


@dataclass
class Principal:
    user_id: uuid.UUID
    email: str
    role: str

    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN.value

    def can(self, *roles: str) -> bool:
        return self.role in roles


def hash_password(password: str, *, iterations: int | None = None) -> str:
    effective = iterations if iterations is not None else get_settings().auth_pbkdf2_iterations
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, effective)
    return f"{_ALGORITHM}${effective}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations_text, salt_hex, hash_hex = stored.split("$", 3)
        if algorithm != _ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations_text))
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


class AuthService:
    def __init__(self, db: Session, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.audit = AuditRepository(db)

    # ----------------------------------------------------------------- users

    def register(
        self,
        *,
        email: str,
        password: str,
        role: str,
        full_name: str | None = None,
        actor: str = "system",
    ) -> User:
        normalized = (email or "").strip().lower()
        if "@" not in normalized or len(normalized) > 255:
            raise BusinessRuleError("A valid email address is required.")
        if role not in {member.value for member in UserRole}:
            raise BusinessRuleError(
                f"Unknown role '{role}'.",
                details={"known_roles": [member.value for member in UserRole]},
            )
        if len(password or "") < self.settings.auth_min_password_length:
            raise BusinessRuleError(
                f"Password must be at least {self.settings.auth_min_password_length} characters long."
            )
        if self.get_by_email(normalized) is not None:
            raise BusinessRuleError("A user with this email already exists.")

        user = User(
            email=normalized,
            password_hash=hash_password(password, iterations=self.settings.auth_pbkdf2_iterations),
            full_name=(full_name or "").strip() or None,
            role=role,
        )
        self.db.add(user)
        self.db.flush()
        self.audit.add(
            event_type="user_registered",
            entity_type="user",
            entity_id=user.id,
            actor=actor,
            details={"email": normalized, "role": role},
        )
        self.db.commit()
        return user

    def get_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(func_lower(User.email) == (email or "").strip().lower()))

    def get(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def list_users(self) -> list[User]:
        return list(self.db.scalars(select(User).order_by(User.email)))

    # ----------------------------------------------------------------- login

    def authenticate(self, *, email: str, password: str) -> tuple[User, str]:
        user = self.get_by_email(email)
        # Always run a hash comparison so timing does not reveal whether the
        # email exists; the generic message below does the same.
        stored = user.password_hash if user is not None else hash_password("timing-equalizer")
        ok = verify_password(password or "", stored)
        if user is None or not ok:
            raise AuthenticationError("Email or password is incorrect.")
        if not user.is_active:
            raise AuthenticationError("This account is deactivated.")

        user.last_login_at = self._now()
        self.audit.add(
            event_type="user_login",
            entity_type="user",
            entity_id=user.id,
            actor=user.email,
            details={},
        )
        self.db.commit()
        return user, self.issue_token(user)

    # ---------------------------------------------------------------- tokens

    def issue_token(self, user: User) -> str:
        payload = {
            "sub": str(user.id),
            "email": user.email,
            "role": user.role,
            "exp": int(time.time()) + self.settings.auth_token_ttl_seconds,
        }
        body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode()
        signature = self._sign(body)
        return f"{_TOKEN_VERSION}.{body}.{signature}"

    def verify_token(self, token: str) -> Principal:
        if not token:
            raise AuthenticationError("Authentication is required.")
        try:
            version, body, signature = token.split(".", 2)
        except ValueError as exc:
            raise AuthenticationError("Malformed authentication token.") from exc
        if version != _TOKEN_VERSION:
            raise AuthenticationError("Unsupported token version.")
        expected = self._sign(body)
        if not hmac.compare_digest(expected, signature):
            raise AuthenticationError("Invalid authentication token.")
        try:
            payload: dict[str, Any] = json.loads(base64.urlsafe_b64decode(body.encode()))
        except (ValueError, TypeError) as exc:
            raise AuthenticationError("Malformed authentication token.") from exc
        if int(payload.get("exp", 0)) < int(time.time()):
            raise AuthenticationError("Authentication token has expired.")
        try:
            user_id = uuid.UUID(str(payload.get("sub")))
        except ValueError as exc:
            raise AuthenticationError("Malformed authentication token.") from exc
        return Principal(user_id=user_id, email=str(payload.get("email", "")), role=str(payload.get("role", "")))

    def _sign(self, body: str) -> str:
        secret = self.settings.auth_secret_key
        if secret is None:
            # Fail loudly rather than signing with an implicit default.
            raise AuthenticationError("AUTH_SECRET_KEY is not configured; cannot verify tokens.")
        key = secret.get_secret_value().encode()
        return hmac.new(key, body.encode(), hashlib.sha256).hexdigest()

    @staticmethod
    def _now():
        from datetime import UTC, datetime

        return datetime.now(UTC)


def func_lower(column):
    from sqlalchemy import func

    return func.lower(column)


__all__ = ["AuthService", "Principal", "hash_password", "verify_password"]
