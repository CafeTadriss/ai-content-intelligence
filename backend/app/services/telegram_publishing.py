"""Telegram publishing: policy engine, durable outbox and execution.

Editorial policy (owner decision D7): external publication requires a final
human approval. The policy layer can only make publishing *more* automatic —
never bypass the approval gate:

* no policy row → **manual**: a human queues each post; content must be APPROVED;
* ``auto_publish=True`` → approving a Telegram item queues a job automatically;
* ``enabled=False`` → queueing is refused for that category.

Idempotency is structural: ``publishing_jobs`` is unique on
``(content_item_id, channel)``, and an item that is already published can never
be queued again. Retries reuse the same job, so a timeout after a successful
Telegram call cannot double-post (the job is marked ``sent`` before the request
returns; the remaining risk window is documented in the operations guide).
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError, NotFoundError
from app.models.content import ContentItem
from app.models.discovery import Topic
from app.models.enums import ContentChannel, ContentItemStatus
from app.models.intelligence import ImageAsset
from app.models.publishing import PublishingAttempt, PublishingJob, PublishingPolicy, TelegramMessage
from app.providers.storage.local import LocalFileStorage
from app.providers.telegram.base import TelegramClient, TelegramError, TelegramRateLimited, TelegramSendResult
from app.providers.telegram.bot import build_telegram_client
from app.providers.telegram.formatting import split_for_caption, split_message
from app.repositories.intelligence import AuditRepository

logger = logging.getLogger(__name__)

CHANNEL = "telegram"

JOB_STATUSES = ("pending", "scheduled", "running", "sent", "failed", "cancelled")

_ACTIVE_STATUSES = ("pending", "scheduled", "running")


class TelegramPublishingService:
    def __init__(
        self,
        db: Session,
        *,
        settings: Settings | None = None,
        client: TelegramClient | None = None,
        storage: LocalFileStorage | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.client = client
        self.storage = storage or LocalFileStorage(self.settings.storage_root)
        self.audit = AuditRepository(db)

    # ---------------------------------------------------------------- policy

    def list_policies(self, *, category_ids: list[uuid.UUID] | None = None) -> list[PublishingPolicy]:
        stmt = (
            select(PublishingPolicy)
            .where(PublishingPolicy.channel == CHANNEL)
            .options(selectinload(PublishingPolicy.category))
            .order_by(PublishingPolicy.created_at)
        )
        if category_ids is not None:
            stmt = stmt.where(PublishingPolicy.category_id.in_(category_ids))
        return list(self.db.scalars(stmt))

    def get_policy(self, category_id: uuid.UUID) -> PublishingPolicy | None:
        return self.db.scalar(
            select(PublishingPolicy).where(
                PublishingPolicy.category_id == category_id,
                PublishingPolicy.channel == CHANNEL,
            )
        )

    def upsert_policy(
        self,
        *,
        category_id: uuid.UUID,
        actor: str,
        enabled: bool = True,
        auto_publish: bool = False,
        target_channel: str | None = None,
    ) -> PublishingPolicy:
        from app.models.catalog import Category

        if self.db.get(Category, category_id) is None:
            raise NotFoundError("Category not found")
        policy = self.get_policy(category_id)
        if policy is None:
            policy = PublishingPolicy(category_id=category_id, channel=CHANNEL)
            self.db.add(policy)
        policy.enabled = enabled
        policy.auto_publish = auto_publish
        policy.target_channel = (target_channel or "").strip() or None
        policy.updated_by = actor
        self.audit.add(
            event_type="publishing_policy_updated",
            entity_type="publishing_policy",
            entity_id=policy.id,
            actor=actor,
            details={
                "category_id": str(category_id),
                "channel": CHANNEL,
                "enabled": enabled,
                "auto_publish": auto_publish,
            },
        )
        self.db.commit()
        self.db.refresh(policy)
        return policy

    def effective_policy(self, category_id: uuid.UUID | None) -> dict[str, Any]:
        """The policy in force for a category, including the implicit default."""

        policy = self.get_policy(category_id) if category_id else None
        target = (policy.target_channel if policy and policy.target_channel else None) or (
            self.settings.telegram_channel_username or ""
        ).strip() or None
        return {
            "enabled": policy.enabled if policy else True,
            "auto_publish": policy.auto_publish if policy else False,
            "target_channel": target,
            "configured": bool(policy),
        }

    # --------------------------------------------------------------- preview

    def preview(self, content_item_id: uuid.UUID) -> dict[str, Any]:
        item = self._item(content_item_id)
        reason = self._ineligibility(item)
        category_id = item.topic.category_id if item.topic else None
        policy = self.effective_policy(category_id)
        payload = self._build_payload(item)
        return {
            "content_item_id": item.id,
            "title": item.title,
            "category_slug": item.topic.category.slug if item.topic and item.topic.category else "",
            "eligible": reason is None,
            "reason": reason,
            "policy": policy,
            **payload,
        }

    # --------------------------------------------------------------- enqueue

    def enqueue(
        self,
        content_item_id: uuid.UUID,
        *,
        actor: str,
        scheduled_at: datetime | None = None,
    ) -> PublishingJob:
        item = self._item(content_item_id)
        reason = self._ineligibility(item)
        if reason is not None:
            raise BusinessRuleError(reason, details={"content_item_id": str(item.id)})

        category_id = item.topic.category_id if item.topic else None
        policy = self.effective_policy(category_id)
        if not policy["enabled"]:
            raise BusinessRuleError(
                "Publishing is disabled for this category.",
                details={"category_id": str(category_id) if category_id else None},
            )
        target = policy["target_channel"]
        if not target:
            raise BusinessRuleError(
                "No Telegram channel is configured. Set TELEGRAM_CHANNEL_USERNAME or a policy target channel.",
            )

        if scheduled_at is not None:
            if scheduled_at.tzinfo is None:
                scheduled_at = scheduled_at.replace(tzinfo=UTC)
            if scheduled_at <= datetime.now(UTC):
                raise BusinessRuleError("The schedule time must be in the future.")

        existing = self.db.scalar(
            select(PublishingJob).where(
                PublishingJob.content_item_id == item.id,
                PublishingJob.channel == CHANNEL,
            )
        )
        if existing is not None:
            if existing.status in {"sent"} or item.publication_status == "published":
                raise BusinessRuleError(
                    "This content item has already been published to Telegram.",
                    details={"job_id": str(existing.id), "message_id": existing.message_id},
                )
            if existing.status in _ACTIVE_STATUSES:
                # Idempotent request: return the job that is already queued.
                return existing
            # failed/cancelled → explicit re-queue with a fresh attempt budget.
            job = existing
            job.attempts = 0
            job.max_attempts = self.settings.telegram_max_attempts
            job.last_error = None
            job.next_attempt_at = None
            job.claimed_by = None
            job.claimed_at = None
        else:
            job = PublishingJob(
                content_item_id=item.id,
                channel=CHANNEL,
                idempotency_key=f"{CHANNEL}:{item.id}",
                created_by=actor,
            )
            self.db.add(job)

        policy_row = self.get_policy(category_id) if category_id else None
        job.policy_id = policy_row.id if policy_row else None
        job.payload = self._build_payload(item)
        job.target_channel = target
        job.status = "scheduled" if scheduled_at is not None else "pending"
        job.scheduled_at = scheduled_at
        job.max_attempts = self.settings.telegram_max_attempts
        self.audit.add(
            event_type="publishing_job_queued",
            entity_type="publishing_job",
            entity_id=job.id,
            actor=actor,
            details={
                "content_item_id": str(item.id),
                "channel": CHANNEL,
                "status": job.status,
                "scheduled_at": scheduled_at.isoformat() if scheduled_at else None,
            },
        )
        self.db.commit()
        self.db.refresh(job)
        return job

    def auto_enqueue(self, content_item_id: uuid.UUID, *, actor: str = "system") -> PublishingJob | None:
        """Queue automatically when the category policy asks for it.

        Returns ``None`` when the policy is absent/disabled or auto-publishing is
        off. Errors are the caller's to log; the review decision must never fail
        because the outbox could not be written.
        """

        item = self.db.get(ContentItem, content_item_id)
        if item is None or item.channel != CHANNEL:
            return None
        category_id = item.topic.category_id if item.topic else None
        policy = self.effective_policy(category_id)
        if not policy["enabled"] or not policy["auto_publish"]:
            return None
        return self.enqueue(content_item_id, actor=actor)

    # --------------------------------------------------------------- reads

    def candidates(
        self,
        *,
        category_ids: list[uuid.UUID] | None = None,
        channel: str = CHANNEL,
        limit: int = 50,
    ) -> list[ContentItem]:
        """Approved items for ``channel`` that have no publishing job yet."""

        from app.models.discovery import Topic

        stmt = (
            select(ContentItem)
            .join(Topic, Topic.id == ContentItem.topic_id)
            .outerjoin(
                PublishingJob,
                (PublishingJob.content_item_id == ContentItem.id) & (PublishingJob.channel == channel),
            )
            .where(
                ContentItem.channel == channel,
                ContentItem.status == ContentItemStatus.APPROVED.value,
                ContentItem.publication_status != "published",
                PublishingJob.id.is_(None),
            )
            .options(selectinload(ContentItem.topic).selectinload(Topic.category))
            .order_by(ContentItem.updated_at.desc())
            .limit(limit)
        )
        if category_ids is not None:
            stmt = stmt.where(Topic.category_id.in_(category_ids))
        return list(self.db.scalars(stmt))

    def get_job(self, job_id: uuid.UUID) -> PublishingJob:
        job = self.db.get(PublishingJob, job_id)
        if job is None:
            raise NotFoundError("Publishing job not found")
        return job

    def list_jobs(
        self,
        *,
        status: str | None = None,
        category_ids: list[uuid.UUID] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[PublishingJob], int]:
        from app.models.discovery import Topic

        filters = [PublishingJob.channel == CHANNEL]
        if status is not None:
            filters.append(PublishingJob.status == status)
        stmt = select(PublishingJob).join(ContentItem, ContentItem.id == PublishingJob.content_item_id)
        count_stmt = select(func.count()).select_from(PublishingJob).join(
            ContentItem, ContentItem.id == PublishingJob.content_item_id
        )
        if category_ids is not None:
            stmt = stmt.join(Topic, Topic.id == ContentItem.topic_id)
            count_stmt = count_stmt.join(Topic, Topic.id == ContentItem.topic_id)
            filters.append(Topic.category_id.in_(category_ids))
        total = int(self.db.scalar(count_stmt.where(*filters)) or 0)
        rows = list(
            self.db.scalars(
                stmt.where(*filters)
                .options(
                    selectinload(PublishingJob.content_item)
                    .selectinload(ContentItem.topic)
                    .selectinload(Topic.category),
                    selectinload(PublishingJob.attempts_log),
                    selectinload(PublishingJob.messages),
                )
                .order_by(PublishingJob.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return rows, total

    def attempts_for(self, job_id: uuid.UUID) -> list[PublishingAttempt]:
        self.get_job(job_id)
        return list(
            self.db.scalars(
                select(PublishingAttempt)
                .where(PublishingAttempt.job_id == job_id)
                .order_by(PublishingAttempt.attempt_number.desc())
            )
        )

    def messages_for(self, job_id: uuid.UUID) -> list[TelegramMessage]:
        self.get_job(job_id)
        return list(
            self.db.scalars(
                select(TelegramMessage)
                .where(TelegramMessage.job_id == job_id)
                .order_by(TelegramMessage.sent_at)
            )
        )

    # ------------------------------------------------------------- lifecycle

    def cancel(self, job_id: uuid.UUID, *, actor: str, reason: str | None = None) -> PublishingJob:
        job = self.get_job(job_id)
        if job.status == "sent":
            raise BusinessRuleError("A sent job cannot be cancelled.", details={"status": job.status})
        if job.status == "cancelled":
            return job
        job.status = "cancelled"
        job.next_attempt_at = None
        job.last_error = (reason or "Cancelled by user")[:4000]
        self.audit.add(
            event_type="publishing_job_cancelled",
            entity_type="publishing_job",
            entity_id=job.id,
            actor=actor,
            details={"reason": reason},
        )
        self.db.commit()
        return job

    def retry(self, job_id: uuid.UUID, *, actor: str) -> PublishingJob:
        job = self.get_job(job_id)
        if job.status not in {"failed", "cancelled"}:
            raise BusinessRuleError(
                "Only failed or cancelled jobs can be retried.",
                details={"status": job.status},
            )
        job.status = "pending"
        job.attempts = 0
        job.next_attempt_at = None
        job.claimed_by = None
        job.claimed_at = None
        self.audit.add(
            event_type="publishing_job_retried",
            entity_type="publishing_job",
            entity_id=job.id,
            actor=actor,
        )
        self.db.commit()
        return job

    def send_now(self, job_id: uuid.UUID, *, actor: str, client: TelegramClient | None = None) -> PublishingJob:
        """Execute a queued job synchronously (the Publish button)."""

        job = self.get_job(job_id)
        if job.status == "sent":
            return job
        if job.status not in {"pending", "scheduled", "failed", "cancelled"}:
            raise BusinessRuleError(
                "This job is already being processed.",
                details={"status": job.status},
            )
        job.status = "pending"
        job.scheduled_at = None
        job.next_attempt_at = None
        job.claimed_by = None
        job.claimed_at = None
        if job.attempts >= job.max_attempts:
            job.attempts = 0
        self.db.commit()
        return self.execute(job, actor=actor, client=client)

    # ---------------------------------------------------------------- worker

    def claim_next(self, *, worker_id: str, now: datetime | None = None) -> PublishingJob | None:
        now = now or datetime.now(UTC)
        row = self.db.execute(
            text(
                "SELECT id FROM publishing_jobs "
                "WHERE (status = 'pending' AND (next_attempt_at IS NULL OR next_attempt_at <= :now)) "
                "   OR (status = 'scheduled' AND scheduled_at <= :now) "
                "ORDER BY COALESCE(scheduled_at, next_attempt_at, created_at) "
                "FOR UPDATE SKIP LOCKED "
                "LIMIT 1"
            ),
            {"now": now},
        ).first()
        if row is None:
            self.db.rollback()
            return None
        job = self.db.get(PublishingJob, row[0])
        if job is None:
            self.db.rollback()
            return None
        job.status = "running"
        job.claimed_by = worker_id
        job.claimed_at = now
        self.db.commit()
        return job

    def process_due(
        self,
        *,
        limit: int = 10,
        now: datetime | None = None,
        client: TelegramClient | None = None,
    ) -> list[str]:
        """Publish every due job. Returns the processed job ids."""

        effective_client = client or self.client or build_telegram_client(self.settings)
        if effective_client is None:
            # No bot token: leave jobs queued (visible in the UI) rather than
            # burning their attempt budget on a configuration problem.
            return []
        processed: list[str] = []
        for _ in range(max(1, limit)):
            job = self.claim_next(worker_id="publishing-scheduler", now=now)
            if job is None:
                break
            try:
                job = self.execute(job, actor="scheduler", client=effective_client)
            except Exception:
                logger.exception("publishing_job_crashed", extra={"extra_fields": {"job_id": str(job.id)}})
            processed.append(str(job.id))
        return processed

    # ------------------------------------------------------------- execution

    def execute(
        self,
        job: PublishingJob,
        *,
        actor: str,
        client: TelegramClient | None = None,
    ) -> PublishingJob:
        job = self.get_job(job.id)
        if job.status == "sent":
            return job
        item = self.db.get(ContentItem, job.content_item_id)
        if item is None:
            raise NotFoundError("Content item not found")
        reason = self._ineligibility(item)
        if reason is not None:
            raise BusinessRuleError(reason, details={"content_item_id": str(item.id)})

        effective_client = client or self.client or build_telegram_client(self.settings)
        if effective_client is None:
            raise BusinessRuleError(
                "Telegram bot token is not configured; set TELEGRAM_BOT_TOKEN before sending."
            )

        target = job.target_channel or self.effective_policy(
            item.topic.category_id if item.topic else None
        )["target_channel"]
        if not target:
            raise BusinessRuleError("No Telegram channel is configured for this job.")

        payload = job.payload or self._build_payload(item)
        job.attempts = (job.attempts or 0) + 1
        attempt_number = job.attempts
        started = time.monotonic()

        # Phase 7: one span per publishing execution + sends counter. The span
        # carries ids and the outcome only — never message bodies or tokens.
        from app.telemetry import get_tracer, record_publish, record_span_ok

        with get_tracer().start_as_current_span(
            "publishing.execute",
            attributes={
                "publishing.channel": CHANNEL,
                "publishing.job_id": str(job.id),
                "publishing.attempt": attempt_number,
                "publishing.kind": str((payload or {}).get("kind") or "message"),
            },
        ) as span:
            try:
                sends = self._send(job, item, effective_client, target, payload)
            except Exception as exc:
                duration_ms = int((time.monotonic() - started) * 1000)
                self._record_failure(job, attempt_number, exc, duration_ms)
                self.db.commit()
                if job.status == "failed":
                    self._notify_outcome(item, job, sent=False)
                record_publish(CHANNEL, status="failed")
                # Permanent, actionable errors surface to the caller (422);
                # other errors keep the job queueable and return.
                if isinstance(exc, BusinessRuleError):
                    raise
                return job

            duration_ms = int((time.monotonic() - started) * 1000)
            now = datetime.now(UTC)
            # Every delivered step is already committed in ``job.progress`` (and
            # its TelegramMessage row), so a retry after a partial failure never
            # re-sends the photo or an earlier chunk.
            step_rows = (job.progress or {}).get("sent_steps") or []
            if not step_rows:
                raise BusinessRuleError("The content body is empty; nothing to publish.")
            first_message_id = str(step_rows[0]["message_id"])
            job.status = "sent"
            job.sent_at = now
            job.next_attempt_at = None
            job.last_error = None
            job.message_id = first_message_id
            job.progress = {**(job.progress or {}), "completed": True}
            item.publication_status = "published"
            item.published_at = now
            item.publication_reference = f"telegram:{target}:{first_message_id}"[:500]
            self.db.add(
                PublishingAttempt(
                    job_id=job.id,
                    attempt_number=attempt_number,
                    status="success",
                    duration_ms=duration_ms,
                )
            )
            self.audit.add(
                event_type="publishing_job_sent",
                entity_type="publishing_job",
                entity_id=job.id,
                actor=actor,
                details={
                    "content_item_id": str(item.id),
                    "channel": CHANNEL,
                    "message_id": job.message_id,
                    "messages": len(sends),
                },
            )
            self.db.commit()
            self.db.refresh(job)
            self._notify_outcome(item, job, sent=True)
            span.set_attribute("publishing.messages", len(sends))
            record_publish(CHANNEL, status="sent")
            record_span_ok(span)
            return job

    def _send(
        self,
        job: PublishingJob,
        item: ContentItem,
        client: TelegramClient,
        target: str,
        payload: dict[str, Any],
    ) -> list[tuple[TelegramSendResult, str, str]]:
        """Deliver the payload, skipping steps already recorded as sent.

        Each successful step is persisted immediately. If Telegram accepts the
        photo but a follow-up chunk fails, the retry resumes from the failed
        chunk instead of re-posting the photo.
        """

        done = {
            str(step.get("key"))
            for step in (job.progress or {}).get("sent_steps") or []
            if isinstance(step, dict)
        }
        sends: list[tuple[TelegramSendResult, str, str]] = []

        if payload.get("kind") == "photo":
            asset = self.db.get(ImageAsset, uuid.UUID(str(payload["photo_asset_id"])))
            if asset is None:
                raise BusinessRuleError("The selected cover asset no longer exists.")
            caption = payload.get("caption") or ""
            fallback = bool((job.progress or {}).get("fallback_to_text"))
            if "photo" not in done and not fallback:
                try:
                    data = self.storage.read(asset.storage_path)
                    result = client.send_photo(
                        target,
                        data,
                        filename=asset.original_filename or f"{asset.id}.jpg",
                        caption=caption or None,
                        content_type=asset.content_type,
                    )
                except TelegramRateLimited:
                    raise
                except TelegramError as exc:
                    # A rejected/invalid image must not block the post: fall
                    # back to plain text chunks and remember that choice so a
                    # retry does not try the same rejected image again.
                    logger.warning(
                        "telegram_photo_fallback_to_text",
                        extra={"extra_fields": {"job_id": str(job.id), "error": str(exc)[:200]}},
                    )
                    job.progress = {**(job.progress or {}), "fallback_to_text": True}
                    self.db.commit()
                    self._send_text(job, client, target, item.body or "", sends, done, prefix="fallback")
                    return sends
                self._record_step(job, "photo", "photo", result, caption)
                sends.append((result, "photo", caption))
            elif fallback:
                self._send_text(job, client, target, item.body or "", sends, done, prefix="fallback")
                return sends

            for index, chunk in enumerate(payload.get("remainder") or []):
                key = f"remainder:{index}"
                if key in done:
                    continue
                result = client.send_message(target, chunk)
                self._record_step(job, key, "message", result, chunk)
                sends.append((result, "message", chunk))
            return sends

        self._send_text(job, client, target, item.body or "", sends, done, prefix="chunk")
        if not sends and not done:
            raise BusinessRuleError("The content body is empty; nothing to publish.")
        return sends

    def _send_text(
        self,
        job: PublishingJob,
        client: TelegramClient,
        target: str,
        body: str,
        sends: list[tuple[TelegramSendResult, str, str]],
        done: set[str],
        *,
        prefix: str,
    ) -> None:
        chunks = split_message(body.strip(), limit=self.settings.telegram_max_text_length)
        for index, chunk in enumerate(chunks):
            key = f"{prefix}:{index}"
            if key in done:
                continue
            result = client.send_message(target, chunk)
            self._record_step(job, key, "message", result, chunk)
            sends.append((result, "message", chunk))

    def _record_step(
        self,
        job: PublishingJob,
        key: str,
        kind: str,
        result: TelegramSendResult,
        preview: str,
    ) -> None:
        """Persist one delivered step before the next network call starts."""

        steps = list((job.progress or {}).get("sent_steps") or [])
        if not any(isinstance(step, dict) and step.get("key") == key for step in steps):
            steps.append(
                {
                    "key": key,
                    "kind": kind,
                    "message_id": str(result.message_id),
                    "chat_username": result.chat_username,
                }
            )
        job.progress = {**(job.progress or {}), "sent_steps": steps}
        self.db.add(
            TelegramMessage(
                job_id=job.id,
                content_item_id=job.content_item_id,
                chat_username=result.chat_username,
                message_id=str(result.message_id),
                kind=kind,
                text_preview=preview[:500] if preview else None,
                raw=result.raw,
            )
        )
        self.db.commit()

    def _record_failure(
        self,
        job: PublishingJob,
        attempt_number: int,
        exc: Exception,
        duration_ms: int,
    ) -> None:
        now = datetime.now(UTC)
        retry_after: int | None = None
        status_code: int | None = None
        error_code = "publishing_error"
        if isinstance(exc, TelegramRateLimited):
            retry_after = exc.retry_after
            status_code = exc.status_code
            error_code = exc.code
        elif isinstance(exc, TelegramError):
            status_code = exc.status_code
            error_code = exc.code
        elif isinstance(exc, BusinessRuleError):
            error_code = "business_rule"
        elif isinstance(exc, OSError):
            error_code = "storage_error"

        message = str(exc) or exc.__class__.__name__
        delay = 0
        job.last_error = message[:4000]
        self.db.add(
            PublishingAttempt(
                job_id=job.id,
                attempt_number=attempt_number,
                status="failed",
                error_code=error_code,
                error_message=message[:4000],
                http_status=status_code,
                duration_ms=duration_ms,
            )
        )

        permanent = isinstance(exc, BusinessRuleError)
        if permanent or attempt_number >= job.max_attempts:
            job.status = "failed"
            job.next_attempt_at = None
        else:
            delay = retry_after if retry_after is not None else self.settings.telegram_retry_base_seconds * (
                2 ** (attempt_number - 1)
            )
            job.status = "pending"
            job.next_attempt_at = now + timedelta(seconds=max(1, int(delay)))
        self.audit.add(
            event_type="publishing_job_failed" if job.status == "failed" else "publishing_job_retry_scheduled",
            entity_type="publishing_job",
            entity_id=job.id,
            actor="system",
            details={
                "attempt": attempt_number,
                "error_code": error_code,
                "retry_in_seconds": None if job.status == "failed" else int(delay),
            },
        )

    # ---------------------------------------------------------------- helpers

    def _notify_outcome(self, item: ContentItem, job: PublishingJob, *, sent: bool) -> None:
        try:
            from app.services.notifications import NotificationService, emit_safely

            category_id = item.topic.category_id if item.topic else None
            title = item.title or (item.topic.title if item.topic else "محتوا")
            emit_safely(
                lambda: NotificationService(self.db).notify_roles(
                    ["editor", "reviewer"],
                    kind="publishing.sent" if sent else "publishing.failed",
                    title="انتشار تلگرام انجام شد" if sent else "انتشار تلگرام ناموفق بود",
                    body=(
                        f"«{title}» با موفقیت به تلگرام ارسال شد."
                        if sent
                        else f"«{title}» ارسال نشد: {(job.last_error or 'خطای نامشخص')[:200]}"
                    ),
                    link="/publishing",
                    category_id=category_id,
                    cycle_id=item.discovery_cycle_id,
                    dedupe_key=f"telegram-{'sent' if sent else 'failed'}:{job.id}",
                )
            )
        except Exception:  # pragma: no cover - notification must never fail publish
            logger.debug("telegram_notification_failed", exc_info=True)

    def _item(self, content_item_id: uuid.UUID) -> ContentItem:
        item = self.db.get(
            ContentItem,
            content_item_id,
            options=(selectinload(ContentItem.topic).selectinload(Topic.category),),
        )
        if item is None:
            raise NotFoundError("Content item not found")
        return item

    def _ineligibility(self, item: ContentItem) -> str | None:
        if item.channel != ContentChannel.TELEGRAM.value:
            return "Only Telegram-channel content can be published to Telegram."
        if item.status != ContentItemStatus.APPROVED.value:
            return "Only approved content can be published to Telegram."
        if item.publication_status == "published":
            return "This content item is already published."
        if not (item.body or "").strip():
            return "The content body is empty; nothing to publish."
        return None

    def _build_payload(self, item: ContentItem) -> dict[str, Any]:
        body = (item.body or "").strip()
        asset = self._selected_asset(item.id)
        if asset is not None:
            caption, remainder = split_for_caption(
                body,
                limit=self.settings.telegram_max_caption_length,
            )
            return {
                "kind": "photo",
                "photo_asset_id": str(asset.id),
                "caption": caption,
                "remainder": remainder,
                "title": item.title,
                "character_count": len(body),
            }
        chunks = split_message(body, limit=self.settings.telegram_max_text_length)
        return {
            "kind": "message",
            "chunks": chunks,
            "title": item.title,
            "character_count": len(body),
        }

    def _selected_asset(self, content_item_id: uuid.UUID) -> ImageAsset | None:
        return self.db.scalar(
            select(ImageAsset)
            .where(
                ImageAsset.content_item_id == content_item_id,
                ImageAsset.is_selected.is_(True),
                ImageAsset.status == "ready",
            )
            .order_by(ImageAsset.created_at.desc())
            .limit(1)
        )


__all__ = ["CHANNEL", "JOB_STATUSES", "TelegramPublishingService"]
