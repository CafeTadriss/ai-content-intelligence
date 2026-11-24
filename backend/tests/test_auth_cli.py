"""Tests for the auth bootstrap CLI (the first-admin chicken-and-egg fix)."""

from __future__ import annotations

import pytest

from app.auth_cli import main as cli_main
from app.core.config import get_settings
from app.models.enums import UserRole
from app.services.auth import AuthService


def _set_env(monkeypatch) -> None:
    """Force deterministic env values and drop the cached Settings."""
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_USERNAME", "owner")
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_PASSWORD", "long-random-secret")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-signing-key-not-for-production")
    get_settings.cache_clear()


def test_bootstrap_creates_first_admin(db, monkeypatch) -> None:
    _set_env(monkeypatch)
    code = cli_main(["bootstrap"])
    assert code == 0
    user = AuthService(db).get_by_username("owner")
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
    monkeypatch.delenv("AUTH_BOOTSTRAP_ADMIN_USERNAME", raising=False)
    monkeypatch.delenv("AUTH_BOOTSTRAP_ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("AUTH_BOOTSTRAP_ADMIN_PASSWORD", raising=False)
    get_settings.cache_clear()
    assert cli_main(["bootstrap"]) == 2
    assert AuthService(db).list_users() == []


def test_create_user_with_role(db, monkeypatch) -> None:
    code = cli_main(
        [
            "create-user",
            "--username",
            "ai.manager",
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
    user = AuthService(db).get_by_username("ai.manager")
    assert user is not None
    assert user.email == "ai@cafetadris.com"
    assert user.role == UserRole.EDITOR.value
    assert user.full_name == "AI Manager"


def test_create_user_rejects_short_password(db) -> None:
    assert cli_main(["create-user", "--username", "valid.user", "--password", "short"]) == 4


def test_created_user_can_authenticate(db, monkeypatch) -> None:
    _set_env(monkeypatch)
    cli_main(["create-user", "--username", "login.user", "--password", "long-random-secret"])
    user, token = AuthService(db).authenticate(username="login.user", password="long-random-secret")
    assert user.username == "login.user"
    assert token.split(".", 2)[0] == "v1"


@pytest.mark.parametrize("bad", ["x", "not an email!", "a" * 300, "has space"])
def test_create_user_rejects_bad_username(db, bad) -> None:
    assert cli_main(["create-user", "--username", bad, "--password", "long-random-secret"]) == 4


def test_create_user_rejects_bad_email(db) -> None:
    assert (
        cli_main(
            [
                "create-user",
                "--username",
                "valid.user",
                "--email",
                "not-an-email",
                "--password",
                "long-random-secret",
            ]
        )
        == 4
    )
