"""Channel capabilities and manual publication records.

Telegram and the blog have real send/publish integrations. Instagram and
YouTube do **not** have an external send API wired in this deployment, so the
platform never pretends they were sent automatically. Instead an editor who
actually published the item in the external tool records the delivery with a
reference; that creates the same durable ``PublishingJob`` record the
automatic channels use, with ``publication_mode="manual"``.

This is an honest boundary, not a mock: the record is validated, idempotent and
audited, and the content item only becomes ``published`` after the human
confirms the external delivery.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, NotFoundError
from app.models.content import ContentItem
from app.models.enums import ContentChannel, ContentItemStatus
from app.models.publishing import PublishingJob
from app.repositories.intelligence import AuditRepository

AUTOMATIC_CHANNELS = ("telegram", "blog")
MANUAL_CHANNELS = ("instagram_reels", "youtube")
ALL_CHANNELS = (ContentChannel.TELEGRAM.value, ContentChannel.BLOG.value, *MANUAL_CHANNELS)


@dataclass(frozen=True)
class ChannelCapability:
    channel: str
    label_fa: str
    delivery: str  # automatic | manual | editorial
    implemented: bool
    description: str

    def as_dict(self) -> dict[str, object]:
        return {
            "channel": self.channel,
            "label_fa": self.label_fa,
            "delivery": self.delivery,
            "implemented": self.implemented,
            "description": self.description,
        }


CAPABILITIES: dict[str, ChannelCapability] = {
    ContentChannel.TELEGRAM.value: ChannelCapability(
        channel=ContentChannel.TELEGRAM.value,
        label_fa="تلگرام",
        delivery="automatic",
        implemented=True,
        description="ارسال واقعی با Bot API؛ تصویر با caption و ادامه متن به‌صورت چند پیام.",
    ),
    ContentChannel.BLOG.value: ChannelCapability(
        channel=ContentChannel.BLOG.value,
        label_fa="بلاگ",
        delivery="editorial",
        implemented=True,
        description="چرخه تحریریه بلاگ؛ انتشار فقط پس از تأیید و زمان‌بندی از استودیو بلاگ.",
    ),
    ContentChannel.INSTAGRAM_REELS.value: ChannelCapability(
        channel=ContentChannel.INSTAGRAM_REELS.value,
        label_fa="اینستاگرام (ریلز)",
        delivery="manual",
        implemented=True,
        description="بدون API ارسال؛ تحویل انسانی با ثبت مرجع انتشار انجام و تأیید می‌شود.",
    ),
    ContentChannel.YOUTUBE.value: ChannelCapability(
        channel=ContentChannel.YOUTUBE.value,
        label_fa="یوتیوب",
        delivery="manual",
        implemented=True,
        description="بدون API ارسال؛ تحویل انسانی با ثبت مرجع انتشار انجام و تأیید می‌شود.",
    ),
}


def channel_capabilities() -> list[dict[str, object]]:
    return [CAPABILITIES[channel].as_dict() for channel in ALL_CHANNELS]


class ManualPublishingService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditRepository(db)

    def mark_published(
        self,
        item_id: uuid.UUID,
        *,
        channel: str,
        reference: str,
        actor: str,
        note: str | None = None,
    ) -> PublishingJob:
        if channel not in MANUAL_CHANNELS:
            raise BusinessRuleError(
                "این کانال تحویل خودکار دارد؛ از مسیر انتشار همان کانال استفاده کنید.",
                details={"channel": channel},
            )
        reference = (reference or "").strip()
        if len(reference) < 3:
            raise BusinessRuleError("ثبت مرجع انتشار (حداقل ۳ نویسه) الزامی است.")

        item = self.db.get(ContentItem, item_id)
        if item is None:
            raise NotFoundError("Content item not found")
        if item.channel != channel:
            raise BusinessRuleError(
                "کانال انتخاب‌شده با کانال این محتوا مطابقت ندارد.",
                details={"item_channel": item.channel, "requested_channel": channel},
            )
        if item.status != ContentItemStatus.APPROVED.value:
            raise BusinessRuleError(
                "فقط محتوای تأییدشده را می‌توان به‌عنوان منتشرشده ثبت کرد.",
                details={"status": item.status},
            )

        existing = self.db.scalar(
            select(PublishingJob).where(
                PublishingJob.content_item_id == item.id,
                PublishingJob.channel == channel,
            )
        )
        if existing is not None and existing.status == "sent":
            if existing.external_reference == reference:
                return existing
            raise BusinessRuleError(
                "این محتوا قبلاً با مرجع دیگری برای این کانال ثبت شده است.",
                details={"existing_reference": existing.external_reference},
            )

        now = datetime.now(UTC)
        if existing is None:
            existing = PublishingJob(
                content_item_id=item.id,
                channel=channel,
                idempotency_key=f"{channel}:{item.id}",
                created_by=actor,
            )
            self.db.add(existing)
        existing.status = "sent"
        existing.publication_mode = "manual"
        existing.external_reference = reference[:500]
        existing.published_by = actor
        existing.note = (note or "").strip() or None
        existing.sent_at = now
        existing.message_id = reference[:64]
        existing.next_attempt_at = None
        existing.last_error = None
        existing.payload = {"kind": "manual", "reference": reference, "channel": channel}

        item.publication_status = "published"
        item.published_at = now
        item.publication_reference = f"{channel}:{reference}"[:500]
        self.audit.add(
            event_type="publication_recorded_manually",
            entity_type="content_item",
            entity_id=item.id,
            actor=actor,
            details={"channel": channel, "reference": reference, "note": note},
        )
        self.db.commit()
        self.db.refresh(existing)
        return existing


__all__ = [
    "ALL_CHANNELS",
    "AUTOMATIC_CHANNELS",
    "CAPABILITIES",
    "MANUAL_CHANNELS",
    "ManualPublishingService",
    "channel_capabilities",
]
