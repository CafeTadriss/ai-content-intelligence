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
from typing import Any, ClassVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError, BusinessRuleError
from app.models.enums import UserRole
from app.models.intelligence import User, UserCategory
from app.repositories.intelligence import AuditRepository

_TOKEN_VERSION = "v1"
_ALGORITHM = "pbkdf2_sha256"


@dataclass
class Principal:
    user_id: uuid.UUID
    email: str
    role: str
    category_ids: list[uuid.UUID] | None = None
    full_name: str | None = None
    must_change_password: bool = False

    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN.value

    def can(self, *roles: str) -> bool:
        return self.role in roles

    def allowed_category_ids(self) -> list[uuid.UUID] | None:
        """Categories this principal may act on, or ``None`` for unrestricted.

        ``None`` is returned while auth is disabled (dev/test open access) and
        for admins — call sites treat ``None`` as "no filtering".
        """
        if self.category_ids is None or self.is_admin():
            return None
        return list(self.category_ids)

    def may_access_category(self, category_id: uuid.UUID | None) -> bool:
        if category_id is None or self.category_ids is None or self.is_admin():
            return True
        return category_id in self.category_ids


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
        category_ids: list[uuid.UUID] | None = None,
        must_change_password: bool = False,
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

        validated_categories = self._validate_category_ids(category_ids or [])
        user = User(
            email=normalized,
            password_hash=hash_password(password, iterations=self.settings.auth_pbkdf2_iterations),
            full_name=(full_name or "").strip() or None,
            role=role,
            must_change_password=must_change_password,
        )
        self.db.add(user)
        self.db.flush()
        for category_id in validated_categories:
            self.db.add(UserCategory(user_id=user.id, category_id=category_id))
        self.db.flush()
        self.audit.add(
            event_type="user_registered",
            entity_type="user",
            entity_id=user.id,
            actor=actor,
            details={
                "email": normalized,
                "role": role,
                "category_ids": [str(value) for value in validated_categories],
                "must_change_password": must_change_password,
            },
        )
        self.db.commit()
        return user

    def get_by_email(self, email: str) -> User | None:
        return self.db.scalar(select(User).where(func_lower(User.email) == (email or "").strip().lower()))

    def get(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def list_users(self) -> list[User]:
        return list(self.db.scalars(select(User).order_by(User.email)))

    def _validate_category_ids(self, category_ids: list[uuid.UUID]) -> list[uuid.UUID]:
        """Deduplicate ids and ensure every category exists.

        A bad id would otherwise surface as a database integrity error; this
        turns it into a clear 422 with the offending ids.
        """
        from app.models.catalog import Category

        unique = list(dict.fromkeys(category_ids))
        if not unique:
            return []
        found = set(self.db.scalars(select(Category.id).where(Category.id.in_(unique))).all())
        missing = [str(value) for value in unique if value not in found]
        if missing:
            raise BusinessRuleError(
                "One or more category ids do not exist.",
                details={"category_ids": missing},
            )
        return unique

    def allowed_category_ids(self, user: User) -> list[uuid.UUID] | None:
        if user.role == UserRole.ADMIN.value:
            return None
        return user.category_ids

    # ----------------------------------------------------------------- login

    def authenticate(self, *, email: str, password: str, client_ip: str = "") -> tuple[User, str]:
        identity = (email or "").strip().lower()
        self._enforce_rate_limit(identity, client_ip)
        user = self.get_by_email(identity)
        # Always run a hash comparison so timing does not reveal whether the
        # email exists; the generic message below does the same.
        stored = user.password_hash if user is not None else hash_password("timing-equalizer")
        ok = verify_password(password or "", stored)
        if user is None or not ok:
            self._record_failed_attempt(identity, client_ip)
            raise AuthenticationError("Email or password is incorrect.")
        if not user.is_active:
            raise AuthenticationError("This account is deactivated.")

        self._reset_failures(identity, client_ip)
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

    def change_password(
        self,
        *,
        user_id: uuid.UUID,
        current_password: str,
        new_password: str,
        actor: str | None = None,
    ) -> User:
        """Verify the current password, set a new one, clear the forced flag."""
        user = self.get(user_id)
        if user is None:
            raise AuthenticationError("User not found.")
        if not verify_password(current_password or "", user.password_hash):
            self._record_failed_attempt(user.email, "")
            raise AuthenticationError("Current password is incorrect.")
        if len(new_password or "") < self.settings.auth_min_password_length:
            raise BusinessRuleError(
                f"Password must be at least {self.settings.auth_min_password_length} characters long."
            )
        if verify_password(new_password or "", user.password_hash):
            raise BusinessRuleError("The new password must differ from the current password.")
        user.password_hash = hash_password(new_password, iterations=self.settings.auth_pbkdf2_iterations)
        user.must_change_password = False
        self.audit.add(
            event_type="password_changed",
            entity_type="user",
            entity_id=user.id,
            actor=actor or user.email,
            details={},
        )
        self.db.commit()
        return user

    def admin_update_user(
        self,
        *,
        user_id: uuid.UUID,
        role: str | None = None,
        is_active: bool | None = None,
        full_name: str | None = None,
        category_ids: list[uuid.UUID] | None = None,
        new_password: str | None = None,
        actor: str = "system",
    ) -> User:
        """Admin user management. Every change is audited; password resets force
        a change at next login (the reset value is never logged)."""
        user = self.get(user_id)
        if user is None:
            raise BusinessRuleError("User not found.")
        changes: dict[str, object] = {}
        if role is not None and role != user.role:
            if role not in {member.value for member in UserRole}:
                raise BusinessRuleError(
                    f"Unknown role '{role}'.",
                    details={"known_roles": [member.value for member in UserRole]},
                )
            changes["role"] = {"from": user.role, "to": role}
            user.role = role
        if is_active is not None and is_active != user.is_active:
            changes["is_active"] = is_active
            user.is_active = is_active
        if full_name is not None and (full_name.strip() or None) != user.full_name:
            changes["full_name"] = full_name.strip()
            user.full_name = full_name.strip() or None
        if new_password is not None:
            if len(new_password) < self.settings.auth_min_password_length:
                raise BusinessRuleError(
                    f"Password must be at least {self.settings.auth_min_password_length} characters long."
                )
            user.password_hash = hash_password(new_password, iterations=self.settings.auth_pbkdf2_iterations)
            user.must_change_password = True
            changes["password_reset"] = True
        if category_ids is not None:
            normalized = self._validate_category_ids(category_ids)
            current = set(user.category_ids)
            target = set(normalized)
            if current != target:
                changes["category_ids"] = {
                    "from": sorted(str(v) for v in current),
                    "to": sorted(str(v) for v in target),
                }
                for link in list(user.category_links):
                    if link.category_id not in target:
                        self.db.delete(link)
                for category_id in target - current:
                    self.db.add(UserCategory(user_id=user.id, category_id=category_id))
                self.db.flush()
        if not changes:
            return user
        self.audit.add(
            event_type="user_updated",
            entity_type="user",
            entity_id=user.id,
            actor=actor,
            details={"changes": changes},
        )
        self.db.commit()
        return user

    # -------------------------------------------------- login rate limiting
    #
    # In-process sliding window; adequate for the single-node deployment this
    # project targets. Distributed deployments should front the API with a
    # shared limiter (documented in docs/operations/configuration.md).

    _LOGIN_MAX_FAILURES = 5
    _LOGIN_WINDOW_SECONDS = 15 * 60
    _LOGIN_BLOCK_SECONDS = 15 * 60

    _failed_logins: ClassVar[dict[str, list[float]]] = {}
    _blocked_logins: ClassVar[dict[str, float]] = {}

    def _rate_key(self, email: str, client_ip: str) -> str:
        return f"{client_ip or '-'}|{email or '-'}"

    def _enforce_rate_limit(self, email: str, client_ip: str) -> None:
        key = self._rate_key(email, client_ip)
        blocked_until = self._blocked_logins.get(key)
        now = time.time()
        if blocked_until is not None:
            if now < blocked_until:
                raise BusinessRuleError(
                    "Too many failed login attempts. Try again later.",
                    details={"retry_after_seconds": int(blocked_until - now)},
                )
            self._blocked_logins.pop(key, None)
            self._failed_logins.pop(key, None)

    def _record_failed_attempt(self, email: str, client_ip: str) -> None:
        key = self._rate_key(email, client_ip)
        now = time.time()
        window_start = now - self._LOGIN_WINDOW_SECONDS
        attempts = [t for t in self._failed_logins.get(key, []) if t > window_start]
        attempts.append(now)
        self._failed_logins[key] = attempts
        if len(attempts) >= self._LOGIN_MAX_FAILURES:
            self._blocked_logins[key] = now + self._LOGIN_BLOCK_SECONDS
            self._failed_logins.pop(key, None)

    def _reset_failures(self, email: str, client_ip: str) -> None:
        key = self._rate_key(email, client_ip)
        self._failed_logins.pop(key, None)
        self._blocked_logins.pop(key, None)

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

    def principal_for(self, user: User) -> Principal:
        """Load the full principal (category scope, flags) from the database."""
        return Principal(
            user_id=user.id,
            email=user.email,
            role=user.role,
            category_ids=self.allowed_category_ids(user),
            full_name=user.full_name,
            must_change_password=user.must_change_password,
        )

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
            expires_at = int(payload.get("exp", 0))
        except (ValueError, TypeError) as exc:
            raise AuthenticationError("Malformed authentication token.") from exc
        if expires_at < int(time.time()):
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
