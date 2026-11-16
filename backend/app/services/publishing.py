"""Publishing gate: duplicate rules before approval and vector storage after it.

Approving a content item is the only point where content becomes "published".
This service therefore enforces both editorial rules at that boundary and then
stores the approved content in the vector archive so later candidates are
checked against it.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError
from app.models.content import ContentItem
from app.services.duplicate_checker import DuplicateCheck, DuplicateChecker
from app.services.embeddings import EmbeddingsService


@dataclass
class PublishResult:
    duplicate: DuplicateCheck
    stored: bool


class PublishingService:
    def __init__(self, db: Session, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.checker = DuplicateChecker(db, self.settings)
        self.embeddings = EmbeddingsService(db)

    def publish(
        self,
        item: ContentItem,
        *,
        distinctness_note: str | None = None,
    ) -> PublishResult:
        topic = item.topic
        category_slug = topic.category.slug if topic and topic.category else "unknown"
        angle = (topic.content_angle if topic else None) or ""
        title = item.title or (topic.title if topic else "") or ""

        result = self.checker.check(
            title=title,
            text=item.body,
            angle=angle,
            category_slug=category_slug,
            channel=item.channel,
            distinctness_note=distinctness_note,
        )
        if self.checker.must_block(result, distinctness_note):
            details = dict(result.as_metadata())
            details["requires_distinctness_note"] = result.requires_note
            raise BusinessRuleError(result.message, details=details)

        stored = self.embeddings.store(
            category_slug=category_slug,
            channel=item.channel,
            title=title,
            text=item.body,
            angle=angle or None,
            source_id=str(item.id),
            metadata={
                "origin": "content_approval",
                "content_item_id": str(item.id),
                "topic_id": str(item.topic_id),
                "cycle_id": str(item.discovery_cycle_id),
                "duplicate_status": result.status.value,
                "distinctness_note": (distinctness_note or "").strip() or None,
            },
        )
        self.db.commit()
        return PublishResult(duplicate=result, stored=stored is not None)


__all__ = ["PublishResult", "PublishingService"]
