"""Administrative CLI for authentication bootstrap.

The production settings validator refuses to boot with ``AUTH_ENABLED=false``.
On a fresh database, however, ``POST /auth/users`` is itself admin-guarded, so
nobody could ever create the first account — the classic bootstrap
chicken-and-egg. This module closes that gap.

Usage::

    # Preferred: credentials come from the environment (never argv, never logs).
    AUTH_BOOTSTRAP_ADMIN_EMAIL=admin@example.com \\
    AUTH_BOOTSTRAP_ADMIN_PASSWORD='long-random-secret' \\
    python -m app.auth_cli bootstrap

    # Explicit override (still never printed or logged):
    python -m app.auth_cli bootstrap --email admin@example.com --password '...'

    # Optional extra users, e.g. category managers (Phase 2 accounts):
    python -m app.auth_cli create-user --email ai@cafetadris.com \\
        --password '...' --role editor --full-name 'AI Manager'

Behavior:
* Idempotent — running ``bootstrap`` repeatedly never duplicates or overwrites
  an existing account; it exits cleanly with a report.
* The password is validated against the same policy as the API
  (``AUTH_MIN_PASSWORD_LENGTH``) and stored only as a PBKDF2 hash.
* Every action is recorded in ``audit_events`` with actor ``auth_cli``.
* The password is never echoed, logged, or written to disk by this module.
"""

from __future__ import annotations

import argparse
import getpass
import sys

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.enums import UserRole
from app.services.auth import AuthService


def _known_roles() -> str:
    return ", ".join(member.value for member in UserRole)


def _create(
    db,
    *,
    username: str,
    password: str,
    role: str,
    full_name: str | None,
    actor: str,
    email: str | None = None,
) -> int:
    """Create one user. Returns an exit code (0 created, 3 already exists, 4 error)."""
    service = AuthService(db)
    try:
        user = service.register(
            username=username,
            email=email,
            password=password,
            role=role,
            full_name=full_name,
            actor=actor,
        )
    except Exception as exc:  # BusinessRuleError and anything unexpected.
        message = str(getattr(exc, "detail", None) or exc)
        if "already exists" in message:
            print(f"exists   : {username} (no change)")
            return 3
        print(f"error    : {username}: {message}", file=sys.stderr)
        return 4
    print(f"created  : {user.username} (role={user.role})")
    return 0


def cmd_bootstrap(args: argparse.Namespace) -> int:
    settings = get_settings()
    username = (
        args.username
        or settings.auth_bootstrap_admin_username
        or settings.auth_bootstrap_admin_email
        or ""
    ).strip()
    if "@" in username:
        username = username.split("@", 1)[0]
    password = args.password or (
        settings.auth_bootstrap_admin_password.get_secret_value()
        if settings.auth_bootstrap_admin_password is not None
        else ""
    )
    if not username or not password:
        print(
            "Bootstrap requires AUTH_BOOTSTRAP_ADMIN_EMAIL/USERNAME and "
            "AUTH_BOOTSTRAP_ADMIN_PASSWORD (env) or --username/--password.",
            file=sys.stderr,
        )
        return 2

    with SessionLocal() as db:
        existing = AuthService(db).get_by_username(username)
        if existing is not None:
            print(f"exists   : {existing.username} (role={existing.role}) — bootstrap is idempotent, no change.")
            return 0
        code = _create(
            db,
            username=username,
            password=password,
            role=UserRole.ADMIN.value,
            full_name=args.full_name,
            actor="auth_cli",
        )
    if code == 0:
        print("Done. Keep the bootstrap password safe; it is stored only as a PBKDF2 hash.")
    return code


def cmd_create_user(args: argparse.Namespace) -> int:
    password = args.password
    if not password:
        password = getpass.getpass("Password: ")
    with SessionLocal() as db:
        return _create(
            db,
            username=args.username,
            password=password,
            role=args.role,
            full_name=args.full_name,
            actor="auth_cli",
            email=args.email,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.auth_cli", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    boot = sub.add_parser("bootstrap", help="Create the first admin from env vars or flags (idempotent).")
    boot.add_argument("--username", default=None, help="Admin username (defaults to AUTH_BOOTSTRAP_ADMIN_EMAIL).")
    boot.add_argument("--password", default=None, help="Admin password (defaults to AUTH_BOOTSTRAP_ADMIN_PASSWORD).")
    boot.add_argument("--full-name", default=None, help="Optional display name.")
    boot.set_defaults(func=cmd_bootstrap)

    user = sub.add_parser("create-user", help="Create a single user with an explicit role.")
    user.add_argument("--username", required=True)
    user.add_argument("--email", default=None, help="Optional contact email.")
    user.add_argument("--password", default=None, help="Omit to be prompted (recommended).")
    user.add_argument("--role", default=UserRole.EDITOR.value, help=f"One of: {_known_roles()}")
    user.add_argument("--full-name", default=None)
    user.set_defaults(func=cmd_create_user)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
