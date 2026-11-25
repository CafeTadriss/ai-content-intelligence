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
import re
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any, ClassVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError, BusinessRuleError
from app.domain.permissions import has_permission, permissions_for
from app.models.enums import UserRole
from app.models.intelligence import User, UserCategory
from app.repositories.intelligence import AuditRepository

_TOKEN_VERSION = "v1"
_ALGORITHM = "pbkdf2_sha256"
_USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,149}$")


def normalize_username(value: str) -> str:
    """Canonical username form: trimmed, lower-cased, no spaces."""
    return (value or "").strip().lower()


def validate_username(value: str) -> str:
    normalized = normalize_username(value)
    if not _USERNAME_PATTERN.match(normalized):
        raise BusinessRuleError(
            "Username must be 3-150 characters using letters, digits, dot, dash or underscore.",
            details={"username": normalized},
        )
    return normalized


@dataclass
class Principal:
    user_id: uuid.UUID
    email: str | None
    role: str
    username: str = ""
    category_ids: list[uuid.UUID] | None = None
    full_name: str | None = None
    must_change_password: bool = False

    @property
    def permissions(self) -> list[str]:
        return permissions_for(self.role)

    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN.value

    def can(self, *roles: str) -> bool:
        return self.role in roles

    def has(self, permission) -> bool:
        return has_permission(self.role, permission)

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
        username: str | None = None,
        password: str,
        role: str,
        email: str | None = None,
        full_name: str | None = None,
        actor: str = "system",
        category_ids: list[uuid.UUID] | None = None,
        must_change_password: bool = False,
    ) -> User:
        """Create an account.

        ``username`` is the login identity. ``email`` is optional contact
        metadata. For backwards compatibility (CLI/tests) a missing username is
        derived from the email local-part; a missing email is left empty.
        """
        raw_username = (username or "").strip()
        if not raw_username and email:
            raw_username = email.split("@", 1)[0]
        normalized_username = validate_username(raw_username)

        normalized_email = (email or "").strip().lower() or None
        if normalized_email is not None and ("@" not in normalized_email or len(normalized_email) > 255):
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
        if self.get_by_username(normalized_username) is not None:
            raise BusinessRuleError("A user with this username already exists.")
        if normalized_email is not None and self.get_by_email(normalized_email) is not None:
            raise BusinessRuleError("A user with this email already exists.")

        validated_categories = self._validate_category_ids(category_ids or [])
        user = User(
            username=normalized_username,
            email=normalized_email,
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
                "username": normalized_username,
                "email": normalized_email,
                "role": role,
                "category_ids": [str(value) for value in validated_categories],
                "must_change_password": must_change_password,
            },
        )
        self.db.commit()
        return user

    def get_by_username(self, username: str) -> User | None:
        normalized = normalize_username(username)
        if not normalized:
            return None
        return self.db.scalar(select(User).where(func_lower(User.username) == normalized))

    def get_by_email(self, email: str) -> User | None:
        normalized = (email or "").strip().lower()
        if not normalized:
            return None
        return self.db.scalar(select(User).where(func_lower(User.email) == normalized))

    def get(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def list_users(self) -> list[User]:
        return list(self.db.scalars(select(User).order_by(User.username)))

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

    def authenticate(
        self,
        *,
        username: str | None = None,
        email: str | None = None,
        password: str,
        client_ip: str = "",
    ) -> tuple[User, str]:
        """Verify credentials.

        Login is username-based. ``email`` is accepted as a compatibility alias
        for the CLI/tests and resolves to the same account when no username
        matches (legacy rows whose username was backfilled from the email).
        """
        identity = normalize_username(username or email or "")
        self._enforce_rate_limit(identity, client_ip)
        user = self.get_by_username(identity)
        if user is None and identity:
            user = self.get_by_email(identity)
        # Always run a hash comparison so timing does not reveal whether the
        # account exists; the generic message below does the same.
        stored = user.password_hash if user is not None else hash_password("timing-equalizer")
        ok = verify_password(password or "", stored)
        if user is None or not ok:
            self._record_failed_attempt(identity, client_ip)
            raise AuthenticationError("Username or password is incorrect.")
        if not user.is_active:
            raise AuthenticationError("This account is deactivated.")

        self._reset_failures(identity, client_ip)
        user.last_login_at = self._now()
        self.audit.add(
            event_type="user_login",
            entity_type="user",
            entity_id=user.id,
            actor=user.username,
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
        """Verify the current password and set a new one."""
        user = self.get(user_id)
        if user is None:
            raise AuthenticationError("User not found.")
        if not verify_password(current_password or "", user.password_hash):
            self._record_failed_attempt(user.username, "")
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
            actor=actor or user.username,
            details={},
        )
        self.db.commit()
        return user

    def admin_update_user(
        self,
        *,
        user_id: uuid.UUID,
        username: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
        full_name: str | None = None,
        category_ids: list[uuid.UUID] | None = None,
        new_password: str | None = None,
        actor: str = "system",
    ) -> User:
        """Admin user management (the only way credentials change).

        Every change is audited; the reset password value is never logged.
        """
        user = self.get(user_id)
        if user is None:
            raise BusinessRuleError("User not found.")
        changes: dict[str, object] = {}
        if username is not None:
            normalized_username = validate_username(username)
            if normalized_username != user.username:
                existing = self.get_by_username(normalized_username)
                if existing is not None and existing.id != user.id:
                    raise BusinessRuleError("A user with this username already exists.")
                changes["username"] = {"from": user.username, "to": normalized_username}
                user.username = normalized_username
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
            # Credentials are administered centrally by the super admin; there
            # is no forced-change-at-next-login flow.
            user.must_change_password = False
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

    def delete_user(
        self,
        *,
        user_id: uuid.UUID,
        actor: str = "system",
        acting_user_id: uuid.UUID | None = None,
    ) -> None:
        """Permanently delete an account (super admin only).

        Guards keep the system reachable: nobody can delete their own account
        and the last active admin cannot be deleted. ``user_categories`` rows
        cascade through the FK; audit history stays because ``actor`` is a
        plain string column, so past events keep their attribution.
        """
        user = self.get(user_id)
        if user is None:
            raise BusinessRuleError("User not found.")
        if acting_user_id is not None and user.id == acting_user_id:
            raise BusinessRuleError("You cannot delete your own account.")
        if user.role == UserRole.ADMIN.value and user.is_active:
            active_admins = sum(
                1
                for account in self.list_users()
                if account.role == UserRole.ADMIN.value and account.is_active
            )
            if active_admins <= 1:
                raise BusinessRuleError("The last active admin account cannot be deleted.")
        details = {"username": user.username, "role": user.role}
        self.db.delete(user)
        self.db.flush()
        self.audit.add(
            event_type="user_deleted",
            entity_type="user",
            entity_id=user_id,
            actor=actor,
            details=details,
        )
        self.db.commit()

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
            "username": user.username,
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
            username=user.username,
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
        return Principal(
            user_id=user_id,
            username=str(payload.get("username", "")),
            email=payload.get("email"),
            role=str(payload.get("role", "")),
        )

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


__all__ = [
    "AuthService",
    "Principal",
    "hash_password",
    "normalize_username",
    "validate_username",
    "verify_password",
]
