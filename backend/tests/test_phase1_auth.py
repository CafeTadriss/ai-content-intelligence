"""Phase 1: authentication, RBAC and the publishing confirmation boundary.

Auth is disabled by default (dev/test). When enabled, unauthenticated calls get
401 and role-mismatched calls get 403. Approval only makes content
``export_ready``; external publication requires an explicit confirmation call.
"""

from __future__ import annotations

import pytest

from app.core.config import Settings, get_settings
from app.models.enums import UserRole
from app.services.auth import AuthService, hash_password, verify_password

# ---------------------------------------------------------------- unit level


def test_password_hash_round_trip() -> None:
    stored = hash_password("رمز-بلند-و-امن-۱۲۳", iterations=1000)
    assert stored.startswith("pbkdf2_sha256$")
    assert "رمز" not in stored
    assert verify_password("رمز-بلند-و-امن-۱۲۳", stored)
    assert not verify_password("رمز-نادرست", stored)


def test_token_round_trip_and_tamper_detection(db) -> None:
    settings = Settings(environment="test", auth_secret_key="unit-test-signing-key")
    service = AuthService(db, settings)
    user = service.register(
        username="editor.test",
        email="editor@example.com",
        password="a-long-secure-password",
        role=UserRole.EDITOR.value,
    )
    token = service.issue_token(user)
    principal = service.verify_token(token)
    assert principal.username == "editor.test"
    assert principal.email == "editor@example.com"
    assert principal.role == UserRole.EDITOR.value

    tampered = token[:-4] + ("0000" if not token.endswith("0000") else "1111")
    from app.core.errors import AuthenticationError

    with pytest.raises(AuthenticationError):
        service.verify_token(tampered)


# ------------------------------------------------------------ API level (off)


def test_endpoints_open_while_auth_disabled(client, approved_cycle) -> None:
    assert get_settings().auth_enabled is False
    response = client.post(
        f"/api/v1/cycles/{approved_cycle.cycle.id}/approvals",
        json={
            "reviewer_id": "anyone",
            "decisions": [
                {"topic_id": str(approved_cycle.approved[0].id), "decision": "approved"}
            ],
        },
    )
    # Auth is off, so the request is not rejected for authentication; it may
    # still fail validation (409/422) depending on state.
    assert response.status_code in {200, 409, 422}


# ----------------------------------------------------------- API level (on)


@pytest.fixture()
def auth_client(db, monkeypatch):
    """TestClient with AUTH_ENABLED=true and one admin, one viewer."""

    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-signing-key-not-for-production")
    get_settings.cache_clear()
    from fastapi.testclient import TestClient

    from app.db.session import SessionLocal

    with SessionLocal() as db:
        service = AuthService(db)
        service.register(
            username="admin",
            email="admin@example.com",
            password="admin-password-123",
            role=UserRole.ADMIN.value,
        )
        service.register(
            username="viewer",
            email="viewer@example.com",
            password="viewer-password-123",
            role=UserRole.VIEWER.value,
        )

    with TestClient(app) as test_client:
        admin_token = test_client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "admin-password-123"},
        ).json()["access_token"]
        viewer_token = test_client.post(
            "/api/v1/auth/login",
            json={"username": "viewer", "password": "viewer-password-123"},
        ).json()["access_token"]
        yield test_client, admin_token, viewer_token

    get_settings.cache_clear()


def test_missing_token_is_unauthorized(auth_client) -> None:
    client, _, _ = auth_client
    response = client.post(
        "/api/v1/settings/image-providers",
        json={"name": "x", "provider_type": "mock"},
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


def test_invalid_token_is_unauthorized(auth_client) -> None:
    client, _, _ = auth_client
    response = client.get(
        "/api/v1/auth/users",
        headers={"Authorization": "Bearer not-a-real-token"},
    )
    assert response.status_code == 401


def test_viewer_cannot_administrate(auth_client) -> None:
    client, _, viewer_token = auth_client
    response = client.post(
        "/api/v1/settings/image-providers",
        json={"name": "viewer-config", "provider_type": "mock"},
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_admin_can_administrate(auth_client) -> None:
    client, admin_token, _ = auth_client
    response = client.post(
        "/api/v1/settings/image-providers",
        json={"name": "admin-config", "provider_type": "mock"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response.status_code == 201


def test_login_rejects_wrong_password(db, monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from app.db.session import SessionLocal
    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("AUTH_SECRET_KEY", "test-signing-key-not-for-production")
    get_settings.cache_clear()
    try:
        with SessionLocal() as db:
            AuthService(db).register(
                username="login.user",
                email="login@example.com",
                password="correct-horse-battery",
                role=UserRole.EDITOR.value,
            )
        with TestClient(app) as client:
            bad = client.post(
                "/api/v1/auth/login",
                json={"username": "login.user", "password": "wrong-password"},
            )
            assert bad.status_code == 401
            good = client.post(
                "/api/v1/auth/login",
                json={"username": "login.user", "password": "correct-horse-battery"},
            )
            assert good.status_code == 200
            assert good.json()["role"] == UserRole.EDITOR.value
            assert good.json()["username"] == "login.user"
    finally:
        get_settings.cache_clear()


# ------------------------------------------------- publishing boundary (Phase 1)


def test_approval_only_makes_content_export_ready(client, db, generated_content_item) -> None:
    item = generated_content_item

    response = client.post(
        f"/api/v1/content/items/{item.id}/review",
        json={"reviewer_id": "reviewer-1", "decision": "approved"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "approved"
    assert body["publication_status"] == "export_ready"
    assert body["published_at"] is None, "approval alone must not mark content published"


def test_publish_confirmation_is_explicit_and_idempotent(client, db, generated_content_item) -> None:
    item = generated_content_item

    client.post(
        f"/api/v1/content/items/{item.id}/review",
        json={"reviewer_id": "reviewer-1", "decision": "approved"},
    )
    first = client.post(
        f"/api/v1/content/items/{item.id}/publish",
        json={"reviewer_id": "reviewer-1", "reference": "t.me/cafetadrispro/123"},
    )
    assert first.status_code == 200
    body = first.json()
    assert body["publication_status"] == "published"
    assert body["publication_reference"] == "t.me/cafetadrispro/123"
    published_at = body["published_at"]
    assert published_at is not None

    second = client.post(
        f"/api/v1/content/items/{item.id}/publish",
        json={"reviewer_id": "reviewer-1", "reference": "t.me/cafetadrispro/123"},
    )
    assert second.status_code == 200
    assert second.json()["published_at"] == published_at


def test_publish_requires_approved_content(client, db, generated_content_item) -> None:
    item = generated_content_item
    response = client.post(
        f"/api/v1/content/items/{item.id}/publish",
        json={"reviewer_id": "reviewer-1", "reference": "x"},
    )
    assert response.status_code == 422
