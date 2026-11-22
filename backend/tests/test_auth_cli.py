"""Tests for the auth bootstrap CLI (the first-admin chicken-and-egg fix)."""

from __future__ import annotations

import pytest

from app.auth_cli import main as cli_main
from app.core.config import get_settings
from app.models.enums import UserRole
from app.services.auth import AuthService


def _set_env(monkeypatch) -> None:
    """Force deterministic env values and drop the cached Settings."""
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_EMAIL", "owner@cafetadris.com")
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_PASSWORD", "long-random-secret")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-signing-key-not-for-production")
    get_settings.cache_clear()


def test_bootstrap_creates_first_admin(db, monkeypatch) -> None:
    _set_env(monkeypatch)
    code = cli_main(["bootstrap"])
    assert code == 0
    user = AuthService(db).get_by_email("owner@cafetadris.com")
    assert user is not None
    assert user.role == UserRole.ADMIN.value
    assert user.password_hash.startswith("pbkdf2_sha256$")


def test_bootstrap_is_idempotent(db, monkeypatch) -> None:
    _set_env(monkeypatch)
    assert cli_main(["bootstrap"]) == 0
    # Second run must not duplicate or crash.
    assert cli_main(["bootstrap"]) == 0
    service = AuthService(db)
    assert len(service.list_users()) == 1


def test_bootstrap_requires_credentials(db, monkeypatch) -> None:
    _set_env(monkeypatch)  # ensure a clean, known baseline first
    monkeypatch.delenv("AUTH_BOOTSTRAP_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("AUTH_BOOTSTRAP_ADMIN_PASSWORD", raising=False)
    get_settings.cache_clear()
    assert cli_main(["bootstrap"]) == 2
    assert AuthService(db).list_users() == []


def test_create_user_with_role(db, monkeypatch) -> None:
    code = cli_main(
        [
            "create-user",
            "--email",
            "ai@cafetadris.com",
            "--password",
            "long-random-secret",
            "--role",
            UserRole.EDITOR.value,
            "--full-name",
            "AI Manager",
        ]
    )
    assert code == 0
    user = AuthService(db).get_by_email("ai@cafetadris.com")
    assert user is not None
    assert user.role == UserRole.EDITOR.value
    assert user.full_name == "AI Manager"


def test_create_user_rejects_short_password(db) -> None:
    assert cli_main(["create-user", "--email", "x@y.com", "--password", "short"]) == 4


def test_created_user_can_authenticate(db, monkeypatch) -> None:
    _set_env(monkeypatch)
    cli_main(["create-user", "--email", "login@cafetadris.com", "--password", "long-random-secret"])
    user, token = AuthService(db).authenticate(email="login@cafetadris.com", password="long-random-secret")
    assert user.email == "login@cafetadris.com"
    assert token.split(".", 2)[0] == "v1"


@pytest.mark.parametrize("bad", ["not-an-email", "a" * 300])
def test_create_user_rejects_bad_email(db, bad) -> None:
    assert cli_main(["create-user", "--email", bad, "--password", "long-random-secret"]) == 4
