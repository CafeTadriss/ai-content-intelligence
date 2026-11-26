"""Phase 2: category-scoped RBAC, account governance and Super Admin endpoints.

The matrix under test: a Super Admin (unrestricted), an AI-category manager and
an Academic-category manager (both editors bound to their category through
``user_categories``). Scoped managers must only ever see and mutate their own
category's data, across keywords, inputs, topics, content and clusters.
"""

from __future__ import annotations

from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.enums import UserRole
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, _headers, _login


def _make_keyword(client: TestClient, token: str, category_id: UUID, keyword: str) -> dict:
    response = client.post(
        "/api/v1/keywords",
        json={
            "category_id": str(category_id),
            "keyword": keyword,
            "language": "fa",
            "target_source": "web_search",
        },
        headers=_headers(token),
    )
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------- category scope


def test_scoped_manager_sees_only_own_categories(rbac_client) -> None:
    client, tokens, _ = rbac_client
    response = client.get("/api/v1/categories", headers=_headers(tokens["ai"]))
    assert response.status_code == 200
    slugs = [category["slug"] for category in response.json()]
    assert slugs == ["ai"]


def test_manager_cannot_create_category(rbac_client) -> None:
    client, tokens, _ = rbac_client
    response = client.post(
        "/api/v1/categories",
        json={"name": "دسته جدید", "slug": "new-category"},
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 403


def test_admin_can_create_category(rbac_client) -> None:
    client, tokens, _ = rbac_client
    response = client.post(
        "/api/v1/categories",
        json={"name": "دسته جدید", "slug": "new-category"},
        headers=_headers(tokens["admin"]),
    )
    assert response.status_code == 201


def test_manager_cannot_touch_foreign_category(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    foreign = category_ids["academic"]

    detail = client.get(f"/api/v1/categories/{foreign}", headers=_headers(tokens["ai"]))
    assert detail.status_code == 403

    update = client.patch(
        f"/api/v1/categories/{foreign}",
        json={"description": "hijacked"},
        headers=_headers(tokens["ai"]),
    )
    assert update.status_code == 403


# --------------------------------------------------------------------- keywords


def test_keyword_list_is_scoped(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    admin_token = tokens["admin"]
    ai_keyword = _make_keyword(client, admin_token, category_ids["ai"], "یادگیری ماشین")
    academic_keyword = _make_keyword(client, admin_token, category_ids["academic"], "روش مطالعه")

    ai_view = client.get("/api/v1/keywords", headers=_headers(tokens["ai"]))
    assert ai_view.status_code == 200
    ai_ids = [item["id"] for item in ai_view.json()["items"]]
    assert ai_keyword["id"] in ai_ids
    assert academic_keyword["id"] not in ai_ids

    academic_view = client.get("/api/v1/keywords", headers=_headers(tokens["academic"]))
    assert academic_view.status_code == 200
    academic_ids = [item["id"] for item in academic_view.json()["items"]]
    assert academic_keyword["id"] in academic_ids
    assert ai_keyword["id"] not in academic_ids

    admin_view = client.get("/api/v1/keywords", headers=_headers(admin_token))
    assert set(ai_ids) | set(academic_ids) <= {item["id"] for item in admin_view.json()["items"]}


def test_manager_cannot_create_keyword_in_foreign_category(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    response = client.post(
        "/api/v1/keywords",
        json={
            "category_id": str(category_ids["academic"]),
            "keyword": "موضوع بیگانه",
            "language": "fa",
            "target_source": "web_search",
        },
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 403


def test_manager_cannot_read_or_update_foreign_keyword(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    foreign = _make_keyword(client, tokens["admin"], category_ids["academic"], "آماره توصیفی")

    detail = client.get(f"/api/v1/keywords/{foreign['id']}", headers=_headers(tokens["ai"]))
    assert detail.status_code == 403

    update = client.patch(
        f"/api/v1/keywords/{foreign['id']}",
        json={"is_active": False},
        headers=_headers(tokens["ai"]),
    )
    assert update.status_code == 403


# ----------------------------------------------------------------------- inputs


def test_manager_cannot_ingest_into_foreign_category(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    response = client.post(
        "/api/v1/inputs/text",
        json={
            "category_id": str(category_ids["academic"]),
            "title": "ورودی بیگانه",
            "text": "متن ورودی برای دسته‌ای که مدیر به آن تعلق ندارد.",
        },
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 403


def test_manager_can_ingest_into_own_category(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    response = client.post(
        "/api/v1/inputs/text",
        json={
            "category_id": str(category_ids["ai"]),
            "title": "ورودی مجاز",
            "text": "متن ورودی برای دسته هوش مصنوعی.",
        },
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 201


def test_input_list_is_scoped(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    for slug in ("ai", "academic"):
        created = client.post(
            "/api/v1/inputs/text",
            json={
                "category_id": str(category_ids[slug]),
                "title": f"ورودی {slug}",
                "text": "متن آزمایشی.",
            },
            headers=_headers(tokens["admin"]),
        )
        assert created.status_code == 201

    ai_view = client.get("/api/v1/inputs", headers=_headers(tokens["ai"]))
    assert ai_view.status_code == 200
    titles = [item["title"] for item in ai_view.json()["items"]]
    assert titles == ["ورودی ai"]


# ------------------------------------------------------------------ topics etc.


def test_topic_list_and_detail_are_scoped(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    cycle_id = approved_cycle.cycle.id
    ai_topic = approved_cycle.ai_topics[0]
    academic_topic = approved_cycle.academic_topics[0]

    listing = client.get(f"/api/v1/cycles/{cycle_id}/topics", headers=_headers(tokens["ai"]))
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 30  # 15 approved + 15 pending, all AI
    assert all(item["category_id"] == str(ai_topic.category_id) for item in body["items"])

    foreign = client.get(f"/api/v1/topics/{academic_topic.id}", headers=_headers(tokens["ai"]))
    assert foreign.status_code == 403

    own = client.get(f"/api/v1/topics/{ai_topic.id}", headers=_headers(tokens["ai"]))
    assert own.status_code == 200


def test_manager_cannot_approve_foreign_topic(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    academic_topic = approved_cycle.academic_topics[0]
    response = client.post(
        f"/api/v1/cycles/{approved_cycle.cycle.id}/approvals",
        json={
            "reviewer_id": "ai-manager",
            "decisions": [{"topic_id": str(academic_topic.id), "decision": "approved"}],
        },
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 403


def test_manager_cannot_select_foreign_topic(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    academic_topic = approved_cycle.academic_topics[0]
    response = client.put(
        f"/api/v1/cycles/{approved_cycle.cycle.id}/selections/reels",
        json={"topic_ids": [str(academic_topic.id)]},
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 403


def test_manager_can_select_own_topic(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    ai_topic = approved_cycle.ai_topics[14]  # a pending candidate, not yet selected
    response = client.put(
        f"/api/v1/cycles/{approved_cycle.cycle.id}/selections/reels",
        json={"topic_ids": [str(ai_topic.id)]},
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 200


def test_manager_cannot_approve_unknown_topic(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    response = client.post(
        f"/api/v1/cycles/{approved_cycle.cycle.id}/approvals",
        json={
            "reviewer_id": "ai-manager",
            "decisions": [{"topic_id": str(UUID(int=0)), "decision": "approved"}],
        },
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 404


# --------------------------------------------------------------------- content


def test_content_items_are_scoped(rbac_client, generated_content_item) -> None:
    client, tokens, _ = rbac_client
    item_id = str(generated_content_item.id)

    own = client.get(f"/api/v1/content/items/{item_id}", headers=_headers(tokens["ai"]))
    assert own.status_code == 200

    foreign = client.get(f"/api/v1/content/items/{item_id}", headers=_headers(tokens["academic"]))
    assert foreign.status_code == 403

    listing = client.get(
        f"/api/v1/cycles/{generated_content_item.discovery_cycle_id}/content/items",
        headers=_headers(tokens["academic"]),
    )
    assert listing.status_code == 200
    assert listing.json()["total"] == 0


def test_manager_cannot_review_foreign_content(rbac_client, generated_content_item) -> None:
    client, tokens, _ = rbac_client
    response = client.post(
        f"/api/v1/content/items/{generated_content_item.id}/review",
        json={"reviewer_id": "academic-manager", "decision": "rejected"},
        headers=_headers(tokens["academic"]),
    )
    assert response.status_code == 403


def test_manager_can_review_own_content(rbac_client, generated_content_item) -> None:
    client, tokens, _ = rbac_client
    response = client.post(
        f"/api/v1/content/items/{generated_content_item.id}/review",
        json={"reviewer_id": "ai-manager", "decision": "approved"},
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "approved"


def test_manager_cannot_edit_foreign_content(rbac_client, generated_content_item) -> None:
    client, tokens, _ = rbac_client
    response = client.patch(
        f"/api/v1/content/items/{generated_content_item.id}",
        json={"title": "عنوان هک‌شده"},
        headers=_headers(tokens["academic"]),
    )
    assert response.status_code == 403


# ---------------------------------------------------------------- opportunities


def test_opportunities_are_scoped(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    cycle_id = approved_cycle.cycle.id
    # Build clusters for the whole cycle through the admin path.
    admin_view = client.post(
        f"/api/v1/cycles/{cycle_id}/clusters/rebuild?actor=test", headers=_headers(tokens["admin"])
    )
    assert admin_view.status_code == 200

    ai_view = client.get(f"/api/v1/cycles/{cycle_id}/opportunities", headers=_headers(tokens["ai"]))
    assert ai_view.status_code == 200
    assert ai_view.json()["total"] > 0
    assert all(item["category_slug"] == "ai" for item in ai_view.json()["items"])

    academic_view = client.get(f"/api/v1/cycles/{cycle_id}/opportunities", headers=_headers(tokens["academic"]))
    assert academic_view.status_code == 200
    assert academic_view.json()["total"] > 0
    assert all(item["category_slug"] == "academic" for item in academic_view.json()["items"])


def test_scoped_manager_cannot_rebuild_clusters(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    response = client.post(
        f"/api/v1/cycles/{approved_cycle.cycle.id}/clusters/rebuild?actor=ai-manager",
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 403


def test_manager_cannot_merge_foreign_cluster(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    cycle_id = approved_cycle.cycle.id
    client.post(f"/api/v1/cycles/{cycle_id}/clusters/rebuild?actor=test", headers=_headers(tokens["admin"]))
    listing = client.get(f"/api/v1/cycles/{cycle_id}/opportunities", headers=_headers(tokens["admin"]))
    academic = [item for item in listing.json()["items"] if item["category_slug"] == "academic"]
    assert len(academic) >= 2, "fixture must produce at least two academic clusters"
    response = client.post(
        f"/api/v1/clusters/{academic[0]['id']}/merge",
        json={"source_cluster_ids": [academic[1]["id"]], "actor": "ai-manager"},
        headers=_headers(tokens["ai"]),
    )
    assert response.status_code == 403


# ------------------------------------------------------ discovery settings/feeds


def test_discovery_settings_are_scoped(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    foreign = category_ids["academic"]

    detail = client.get(f"/api/v1/discovery/settings/{foreign}", headers=_headers(tokens["ai"]))
    assert detail.status_code == 403

    update = client.put(
        f"/api/v1/discovery/settings/{foreign}",
        json={"enabled": False},
        headers=_headers(tokens["ai"]),
    )
    assert update.status_code == 403

    own = client.put(
        f"/api/v1/discovery/settings/{category_ids['ai']}",
        json={"enabled": False},
        headers=_headers(tokens["ai"]),
    )
    assert own.status_code == 200
    assert own.json()["enabled"] is False

    listing = client.get("/api/v1/discovery/settings", headers=_headers(tokens["ai"]))
    assert [item["category_slug"] for item in listing.json()] == ["ai"]


def test_rss_feed_management_is_scoped(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    foreign = category_ids["academic"]

    denied = client.post(
        "/api/v1/discovery/rss-feeds",
        json={
            "category_id": str(foreign),
            "feed_url": "https://example.com/feed.xml",
            "source_name": "بیگانه",
        },
        headers=_headers(tokens["ai"]),
    )
    assert denied.status_code == 403

    created = client.post(
        "/api/v1/discovery/rss-feeds",
        json={
            "category_id": str(category_ids["ai"]),
            "feed_url": "https://example.com/feed.xml",
            "source_name": "مجاز",
        },
        headers=_headers(tokens["ai"]),
    )
    assert created.status_code == 201
    feed_id = created.json()["id"]

    deleted = client.delete(f"/api/v1/discovery/rss-feeds/{feed_id}", headers=_headers(tokens["academic"]))
    assert deleted.status_code == 403

    allowed_delete = client.delete(f"/api/v1/discovery/rss-feeds/{feed_id}", headers=_headers(tokens["ai"]))
    assert allowed_delete.status_code == 204


def test_discovery_run_is_narrowed_to_scope(rbac_client, monkeypatch) -> None:
    from app.api.v1.source_discovery import build_runner
    from app.main import app

    executed: list = []
    app.dependency_overrides[build_runner] = lambda: executed.append
    try:
        client, tokens, _ = rbac_client
        response = client.post(
            "/api/v1/discovery/runs",
            json={"sources": [], "trigger": "manual"},
            headers=_headers(tokens["ai"]),
        )
        assert response.status_code == 202
        body = response.json()
        assert len(body["category_ids"]) == 1, "an empty payload must be narrowed to the caller's scope"
    finally:
        app.dependency_overrides.pop(build_runner, None)


# ------------------------------------------------------------- governance (auth)


def test_every_v1_route_requires_a_token_when_auth_enabled(rbac_client) -> None:
    """Routes without an explicit role guard are still closed to anonymous callers."""

    client, _, _ = rbac_client
    for path in ("/api/v1/cycles", "/api/v1/keywords", "/api/v1/content/items/00000000-0000-0000-0000-000000000000"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "unauthenticated"

    # The login endpoint must stay public (it is how tokens are obtained).
    login = client.post("/api/v1/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD})
    assert login.status_code == 200


def test_credentials_are_admin_managed_only(rbac_client) -> None:
    """Self-service password change was removed by product decision.

    The super admin creates/resets every credential; a content manager cannot
    change their own password through the API.
    """

    from app.db.session import SessionLocal
    from app.services.auth import AuthService

    client, tokens, _ = rbac_client
    with SessionLocal() as session:
        temp = AuthService(session).register(
            username="temp.editor",
            email="temp@example.com",
            password="temp-password-123",
            role=UserRole.EDITOR.value,
        )
        temp_id = temp.id

    token = _login(client, "temp.editor", "temp-password-123")
    assert token

    # The self-service endpoint no longer exists.
    removed = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "temp-password-123", "new_password": "brand-new-password-123"},
        headers=_headers(token),
    )
    assert removed.status_code == 404

    # The editor cannot reset anyone's credential either.
    forbidden = client.patch(
        f"/api/v1/auth/users/{temp_id}",
        json={"new_password": "brand-new-password-123"},
        headers=_headers(token),
    )
    assert forbidden.status_code == 403

    # The super admin resets it; the old password stops working immediately.
    reset = client.patch(
        f"/api/v1/auth/users/{temp_id}",
        json={"new_password": "brand-new-password-123"},
        headers=_headers(tokens["admin"]),
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["must_change_password"] is False

    old_login = client.post(
        "/api/v1/auth/login", json={"username": "temp.editor", "password": "temp-password-123"}
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/v1/auth/login", json={"username": "temp.editor", "password": "brand-new-password-123"}
    )
    assert new_login.status_code == 200
    assert temp_id

    allowed = client.get("/api/v1/cycles", headers=_headers(new_login.json()["access_token"]))
    assert allowed.status_code == 200


def test_admin_created_users_can_log_in_immediately(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    created = client.post(
        "/api/v1/auth/users",
        json={
            "username": "new.editor",
            "email": "new.editor@example.com",
            "password": "new-editor-password-123",
            "role": "editor",
            "full_name": "ویرایشگر تازه",
            "category_ids": [str(category_ids["ai"])],
        },
        headers=_headers(tokens["admin"]),
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["username"] == "new.editor"
    assert body["must_change_password"] is False
    assert body["category_ids"] == [str(category_ids["ai"])]

    # The new account signs in with the username/password the admin chose.
    login = client.post(
        "/api/v1/auth/login", json={"username": "new.editor", "password": "new-editor-password-123"}
    )
    assert login.status_code == 200
    assert login.json()["username"] == "new.editor"

    unknown = client.post(
        "/api/v1/auth/users",
        json={
            "username": "bad.category",
            "email": "bad.category@example.com",
            "password": "bad-category-password-123",
            "role": "editor",
            "category_ids": ["00000000-0000-0000-0000-000000000000"],
        },
        headers=_headers(tokens["admin"]),
    )
    assert unknown.status_code == 422, unknown.text
    assert "category" in unknown.json()["error"]["message"].lower()


def test_login_rate_limiting_blocks_after_repeated_failures(rbac_client) -> None:
    client, _, _ = rbac_client
    from app.services.auth import AuthService

    AuthService._failed_logins.clear()
    AuthService._blocked_logins.clear()
    try:
        for _ in range(5):
            failed = client.post(
                "/api/v1/auth/login", json={"username": ADMIN_USERNAME, "password": "totally-wrong"}
            )
            assert failed.status_code == 401
        blocked = client.post(
            "/api/v1/auth/login", json={"username": ADMIN_USERNAME, "password": ADMIN_PASSWORD}
        )
        assert blocked.status_code == 422
        assert "Too many failed login attempts" in blocked.json()["error"]["message"]
    finally:
        AuthService._failed_logins.clear()
        AuthService._blocked_logins.clear()


# --------------------------------------------------------------------- user deletion


def test_admin_can_delete_user_and_access_is_revoked(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    created = client.post(
        "/api/v1/auth/users",
        json={
            "username": "doomed.manager",
            "email": "doomed@example.com",
            "password": "doomed-password-123",
            "role": "editor",
            "category_ids": [str(category_ids["ai"])],
        },
        headers=_headers(tokens["admin"]),
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]

    # A token issued before deletion must stop working afterwards.
    token_before = _login(client, "doomed.manager", "doomed-password-123")
    assert token_before

    deleted = client.delete(f"/api/v1/auth/users/{user_id}", headers=_headers(tokens["admin"]))
    assert deleted.status_code == 204

    listing = client.get("/api/v1/auth/users", headers=_headers(tokens["admin"]))
    assert listing.status_code == 200
    assert all(account["id"] != user_id for account in listing.json())

    revoked = client.post(
        "/api/v1/auth/login", json={"username": "doomed.manager", "password": "doomed-password-123"}
    )
    assert revoked.status_code == 401

    stale = client.get("/api/v1/cycles", headers=_headers(token_before))
    assert stale.status_code == 401

    # The category-scope link rows cascade away with the account.
    from app.db.session import SessionLocal
    from app.models.intelligence import UserCategory

    with SessionLocal() as session:
        remaining = session.scalars(select(UserCategory).where(UserCategory.user_id == UUID(user_id))).all()
        assert remaining == []

    # The deletion is audited like every other governance change.
    audit = client.get(
        "/api/v1/admin/audit-events", params={"event_type": "user_deleted"}, headers=_headers(tokens["admin"])
    )
    assert audit.status_code == 200
    assert audit.json()["total"] >= 1


def test_admin_cannot_delete_own_account(rbac_client) -> None:
    client, tokens, _ = rbac_client
    me = client.get("/api/v1/auth/me", headers=_headers(tokens["admin"]))
    admin_id = me.json()["user_id"]

    response = client.delete(f"/api/v1/auth/users/{admin_id}", headers=_headers(tokens["admin"]))
    assert response.status_code == 422
    assert "own account" in response.json()["error"]["message"].lower()

    # Non-admins cannot delete anyone, least of all an admin.
    forbidden = client.delete(f"/api/v1/auth/users/{admin_id}", headers=_headers(tokens["ai"]))
    assert forbidden.status_code == 403


def test_last_active_admin_cannot_be_deleted(db, seeded) -> None:
    """The service-level guard also protects CLI/scripts that skip the API layer.

    The self-delete guard needs the acting principal; the last-admin guard
    deliberately does not, so a system script cannot remove the last admin.
    """
    import pytest

    from app.core.errors import BusinessRuleError
    from app.db.session import SessionLocal
    from app.services.auth import AuthService

    with SessionLocal() as session:
        service = AuthService(session)
        admins = [
            account
            for account in service.list_users()
            if account.role == UserRole.ADMIN.value and account.is_active
        ]
        assert len(admins) == 1
        try:
            service.delete_user(user_id=admins[0].id)
        except BusinessRuleError as error:
            assert "last active admin" in str(error)
        else:
            pytest.fail("Deleting the last active admin must be rejected.")


def test_seed_initial_users_is_env_driven_and_idempotent(db, seeded, monkeypatch) -> None:
    from app.db.session import SessionLocal
    from app.models.intelligence import User
    from app.seed import seed_initial_users

    monkeypatch.setenv("AUTH_SEED_INITIAL_USERS", "true")
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_EMAIL", "boss@example.com")
    monkeypatch.setenv("AUTH_BOOTSTRAP_ADMIN_PASSWORD", "boss-password-123")
    monkeypatch.setenv("AUTH_SEED_AI_MANAGER_EMAIL", "ai-boss@example.com")
    monkeypatch.setenv("AUTH_SEED_AI_MANAGER_PASSWORD", "ai-boss-password-123")
    monkeypatch.setenv("AUTH_SEED_ACADEMIC_MANAGER_EMAIL", "ac-boss@example.com")
    monkeypatch.setenv("AUTH_SEED_ACADEMIC_MANAGER_PASSWORD", "ac-boss-password-123")

    with SessionLocal() as session:
        first = seed_initial_users(session)
        assert first["seed_initial_users"] == "ok"
        assert sorted(first["created"]) == ["ac-boss", "ai-boss", "boss"]
        second = seed_initial_users(session)
        assert second["created"] == []
        assert sorted(second["skipped_existing"]) == ["ac-boss", "ai-boss", "boss"]
        users = session.scalars(select(User).where(User.email.in_(["boss@example.com", "ai-boss@example.com"]))).all()
        assert not any(user.must_change_password for user in users)
        ai_boss = next(user for user in users if user.email == "ai-boss@example.com")
        assert ai_boss.role == UserRole.EDITOR.value
        assert ai_boss.username == "ai-boss"
        assert len(ai_boss.category_ids) == 1


# ------------------------------------------------------------------- super admin


def test_admin_overview_requires_admin(rbac_client) -> None:
    client, tokens, _ = rbac_client
    anonymous = client.get("/api/v1/admin/overview")
    assert anonymous.status_code == 401

    manager = client.get("/api/v1/admin/overview", headers=_headers(tokens["ai"]))
    assert manager.status_code == 403

    admin = client.get("/api/v1/admin/overview", headers=_headers(tokens["admin"]))
    assert admin.status_code == 200
    body = admin.json()
    assert any(entry["key"] == UserRole.ADMIN.value for entry in body["users"])
    assert "requests" in body["llm_usage"]


def test_admin_audit_events_and_llm_usage(rbac_client, generated_content_item) -> None:
    client, tokens, _ = rbac_client
    audit = client.get("/api/v1/admin/audit-events", headers=_headers(tokens["admin"]))
    assert audit.status_code == 200
    assert audit.json()["total"] >= 1

    usage = client.get("/api/v1/admin/llm-usage", headers=_headers(tokens["admin"]))
    assert usage.status_code == 200
    assert usage.json()["total"] >= 1

    manager_usage = client.get("/api/v1/admin/llm-usage", headers=_headers(tokens["ai"]))
    assert manager_usage.status_code == 403


# ------------------------------------------------- scoped reads: research/visual


def test_research_progress_and_briefs_are_scoped(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    cycle_id = approved_cycle.cycle.id

    progress = client.get(f"/api/v1/cycles/{cycle_id}/research", headers=_headers(tokens["ai"]))
    assert progress.status_code == 200
    body = progress.json()
    assert body["total_approved"] == 15, "only AI topics are approved within the AI scope"
    assert all(topic["category_slug"] == "ai" for topic in body["topics"])

    academic_view = client.get(f"/api/v1/cycles/{cycle_id}/research", headers=_headers(tokens["academic"]))
    assert academic_view.status_code == 200
    assert academic_view.json()["total_approved"] == 15
    assert all(topic["category_slug"] == "academic" for topic in academic_view.json()["topics"])

    admin_view = client.get(f"/api/v1/cycles/{cycle_id}/research", headers=_headers(tokens["admin"]))
    assert admin_view.json()["total_approved"] == 30

    briefs = client.get(f"/api/v1/cycles/{cycle_id}/research/briefs", headers=_headers(tokens["ai"]))
    assert briefs.status_code == 200
    assert {brief["category_slug"] for brief in briefs.json()} == {"ai"}


def test_topic_research_reads_are_scoped(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    ai_topic = approved_cycle.ai_topics[0]
    academic_topic = approved_cycle.academic_topics[0]

    own = client.get(f"/api/v1/topics/{ai_topic.id}/research-brief", headers=_headers(tokens["ai"]))
    assert own.status_code == 200
    assert own.json()["topic_id"] == str(ai_topic.id)

    foreign = client.get(f"/api/v1/topics/{academic_topic.id}/research-brief", headers=_headers(tokens["ai"]))
    assert foreign.status_code == 403

    foreign_runs = client.get(f"/api/v1/topics/{academic_topic.id}/research-runs", headers=_headers(tokens["ai"]))
    assert foreign_runs.status_code == 403


def test_research_run_sources_are_scoped(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    ai_topic = approved_cycle.ai_topics[0]
    academic_topic = approved_cycle.academic_topics[0]

    from datetime import UTC, datetime

    from app.db.session import SessionLocal
    from app.models.research import ResearchRun, ResearchSource

    with SessionLocal() as session:
        ai_run = ResearchRun(topic_id=ai_topic.id, status="completed", started_at=datetime.now(UTC))
        academic_run = ResearchRun(topic_id=academic_topic.id, status="completed", started_at=datetime.now(UTC))
        session.add_all([ai_run, academic_run])
        session.flush()
        ai_source = ResearchSource(
            research_run_id=ai_run.id, url="https://ai.example.com/1", extraction_status="success"
        )
        academic_source = ResearchSource(
            research_run_id=academic_run.id, url="https://academic.example.com/1", extraction_status="success"
        )
        session.add_all([ai_source, academic_source])
        session.commit()
        ai_run_id, academic_run_id = ai_run.id, academic_run.id
        ai_source_id, academic_source_id = ai_source.id, academic_source.id

    own = client.get(f"/api/v1/research/runs/{ai_run_id}/sources", headers=_headers(tokens["ai"]))
    assert own.status_code == 200

    foreign_run = client.get(f"/api/v1/research/runs/{academic_run_id}/sources", headers=_headers(tokens["ai"]))
    assert foreign_run.status_code == 403

    own_source = client.get(f"/api/v1/research/sources/{ai_source_id}", headers=_headers(tokens["ai"]))
    assert own_source.status_code == 200

    foreign_source = client.get(f"/api/v1/research/sources/{academic_source_id}", headers=_headers(tokens["ai"]))
    assert foreign_source.status_code == 403


def test_visual_briefs_and_assets_are_scoped(rbac_client, generated_content_item) -> None:
    client, tokens, _ = rbac_client
    item = generated_content_item

    # The academic manager cannot even see the AI item's brief surface.
    created = client.post(
        f"/api/v1/content-items/{item.id}/visual-brief",
        json={"actor": "ai-editor"},
        headers=_headers(tokens["ai"]),
    )
    assert created.status_code == 201, created.text
    brief_id = created.json()["id"]

    foreign_list = client.get(f"/api/v1/content-items/{item.id}/visual-briefs", headers=_headers(tokens["academic"]))
    assert foreign_list.status_code == 403

    foreign_brief = client.get(f"/api/v1/visual-briefs/{brief_id}", headers=_headers(tokens["academic"]))
    assert foreign_brief.status_code == 403

    foreign_prompt = client.patch(
        f"/api/v1/visual-briefs/{brief_id}/prompt",
        json={"prompt_text": "متن پرامپت", "actor": "academic-editor"},
        headers=_headers(tokens["academic"]),
    )
    assert foreign_prompt.status_code == 403

    foreign_generate = client.post(
        f"/api/v1/visual-briefs/{brief_id}/generate",
        json={"actor": "academic-editor"},
        headers=_headers(tokens["academic"]),
    )
    assert foreign_generate.status_code == 403

    own_list = client.get(f"/api/v1/content-items/{item.id}/visual-briefs", headers=_headers(tokens["ai"]))
    assert own_list.status_code == 200
    assert [brief["id"] for brief in own_list.json()] == [brief_id]


def test_content_packages_reads_are_scoped(rbac_client, generated_content_item) -> None:
    client, tokens, _ = rbac_client
    cycle_id = generated_content_item.discovery_cycle_id

    ai_packages = client.get(f"/api/v1/cycles/{cycle_id}/content/packages", headers=_headers(tokens["ai"]))
    assert ai_packages.status_code == 200
    package_ids = {package["id"] for package in ai_packages.json()}
    assert str(generated_content_item.content_package_id) in package_ids
    assert all(package["category_slug"] == "ai" for package in ai_packages.json())

    academic_packages = client.get(f"/api/v1/cycles/{cycle_id}/content/packages", headers=_headers(tokens["academic"]))
    assert academic_packages.status_code == 200
    assert academic_packages.json() == []


def test_approval_status_and_selection_reads_are_scoped(rbac_client, approved_cycle) -> None:
    client, tokens, _ = rbac_client
    cycle_id = approved_cycle.cycle.id

    status = client.get(f"/api/v1/cycles/{cycle_id}/approvals", headers=_headers(tokens["ai"]))
    assert status.status_code == 200
    body = status.json()
    # Platform quota targets stay visible, but a scoped manager only sees
    # counts and approvals for their own category (foreign slugs read zero).
    assert body["approved"]["academic"] == 0
    assert body["approved"]["ai"] == 15
    assert body["pending"]["academic"] == 0
    assert {approval["category_slug"] for approval in body["approvals"]} == {"ai"}

    selection = client.get(f"/api/v1/cycles/{cycle_id}/selections/reels", headers=_headers(tokens["ai"]))
    assert selection.status_code == 200
    assert {topic["category_slug"] for topic in selection.json()["topics"]} == {"ai"}


# ------------------------------------------------------------ misc guard coverage


def test_course_mutations_require_editor(rbac_client) -> None:
    client, tokens, _ = rbac_client

    viewer = client.post(
        "/api/v1/auth/users",
        json={
            "username": "course.viewer",
            "email": "course.viewer@example.com",
            "password": "viewer-password-123",
            "role": "viewer",
        },
        headers=_headers(tokens["admin"]),
    )
    assert viewer.status_code == 201
    viewer_token = _login(client, "course.viewer@example.com", "viewer-password-123")

    denied = client.post(
        "/api/v1/courses",
        json={
            "department": "هوش مصنوعی",
            "title": "درس آزمایشی",
            "description": "توضیح",
            "course_type": "lesson",
        },
        headers=_headers(viewer_token),
    )
    assert denied.status_code == 403

    allowed = client.post(
        "/api/v1/courses",
        json={
            "department": "هوش مصنوعی",
            "title": "درس آزمایشی",
            "description": "توضیح",
            "course_type": "lesson",
        },
        headers=_headers(tokens["ai"]),
    )
    assert allowed.status_code == 201, allowed.text


def test_runtime_limits_update_requires_admin(rbac_client) -> None:
    client, tokens, _ = rbac_client

    denied = client.put(
        "/api/v1/writer-config/limits",
        json={"content_processes": 3},
        headers=_headers(tokens["ai"]),
    )
    assert denied.status_code == 403

    allowed = client.put(
        "/api/v1/writer-config/limits",
        json={"content_processes": 3},
        headers=_headers(tokens["admin"]),
    )
    assert allowed.status_code == 200, allowed.text
    assert "bounds" in allowed.json()

    # Phase 9: unknown keys are rejected (422) instead of silently ignored.
    unknown = client.put(
        "/api/v1/writer-config/limits",
        json={"llm_max_attempts": 5},
        headers=_headers(tokens["admin"]),
    )
    assert unknown.status_code == 422


def test_cycle_sources_are_scoped(rbac_client, seeded) -> None:
    client, tokens, category_ids = rbac_client
    from app.db.session import SessionLocal
    from app.models.discovery import DiscoveryCycle

    with SessionLocal() as session:
        cycle = DiscoveryCycle(
            status="pending",
            target_ai_count=5,
            target_academic_count=5,
            extra_metadata={"fixture": True},
        )
        session.add(cycle)
        session.commit()
        cycle_id = cycle.id

    foreign_add = client.post(
        f"/api/v1/cycles/{cycle_id}/sources",
        json={"category_id": str(category_ids["academic"]), "text": "منبع آکادمیک"},
        headers=_headers(tokens["ai"]),
    )
    assert foreign_add.status_code == 403

    own_add = client.post(
        f"/api/v1/cycles/{cycle_id}/sources",
        json={"category_id": str(category_ids["ai"]), "text": "منبع هوش مصنوعی", "title": "منبع دستی"},
        headers=_headers(tokens["ai"]),
    )
    assert own_add.status_code == 201, own_add.text
    assert [item["category_id"] for item in own_add.json()["items"]] == [str(category_ids["ai"])]

    listing = client.get(f"/api/v1/cycles/{cycle_id}/sources", headers=_headers(tokens["ai"]))
    assert listing.status_code == 200
    assert all(item["category_id"] == str(category_ids["ai"]) for item in listing.json()["items"])

    admin_listing = client.get(f"/api/v1/cycles/{cycle_id}/sources", headers=_headers(tokens["admin"]))
    assert admin_listing.json()["total"] == listing.json()["total"]
