"""Phase 6: Telegram publishing — policy engine, outbox, execution, API.

All sends go through :class:`FakeTelegramClient` (no network). The outbox is
idempotent, only APPROVED content is ever queued, and every failure path keeps
an explainable attempt record.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.errors import BusinessRuleError
from app.models.content import ContentItem
from app.models.enums import ContentChannel, ContentItemStatus, TopicStatus, WorkflowStatus
from app.models.intelligence import ImageProviderConfig
from app.models.publishing import PublishingJob, TelegramMessage
from app.models.workflow import WorkflowRun
from app.providers.llm.mock import MockLLMProvider
from app.providers.telegram.fake import FakeTelegramClient
from app.providers.telegram.formatting import split_for_caption, split_message
from app.repositories.research import ResearchRepository
from app.services.content import ContentGenerationService, ContentTask
from app.services.telegram_publishing import TelegramPublishingService
from tests.conftest import _headers

# ------------------------------------------------------------------ fixtures


@pytest.fixture()
def approved_telegram_item(db, generated_content_item):
    """The generated TELEGRAM item, approved the way production review does."""

    item = generated_content_item
    item.status = ContentItemStatus.APPROVED.value
    db.commit()
    return item


@pytest.fixture()
def fake_telegram(monkeypatch):
    """Patch the client factory used by API-built services and the worker."""

    fake = FakeTelegramClient()
    monkeypatch.setattr(
        "app.services.telegram_publishing.build_telegram_client",
        lambda settings=None: fake,
    )
    return fake


@pytest.fixture()
def telegram_service(db, fake_telegram):
    return TelegramPublishingService(db, client=fake_telegram)


@pytest.fixture()
def policy(telegram_service, approved_telegram_item):
    """A per-category policy with an explicit target channel."""

    return telegram_service.upsert_policy(
        category_id=approved_telegram_item.topic.category_id,
        actor="admin",
        enabled=True,
        auto_publish=False,
        target_channel="@testchannel",
    )


# ---------------------------------------------------------------- formatting


def test_split_message_respects_4096_limit() -> None:
    text = "\n\n".join(f"پاراگراف {index} " + "متن نمونه برای کافه‌تدریس. " * 30 for index in range(30))
    chunks = split_message(text)
    assert len(chunks) >= 3
    assert all(len(chunk) <= 4096 for chunk in chunks)
    assert all(chunk.strip() for chunk in chunks)


def test_split_message_short_text_is_single_chunk() -> None:
    assert split_message("سلام دنیا") == ["سلام دنیا"]
    assert split_message("   ") == []


def test_split_for_caption_limit_and_remainder() -> None:
    paragraph = "کلمه " * 100  # 500 characters
    text = "\n\n".join([paragraph, paragraph, paragraph])
    caption, remainder = split_for_caption(text)
    assert len(caption) <= 1024
    assert caption
    assert remainder, "the overflow must be sent as follow-up messages"
    assert all(len(chunk) <= 4096 for chunk in remainder)


def test_split_for_caption_single_oversized_paragraph() -> None:
    text = "حرف" * 900  # 1800 characters, no paragraph break
    caption, remainder = split_for_caption(text)
    assert len(caption) <= 1024 and caption.endswith("…")
    assert remainder


# ------------------------------------------------------- enqueue eligibility


def test_enqueue_requires_approved(telegram_service, generated_content_item) -> None:
    with pytest.raises(BusinessRuleError) as excinfo:
        telegram_service.enqueue(generated_content_item.id, actor="editor")
    assert "approved" in str(excinfo.value).lower()


def test_enqueue_requires_telegram_channel(telegram_service, approved_telegram_item) -> None:
    from tests.test_phase5_blog import _make_approved_blog_item

    db = telegram_service.db
    topic = approved_telegram_item.topic
    blog_item = _make_approved_blog_item(db, topic, approved_telegram_item.discovery_cycle_id)
    with pytest.raises(BusinessRuleError) as excinfo:
        telegram_service.enqueue(blog_item.id, actor="editor")
    assert "telegram" in str(excinfo.value).lower()


def test_enqueue_requires_target(telegram_service, approved_telegram_item) -> None:
    from app.core.config import Settings

    plain = Settings(telegram_channel_username=None)
    service = TelegramPublishingService(
        telegram_service.db, client=telegram_service.client, settings=plain
    )
    with pytest.raises(BusinessRuleError) as excinfo:
        service.enqueue(approved_telegram_item.id, actor="editor")
    assert "channel" in str(excinfo.value).lower()


def test_enqueue_disabled_policy_refused(telegram_service, approved_telegram_item, policy) -> None:
    telegram_service.upsert_policy(
        category_id=policy.category_id,
        actor="admin",
        enabled=False,
        auto_publish=False,
        target_channel="@testchannel",
    )
    with pytest.raises(BusinessRuleError) as excinfo:
        telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    assert "disabled" in str(excinfo.value).lower()


def test_enqueue_is_idempotent(telegram_service, approved_telegram_item, policy) -> None:
    first = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    second = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    assert first.id == second.id
    assert second.status == "pending"
    assert second.attempts == 0


def test_enqueue_rejects_past_schedule(telegram_service, approved_telegram_item, policy) -> None:
    with pytest.raises(BusinessRuleError):
        telegram_service.enqueue(
            approved_telegram_item.id,
            actor="editor",
            scheduled_at=datetime.now(UTC) - timedelta(minutes=5),
        )


def test_enqueue_rejects_already_published(telegram_service, approved_telegram_item, policy) -> None:
    job = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    telegram_service.send_now(job.id, actor="reviewer")
    with pytest.raises(BusinessRuleError) as excinfo:
        telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    assert "already" in str(excinfo.value).lower()


# ------------------------------------------------------------------ sending


def test_send_captures_message_and_marks_item_published(
    telegram_service, approved_telegram_item, policy, fake_telegram
) -> None:
    job = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    sent = telegram_service.send_now(job.id, actor="reviewer")

    assert sent.status == "sent"
    assert sent.message_id is not None
    assert sent.sent_at is not None
    assert len(fake_telegram.sent) == 1
    assert fake_telegram.sent[0]["chat"] == "@testchannel"

    item = approved_telegram_item
    telegram_service.db.refresh(item)
    assert item.publication_status == "published"
    assert item.published_at is not None
    assert item.publication_reference.startswith("telegram:@testchannel:")

    messages = telegram_service.messages_for(job.id)
    assert len(messages) == 1
    assert messages[0].message_id == sent.message_id
    attempts = telegram_service.attempts_for(job.id)
    assert attempts[0].status == "success"


def test_execute_without_token_fails_cleanly(
    telegram_service, approved_telegram_item, policy, monkeypatch
) -> None:
    monkeypatch.setattr("app.services.telegram_publishing.build_telegram_client", lambda settings=None: None)
    service = TelegramPublishingService(telegram_service.db, client=None)
    job = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    with pytest.raises(BusinessRuleError) as excinfo:
        service.execute(telegram_service.get_job(job.id), actor="reviewer")
    assert "token" in str(excinfo.value).lower()
    # Misconfiguration is not an attempt: the job stays untouched and queueable.
    recorded = telegram_service.get_job(job.id)
    assert recorded.status == "pending"
    assert recorded.attempts == 0


def test_photo_post_uses_selected_asset(
    telegram_service, approved_telegram_item, policy, fake_telegram, db
) -> None:
    db.add(
        ImageProviderConfig(
            name="mock-provider",
            provider_type="mock",
            base_url="unused",
            model_name="unused",
            api_key_env_var="UNUSED_KEY",
            is_active=True,
        )
    )
    db.commit()

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        brief = client.post(
            f"/api/v1/content-items/{approved_telegram_item.id}/visual-brief", json={"actor": "e"}
        ).json()
        client.post(
            f"/api/v1/visual-briefs/{brief['id']}/approve-prompt",
            json={"approved_prompt": brief["prompt_text"], "approver": "r"},
        )
        generated = client.post(f"/api/v1/visual-briefs/{brief['id']}/generate", json={"actor": "r"})
        assert generated.status_code == 201, generated.text
        asset = generated.json()
        selected = client.post(f"/api/v1/assets/{asset['id']}/select", json={"actor": "e"})
        assert selected.status_code == 200, selected.text

    job = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    assert job.payload["kind"] == "photo"
    sent = telegram_service.send_now(job.id, actor="reviewer")
    assert sent.status == "sent"
    photo_sends = [entry for entry in fake_telegram.sent if entry["kind"] == "photo"]
    assert len(photo_sends) == 1
    assert photo_sends[0]["size_bytes"] > 0
    kinds = [message.kind for message in telegram_service.messages_for(job.id)]
    assert kinds[0] == "photo"


def test_long_body_is_split_into_chunks(
    telegram_service, approved_telegram_item, policy, fake_telegram
) -> None:
    item = approved_telegram_item
    item.body = "\n\n".join(f"پاراگراف {index} " + "متن نمونه. " * 60 for index in range(40))
    telegram_service.db.commit()

    job = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    assert job.payload["kind"] == "message"
    assert len(job.payload["chunks"]) >= 2
    telegram_service.send_now(job.id, actor="reviewer")
    assert len(fake_telegram.sent) == len(job.payload["chunks"])
    assert len(telegram_service.messages_for(job.id)) == len(job.payload["chunks"])


# ------------------------------------------------------------ retry / cancel


def test_rate_limit_schedules_exact_retry(
    telegram_service, approved_telegram_item, policy, fake_telegram
) -> None:
    fake_telegram.rate_limit_times = 1
    fake_telegram.retry_after = 7
    job = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    after_fail = telegram_service.execute(telegram_service.get_job(job.id), actor="scheduler")
    assert after_fail.status == "pending"
    assert after_fail.attempts == 1
    assert after_fail.next_attempt_at is not None
    delay = after_fail.next_attempt_at - datetime.now(UTC)
    assert timedelta(0) < delay <= timedelta(seconds=8)

    attempts = telegram_service.attempts_for(job.id)
    assert attempts[0].status == "failed"
    assert attempts[0].error_code == "telegram_rate_limited"
    assert attempts[0].http_status == 429

    fake_telegram.rate_limit_times = 0
    sent = telegram_service.execute(telegram_service.get_job(job.id), actor="scheduler")
    assert sent.status == "sent"
    assert sent.attempts == 2


def test_generic_failures_backoff_then_terminal(
    telegram_service, approved_telegram_item, policy, fake_telegram
) -> None:
    fake_telegram.fail_always = True
    job = telegram_service.enqueue(approved_telegram_item.id, actor="editor")

    first = telegram_service.execute(telegram_service.get_job(job.id), actor="scheduler")
    assert first.status == "pending"
    first_delay = first.next_attempt_at - datetime.now(UTC)
    assert timedelta(seconds=3) < first_delay < timedelta(seconds=8)

    second = telegram_service.execute(telegram_service.get_job(job.id), actor="scheduler")
    assert second.status == "pending"

    third = telegram_service.execute(telegram_service.get_job(job.id), actor="scheduler")
    assert third.status == "failed"
    assert third.next_attempt_at is None
    assert third.attempts == third.max_attempts
    assert len(telegram_service.attempts_for(job.id)) == 3


def test_manual_retry_resets_job(
    telegram_service, approved_telegram_item, policy, fake_telegram
) -> None:
    fake_telegram.fail_always = True
    job = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    for _ in range(3):
        telegram_service.execute(telegram_service.get_job(job.id), actor="scheduler")
    assert telegram_service.get_job(job.id).status == "failed"

    retried = telegram_service.retry(job.id, actor="editor")
    assert retried.status == "pending"
    assert retried.attempts == 0

    fake_telegram.fail_always = False
    sent = telegram_service.execute(telegram_service.get_job(job.id), actor="scheduler")
    assert sent.status == "sent"


def test_cancel_lifecycle(telegram_service, approved_telegram_item, policy) -> None:
    job = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    cancelled = telegram_service.cancel(job.id, actor="editor", reason="تغییر برنامه")
    assert cancelled.status == "cancelled"

    # A cancelled job can still be sent explicitly (final approval stands).
    sent = telegram_service.send_now(job.id, actor="reviewer")
    assert sent.status == "sent"
    with pytest.raises(BusinessRuleError):
        telegram_service.cancel(job.id, actor="editor")


# -------------------------------------------------------------- scheduling


def test_scheduled_job_publishes_when_due(
    telegram_service, approved_telegram_item, policy, fake_telegram
) -> None:
    job = telegram_service.enqueue(
        approved_telegram_item.id,
        actor="editor",
        scheduled_at=datetime.now(UTC) + timedelta(hours=1),
    )
    assert job.status == "scheduled"

    # Not due yet: nothing processed even when a worker ticks.
    assert telegram_service.process_due(now=datetime.now(UTC) + timedelta(minutes=5), limit=5) == []
    assert telegram_service.get_job(job.id).status == "scheduled"

    processed = telegram_service.process_due(now=datetime.now(UTC) + timedelta(hours=2), limit=5)
    assert str(job.id) in processed
    assert telegram_service.get_job(job.id).status == "sent"


def test_process_due_without_token_leaves_jobs_queued(
    telegram_service, approved_telegram_item, policy, monkeypatch
) -> None:
    monkeypatch.setattr("app.services.telegram_publishing.build_telegram_client", lambda settings=None: None)
    service = TelegramPublishingService(telegram_service.db, client=None)
    job = telegram_service.enqueue(approved_telegram_item.id, actor="editor")
    assert service.process_due(limit=5) == []
    assert telegram_service.get_job(job.id).status == "pending"


# ------------------------------------------------------- policy / auto-queue


def test_auto_publish_policy_matrix(
    rbac_client, generated_content_item, fake_telegram, db
) -> None:
    client, tokens, _ = rbac_client
    item = generated_content_item
    category_id = item.topic.category_id

    # Default (no policy): approving never queues a job.
    review = client.post(
        f"/api/v1/content/items/{item.id}/review",
        json={"reviewer_id": "reviewer-1", "decision": "approved"},
        headers=_headers(tokens["admin"]),
    )
    assert review.status_code == 200, review.text
    jobs = client.get("/api/v1/publishing/jobs", headers=_headers(tokens["admin"]))
    assert jobs.status_code == 200
    assert jobs.json()["total"] == 0

    # auto_publish=True: the next approval queues automatically.
    client.put(
        f"/api/v1/publishing/policies/{category_id}",
        json={"enabled": True, "auto_publish": True, "target_channel": "@testchannel", "actor": "admin"},
        headers=_headers(tokens["admin"]),
    )
    second = _second_telegram_item(db, item)
    second.status = ContentItemStatus.APPROVED.value
    db.commit()
    queued = TelegramPublishingService(db, client=fake_telegram).auto_enqueue(second.id, actor="reviewer-1")
    assert queued is not None
    assert queued.status == "pending"

    # The review hook produces the same result through the API (fresh item).
    third = _second_telegram_item(db, item)
    # Mock topics share one template; make this piece genuinely distinct so the
    # duplicate gate (same channel, similar title) does not forbid approval.
    third.title = "کارگاه یادگیری ماشین برای معلمان ریاضی"
    third.body = (third.body or "") + "\n\n" + ("مثال کاربردی کاملاً متفاوت برای آزمون تمایز. " * 25)
    db.commit()
    review3 = client.post(
        f"/api/v1/content/items/{third.id}/review",
        json={
            "reviewer_id": "reviewer-1",
            "decision": "approved",
            # Mock topics share their template, so the duplicate gate asks for
            # an explicit distinctness note — exactly the production behavior.
            "distinctness_note": "این نسخه زاویه و مثال‌های متفاوتی برای تست دارد.",
        },
        headers=_headers(tokens["admin"]),
    )
    assert review3.status_code == 200, review3.text
    jobs = client.get("/api/v1/publishing/jobs", headers=_headers(tokens["admin"]))
    assert jobs.json()["total"] == 2, "the review approval must have queued the third item"
    queued_items = {row["content_item_id"] for row in jobs.json()["items"]}
    assert str(third.id) in queued_items

    # enabled=False: queueing is refused for the category.
    client.put(
        f"/api/v1/publishing/policies/{category_id}",
        json={"enabled": False, "auto_publish": True, "target_channel": "@testchannel", "actor": "admin"},
        headers=_headers(tokens["admin"]),
    )
    assert TelegramPublishingService(db, client=fake_telegram).auto_enqueue(second.id) is None
    direct = client.post(
        f"/api/v1/publishing/items/{second.id}/enqueue",
        json={"actor": "editor"},
        headers=_headers(tokens["admin"]),
    )
    assert direct.status_code == 422
    assert "disabled" in direct.json()["error"]["message"].lower()


def _second_telegram_item(db, first_item):
    """Generate one more TELEGRAM item in the same cycle (workflow-safe).

    Picks an approved topic that has no telegram item yet, so repeated calls
    produce genuinely new items.
    """

    from app.models.discovery import Topic

    db.execute(
        update(WorkflowRun)
        .where(
            WorkflowRun.workflow_type == "content_generation",
            WorkflowRun.discovery_cycle_id == first_item.discovery_cycle_id,
            WorkflowRun.status.in_(["pending", "running"]),
        )
        .values(status=WorkflowStatus.COMPLETED.value, completed_at=datetime.now(UTC))
    )
    workflow = WorkflowRun(
        workflow_type="content_generation",
        discovery_cycle_id=first_item.discovery_cycle_id,
        status=WorkflowStatus.RUNNING.value,
        progress=0,
        extra_metadata={"fixture": True},
    )
    db.add(workflow)
    db.commit()
    used = set(
        db.scalars(
            select(ContentItem.topic_id).where(
                ContentItem.discovery_cycle_id == first_item.discovery_cycle_id,
                ContentItem.channel == ContentChannel.TELEGRAM.value,
            )
        )
    )
    topic = db.scalar(
        select(Topic)
        .where(
            Topic.discovery_cycle_id == first_item.discovery_cycle_id,
            Topic.category_id == first_item.topic.category_id,
            Topic.status == TopicStatus.APPROVED.value,
            Topic.id.not_in(used) if used else True,
        )
        .order_by(Topic.title)
    )
    assert topic is not None
    brief = ResearchRepository(db).latest_brief_for_topic(topic.id)
    assert brief is not None
    result = ContentGenerationService(db, llm_provider=MockLLMProvider()).generate_task(
        first_item.discovery_cycle_id,
        ContentTask(topic=topic, channel=ContentChannel.TELEGRAM, brief=brief),
        workflow=workflow,
    )
    db.expire_all()
    return db.get(ContentItem, result.item_id)


def test_policy_matrix_api_defaults_and_upsert(rbac_client) -> None:
    client, tokens, category_ids = rbac_client

    listing = client.get("/api/v1/publishing/policies", headers=_headers(tokens["admin"]))
    assert listing.status_code == 200
    rows = {row["category_slug"]: row for row in listing.json()}
    assert set(rows) >= {"ai", "academic"}
    assert rows["ai"]["configured"] is False
    assert rows["ai"]["enabled"] is True
    assert rows["ai"]["auto_publish"] is False

    updated = client.put(
        f"/api/v1/publishing/policies/{category_ids['ai']}",
        json={"enabled": True, "auto_publish": True, "target_channel": "@ai_channel", "actor": "admin"},
        headers=_headers(tokens["admin"]),
    )
    assert updated.status_code == 200
    assert updated.json()["configured"] is True
    assert updated.json()["target_channel"] == "@ai_channel"

    again = client.get("/api/v1/publishing/policies", headers=_headers(tokens["admin"]))
    ai_row = next(row for row in again.json() if row["category_slug"] == "ai")
    assert ai_row["auto_publish"] is True

    # A scoped manager may only manage their own category policy.
    foreign = client.put(
        f"/api/v1/publishing/policies/{category_ids['ai']}",
        json={"enabled": False, "actor": "academic"},
        headers=_headers(tokens["academic"]),
    )
    assert foreign.status_code == 403


# ----------------------------------------------------------------- preview


def test_preview_endpoint(rbac_client, approved_telegram_item, fake_telegram, policy) -> None:
    client, tokens, _ = rbac_client
    preview = client.get(
        f"/api/v1/publishing/items/{approved_telegram_item.id}/preview",
        headers=_headers(tokens["admin"]),
    )
    assert preview.status_code == 200
    body = preview.json()
    assert body["eligible"] is True
    assert body["policy"]["target_channel"] == "@testchannel"
    assert body["character_count"] > 0
    assert body["kind"] in {"message", "photo"}

    # A published item previews as ineligible with a reason.
    job_id = client.post(
        f"/api/v1/publishing/items/{approved_telegram_item.id}/enqueue",
        json={"actor": "editor"},
        headers=_headers(tokens["admin"]),
    ).json()["id"]
    sent = client.post(
        f"/api/v1/publishing/jobs/{job_id}/send-now",
        json={"actor": "reviewer-1"},
        headers=_headers(tokens["admin"]),
    )
    assert sent.status_code == 200
    after = client.get(
        f"/api/v1/publishing/items/{approved_telegram_item.id}/preview",
        headers=_headers(tokens["admin"]),
    )
    assert after.status_code == 200
    assert after.json()["eligible"] is False
    assert "already" in after.json()["reason"].lower()


# --------------------------------------------------------------------- jobs


def test_job_detail_attempts_and_messages(
    rbac_client, approved_telegram_item, policy, fake_telegram
) -> None:
    client, tokens, _ = rbac_client
    job_id = client.post(
        f"/api/v1/publishing/items/{approved_telegram_item.id}/enqueue",
        json={"actor": "editor"},
        headers=_headers(tokens["admin"]),
    ).json()["id"]

    detail = client.get(f"/api/v1/publishing/jobs/{job_id}", headers=_headers(tokens["admin"]))
    assert detail.status_code == 200
    assert detail.json()["status"] == "pending"
    assert detail.json()["payload"]["kind"] in {"message", "photo"}

    sent = client.post(
        f"/api/v1/publishing/jobs/{job_id}/send-now",
        json={"actor": "reviewer-1"},
        headers=_headers(tokens["admin"]),
    )
    assert sent.status_code == 200
    body = sent.json()
    assert body["status"] == "sent"
    assert body["message_id"]
    assert body["attempts_log"][0]["status"] == "success"
    assert body["messages"], "the captured telegram message ids are returned"

    history = client.get("/api/v1/publishing/jobs", headers=_headers(tokens["admin"]))
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["status"] == "sent"


def test_job_cancel_and_retry_via_api(
    rbac_client, approved_telegram_item, policy, fake_telegram
) -> None:
    client, tokens, _ = rbac_client
    job_id = client.post(
        f"/api/v1/publishing/items/{approved_telegram_item.id}/enqueue",
        json={"actor": "editor"},
        headers=_headers(tokens["admin"]),
    ).json()["id"]

    cancelled = client.post(
        f"/api/v1/publishing/jobs/{job_id}/cancel",
        json={"actor": "editor", "reason": "نه این هفته"},
        headers=_headers(tokens["admin"]),
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    retried = client.post(
        f"/api/v1/publishing/jobs/{job_id}/retry",
        json={"actor": "editor"},
        headers=_headers(tokens["admin"]),
    )
    assert retried.status_code == 200
    assert retried.json()["status"] == "pending"


def test_send_now_respects_permission_and_category_scope(
    rbac_client, approved_telegram_item, policy, fake_telegram
) -> None:
    """Sending needs the approval permission *and* the item's category.

    Publishing is permission-based rather than admin-only: an editor may send
    content in their own workspace, while a manager from another category can
    neither see nor send the job.
    """

    client, tokens, _ = rbac_client
    job_id = client.post(
        f"/api/v1/publishing/items/{approved_telegram_item.id}/enqueue",
        json={"actor": "editor"},
        headers=_headers(tokens["admin"]),
    ).json()["id"]

    foreign = client.post(
        f"/api/v1/publishing/jobs/{job_id}/send-now",
        json={"actor": "academic-manager"},
        headers=_headers(tokens["academic"]),
    )
    assert foreign.status_code == 403

    # The AI editor owns the item's category and holds content.approve, so the
    # human send is allowed without promoting them to admin.
    editor = client.post(
        f"/api/v1/publishing/jobs/{job_id}/send-now",
        json={"actor": "ai-manager"},
        headers=_headers(tokens["ai"]),
    )
    assert editor.status_code == 200, editor.text
    assert editor.json()["status"] == "sent"

    # Repeating the send is idempotent: the already-sent job is returned and
    # nothing is posted to Telegram a second time.
    again = client.post(
        f"/api/v1/publishing/jobs/{job_id}/send-now",
        json={"actor": "ai-manager"},
        headers=_headers(tokens["ai"]),
    )
    assert again.status_code == 200, again.text
    assert again.json()["status"] == "sent"
    assert len(fake_telegram.sent) == 1


def test_category_scoping_on_jobs(
    rbac_client, generated_content_item, fake_telegram, db
) -> None:
    client, tokens, _category_ids = rbac_client
    item = generated_content_item
    item.status = ContentItemStatus.APPROVED.value
    db.commit()

    policy_response = client.put(
        f"/api/v1/publishing/policies/{item.topic.category_id}",
        json={"enabled": True, "auto_publish": False, "target_channel": "@testchannel", "actor": "admin"},
        headers=_headers(tokens["admin"]),
    )
    assert policy_response.status_code == 200, policy_response.text

    enqueued = client.post(
        f"/api/v1/publishing/items/{item.id}/enqueue",
        json={"actor": "admin"},
        headers=_headers(tokens["admin"]),
    )
    assert enqueued.status_code == 201, enqueued.text

    # The academic manager neither sees the job nor may touch the item.
    academic_jobs = client.get("/api/v1/publishing/jobs", headers=_headers(tokens["academic"]))
    assert academic_jobs.status_code == 200
    assert academic_jobs.json()["total"] == 0

    foreign_cancel = client.post(
        f"/api/v1/publishing/jobs/{enqueued.json()['id']}/cancel",
        json={"actor": "academic"},
        headers=_headers(tokens["academic"]),
    )
    assert foreign_cancel.status_code == 403

    foreign_preview = client.get(
        f"/api/v1/publishing/items/{item.id}/preview",
        headers=_headers(tokens["academic"]),
    )
    assert foreign_preview.status_code == 403

    admin_jobs = client.get("/api/v1/publishing/jobs", headers=_headers(tokens["admin"]))
    assert admin_jobs.json()["total"] == 1


def test_publishing_api_requires_authentication(rbac_client, approved_telegram_item) -> None:
    client, _tokens, _ = rbac_client
    assert client.get("/api/v1/publishing/jobs").status_code == 401
    assert client.get(f"/api/v1/publishing/items/{approved_telegram_item.id}/preview").status_code == 401
    assert (
        client.post(f"/api/v1/publishing/items/{approved_telegram_item.id}/enqueue", json={"actor": "x"}).status_code
        == 401
    )


# ------------------------------------------------------------------- worker


def test_worker_tick_publishes_due_jobs(
    db, approved_telegram_item, policy, fake_telegram
) -> None:
    from app.worker import WorkflowWorker

    service = TelegramPublishingService(db, client=fake_telegram)
    job = service.enqueue(approved_telegram_item.id, actor="editor")

    worker = WorkflowWorker(worker_id="test-worker")
    assert worker._process_publishing() is True

    db.expire_all()
    sent = db.get(PublishingJob, job.id)
    assert sent.status == "sent"
    assert db.scalar(select(TelegramMessage.message_id).where(TelegramMessage.job_id == job.id))

    # Nothing due on the second tick.
    assert worker._process_publishing() is False


def test_worker_tick_survives_publishing_crash(
    db, approved_telegram_item, policy, fake_telegram, monkeypatch
) -> None:
    from app.worker import WorkflowWorker

    service = TelegramPublishingService(db, client=fake_telegram)
    job = service.enqueue(approved_telegram_item.id, actor="editor")

    def _boom(settings=None):
        raise RuntimeError("simulated outbox crash")

    monkeypatch.setattr("app.services.telegram_publishing.build_telegram_client", _boom)
    worker = WorkflowWorker(worker_id="test-worker")
    assert worker._process_publishing() is False, "a crashing outbox must not take the worker down"
    assert db.get(PublishingJob, job.id).status == "pending"


# ------------------------------------------------------------------ config


def test_settings_alias_accepts_both_env_names(monkeypatch) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHANNEL_USERNAME", "@standard")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.telegram_channel_username == "@standard"
    assert settings.telegram_bot_token is not None

    # The mandate's spelling still works when the standard name is absent.
    monkeypatch.delenv("TELEGRAM_CHANNEL_USERNAME", raising=False)
    monkeypatch.setenv("TELEGRAM_CHANNE_USERNAME", "@mandate-spelling")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.telegram_channel_username == "@mandate-spelling"
    get_settings.cache_clear()


def test_candidates_exclude_items_with_jobs(rbac_client, approved_telegram_item, policy, fake_telegram) -> None:
    client, tokens, _ = rbac_client

    before = client.get("/api/v1/publishing/items/candidates", headers=_headers(tokens["admin"]))
    assert before.status_code == 200
    assert str(approved_telegram_item.id) in {row["id"] for row in before.json()}

    # Scoped managers only see their own category's candidates.
    academic = client.get("/api/v1/publishing/items/candidates", headers=_headers(tokens["academic"]))
    assert academic.status_code == 200
    assert str(approved_telegram_item.id) not in {row["id"] for row in academic.json()}

    client.post(
        f"/api/v1/publishing/items/{approved_telegram_item.id}/enqueue",
        json={"actor": "editor"},
        headers=_headers(tokens["admin"]),
    )
    after = client.get("/api/v1/publishing/items/candidates", headers=_headers(tokens["admin"]))
    assert str(approved_telegram_item.id) not in {row["id"] for row in after.json()}
