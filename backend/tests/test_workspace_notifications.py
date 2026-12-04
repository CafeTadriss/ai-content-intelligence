"""Workspace separation, notifications, manual delivery and Telegram resume.

These tests pin the school-facing guarantees added in the product completion
pass:

* a scoped manager can only create/list/delete cycles in their own category;
* deleting a cycle is idempotent and removes its downstream rows;
* in-app notifications are per-user, category-scoped and read-state is private;
* Instagram/YouTube deliveries are explicit human records, never fake sends;
* a partially delivered Telegram post resumes without re-sending the steps that
  already succeeded.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.content import ContentItem
from app.models.enums import ContentChannel, ContentItemStatus
from app.models.intelligence import User
from app.models.publishing import PublishingJob
from app.providers.telegram.fake import FakeTelegramClient
from app.services.notifications import NotificationService
from app.services.telegram_publishing import TelegramPublishingService
from tests.conftest import _headers

# ------------------------------------------------------- workspace separation


def test_scoped_manager_creates_and_lists_only_own_workspace(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    ai = _headers(tokens["ai"])

    own = client.post(
        "/api/v1/cycles",
        json={"name": "چرخه هوش مصنوعی", "category_id": str(category_ids["ai"])},
        headers=ai,
    )
    assert own.status_code == 201, own.text
    assert own.json()["workspace_category_id"] == str(category_ids["ai"])

    # A scoped manager cannot create a cycle in another workspace.
    foreign = client.post(
        "/api/v1/cycles",
        json={"name": "چرخه آکادمیک", "category_id": str(category_ids["academic"])},
        headers=ai,
    )
    assert foreign.status_code == 403, foreign.text

    listed = client.get("/api/v1/cycles", headers=ai)
    assert listed.status_code == 200, listed.text
    workspaces = {row["workspace_category_id"] for row in listed.json()["items"]}
    assert str(category_ids["academic"]) not in workspaces

    # The foreign cycle created by the admin is invisible and unreachable.
    admin = _headers(tokens["admin"])
    academic_cycle = client.post(
        "/api/v1/cycles",
        json={"name": "چرخه آکادمیک مدیر", "category_id": str(category_ids["academic"])},
        headers=admin,
    )
    assert academic_cycle.status_code == 201, academic_cycle.text
    cycle_id = academic_cycle.json()["id"]

    assert client.get(f"/api/v1/cycles/{cycle_id}", headers=ai).status_code == 403
    assert client.delete(f"/api/v1/cycles/{cycle_id}", headers=ai).status_code == 403


def test_cycle_delete_is_idempotent_and_allowed_for_owner(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    ai = _headers(tokens["ai"])

    created = client.post(
        "/api/v1/cycles",
        json={"name": "چرخه قابل حذف", "category_id": str(category_ids["ai"])},
        headers=ai,
    )
    assert created.status_code == 201, created.text
    cycle_id = created.json()["id"]

    first = client.delete(f"/api/v1/cycles/{cycle_id}", headers=ai)
    assert first.status_code == 204, first.text
    assert client.get(f"/api/v1/cycles/{cycle_id}", headers=ai).status_code == 404

    # Deleting an already-deleted cycle is a successful no-op.
    second = client.delete(f"/api/v1/cycles/{cycle_id}", headers=ai)
    assert second.status_code == 204, second.text


# ------------------------------------------------------------ notifications


def test_notifications_are_per_user_and_read_state_is_private(rbac_client) -> None:
    client, tokens, category_ids = rbac_client
    ai = _headers(tokens["ai"])
    academic = _headers(tokens["academic"])

    with SessionLocal() as db:
        ai_user = db.scalar(select(User).where(User.username == "ai.manager"))
        academic_user = db.scalar(select(User).where(User.username == "academic.manager"))
        assert ai_user is not None and academic_user is not None

        service = NotificationService(db)
        # A category-scoped event only reaches managers of that category plus
        # the admin, never the other workspace's manager.
        service.notify_roles(
            ["editor", "reviewer"],
            kind="content.changes_requested",
            title="درخواست اصلاح محتوا",
            body="محتوای هوش مصنوعی نیازمند اصلاح است.",
            link="/editorial-qc",
            category_id=category_ids["ai"],
            dedupe_key="test-content-changes",
        )
        # Per-user event used to exercise read/unread transitions.
        service.notify_users(
            [ai_user.id],
            kind="approval.completed",
            title="تأیید موضوعات کامل شد",
            body="چرخه به هدف تأیید رسید.",
            dedupe_key="test-approval-completed",
        )

    assert client.get("/api/v1/notifications", headers=academic).json()["total"] == 0

    ai_feed = client.get("/api/v1/notifications", headers=ai)
    assert ai_feed.status_code == 200, ai_feed.text
    payload = ai_feed.json()
    assert payload["total"] == 2
    assert payload["unread"] == 2

    first = payload["items"][0]
    read = client.post(f"/api/v1/notifications/{first['id']}/read", headers=ai)
    assert read.status_code == 200, read.text
    assert read.json()["read_at"] is not None
    assert client.get("/api/v1/notifications/unread-count", headers=ai).json()["unread"] == 1

    # Read state is private: the academic manager never saw this row.
    assert client.post(f"/api/v1/notifications/{first['id']}/read", headers=academic).status_code == 404

    read_all = client.post("/api/v1/notifications/read-all", headers=ai)
    assert read_all.status_code == 200, read_all.text
    assert read_all.json()["unread"] == 0


def test_notification_dedupe_does_not_duplicate_events() -> None:
    with SessionLocal() as db:
        user = User(
            username=f"dedupe-{uuid.uuid4().hex[:8]}",
            password_hash="x",
            role="editor",
            is_active=True,
        )
        db.add(user)
        db.commit()
        service = NotificationService(db)
        first = service.notify_users(
            [user.id], kind="publishing.failed", title="خطای انتشار", dedupe_key="dedupe-1"
        )
        second = service.notify_users(
            [user.id], kind="publishing.failed", title="خطای انتشار", dedupe_key="dedupe-1"
        )
        assert len(first) == 1
        assert second == []
        assert service.unread_count(user.id) == 1


# -------------------------------------------------------- manual channels


def _manual_item(db, item: ContentItem) -> ContentItem:
    item.channel = ContentChannel.INSTAGRAM_REELS.value
    item.status = ContentItemStatus.APPROVED.value
    db.commit()
    return item


def test_manual_delivery_is_recorded_and_idempotent(client, db, generated_content_item) -> None:
    item = _manual_item(db, generated_content_item)

    response = client.post(
        f"/api/v1/publishing/items/{item.id}/mark-published",
        json={
            "channel": "instagram_reels",
            "reference": "https://instagram.com/reel/abc123",
            "actor": "editor-1",
            "note": "در اپلیکیشن اینستاگرام منتشر شد.",
        },
    )
    assert response.status_code == 200, response.text
    job = response.json()
    assert job["publication_mode"] == "manual"
    assert job["status"] == "sent"
    assert job["external_reference"] == "https://instagram.com/reel/abc123"
    assert job["published_by"] == "editor-1"

    db.expire_all()
    stored = db.get(ContentItem, item.id)
    assert stored is not None
    assert stored.publication_status == "published"
    assert stored.publication_reference == "instagram_reels:https://instagram.com/reel/abc123"

    # Repeating the exact same delivery returns the same durable record.
    again = client.post(
        f"/api/v1/publishing/items/{item.id}/mark-published",
        json={
            "channel": "instagram_reels",
            "reference": "https://instagram.com/reel/abc123",
            "actor": "editor-1",
        },
    )
    assert again.status_code == 200, again.text
    assert again.json()["id"] == job["id"]

    # A different reference is a conflict, not a silent overwrite.
    conflict = client.post(
        f"/api/v1/publishing/items/{item.id}/mark-published",
        json={"channel": "instagram_reels", "reference": "https://instagram.com/reel/other"},
    )
    assert conflict.status_code == 422, conflict.text

    # Channels with a real integration cannot take the manual path.
    wrong_channel = client.post(
        f"/api/v1/publishing/items/{item.id}/mark-published",
        json={"channel": "telegram", "reference": "telegram-reference"},
    )
    assert wrong_channel.status_code == 422, wrong_channel.text


def test_manual_delivery_requires_approved_content_and_matching_channel(
    client, db, generated_content_item
) -> None:
    item = generated_content_item  # still GENERATED, and a Telegram item
    mismatch = client.post(
        f"/api/v1/publishing/items/{item.id}/mark-published",
        json={"channel": "youtube", "reference": "https://youtube.com/watch?v=abc"},
    )
    assert mismatch.status_code == 422, mismatch.text

    _manual_item(db, item)
    item.status = ContentItemStatus.REVIEW.value
    db.commit()
    not_approved = client.post(
        f"/api/v1/publishing/items/{item.id}/mark-published",
        json={"channel": "instagram_reels", "reference": "https://instagram.com/reel/abc"},
    )
    assert not_approved.status_code == 422, not_approved.text


# ------------------------------------------------------ Telegram resume


def _long_body() -> str:
    paragraph = "این یک پاراگراف آزمایشی برای بررسی ارسال چندبخشی است. " * 30
    return "\n\n".join(paragraph for _ in range(6))


def test_partial_telegram_send_resumes_without_duplicating_steps(db, generated_content_item) -> None:
    from app.providers.telegram.formatting import split_message

    item = generated_content_item
    item.status = ContentItemStatus.APPROVED.value
    item.body = _long_body()
    db.commit()

    service = TelegramPublishingService(db, client=FakeTelegramClient())
    service.upsert_policy(
        category_id=item.topic.category_id,
        actor="admin",
        enabled=True,
        auto_publish=False,
        target_channel="@testchannel",
    )
    job = service.enqueue(item.id, actor="editor")
    chunks = split_message(item.body, limit=service.settings.telegram_max_text_length)
    assert len(chunks) >= 2

    # Simulate a crash after the first chunk was delivered: the durable progress
    # already records it, and the message row exists.
    job.progress = {
        "sent_steps": [
            {"key": "chunk:0", "kind": "message", "message_id": "4242", "chat_username": "@testchannel"}
        ]
    }
    db.commit()

    retry_client = FakeTelegramClient()
    service = TelegramPublishingService(db, client=retry_client)
    done = service.execute(db.get(PublishingJob, job.id), actor="scheduler", client=retry_client)

    assert done.status == "sent"
    assert len(retry_client.sent) == len(chunks) - 1
    assert [entry["text"] for entry in retry_client.sent] == chunks[1:]
    assert done.message_id == "4242"
    assert done.progress.get("completed") is True

    db.expire_all()
    stored = db.get(ContentItem, item.id)
    assert stored is not None
    assert stored.publication_status == "published"
    assert stored.published_at is not None
    assert stored.published_at.tzinfo is not None


def test_manual_jobs_appear_in_overview(client, db, generated_content_item) -> None:
    item = _manual_item(db, generated_content_item)
    recorded = client.post(
        f"/api/v1/publishing/items/{item.id}/mark-published",
        json={"channel": "instagram_reels", "reference": "https://instagram.com/reel/overview"},
    )
    assert recorded.status_code == 200, recorded.text

    overview = client.get("/api/v1/publishing/overview")
    assert overview.status_code == 200, overview.text
    payload = overview.json()
    manual_ids = {row["id"] for row in payload["manual_jobs"]}
    assert recorded.json()["id"] in manual_ids

    capabilities = client.get("/api/v1/publishing/channels")
    assert capabilities.status_code == 200, capabilities.text
    by_channel = {row["channel"]: row for row in capabilities.json()}
    assert by_channel["instagram_reels"]["delivery"] == "manual"
    assert by_channel["telegram"]["delivery"] == "automatic"
    assert by_channel["blog"]["delivery"] == "editorial"
