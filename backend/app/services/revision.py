"""Bounded content revision loop.

Every revision request first snapshots the current version into
``content_revisions`` (immutable history with the QC outcome and feedback that
triggered it), then regenerates the item with the feedback attached to the
writer context. The number of automatic revisions per item is bounded by
``CONTENT_MAX_REVISIONS``; after that a human must edit the content manually —
the system never loops on its own.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.errors import BusinessRuleError, NotFoundError
from app.models.content import ContentItem
from app.models.enums import ContentChannel, ContentItemStatus
from app.models.intelligence import ContentRevision
from app.models.research import ResearchBrief
from app.repositories.content import ContentRepository
from app.repositories.intelligence import AuditRepository
from app.repositories.research import ResearchRepository
from app.services.content import refresh_package_statuses
from app.writers import build_writer
from app.writers.base.context import WriterContext

logger = logging.getLogger(__name__)

REVISIONABLE_STATUSES = {
    ContentItemStatus.GENERATED.value,
    ContentItemStatus.QUALITY_CHECK.value,
    ContentItemStatus.REVIEW.value,
    ContentItemStatus.FAILED.value,
}


class RevisionService:
    def __init__(self, db: Session, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.content = ContentRepository(db)
        self.research = ResearchRepository(db)
        self.audit = AuditRepository(db)

    # ------------------------------------------------------------- snapshots

    def list_revisions(self, item_id: uuid.UUID) -> list[ContentRevision]:
        return list(
            self.db.scalars(
                select(ContentRevision)
                .where(ContentRevision.content_item_id == item_id)
                .order_by(ContentRevision.version)
            )
        )

    def snapshot(
        self,
        item: ContentItem,
        *,
        quality_status: str | None = None,
        feedback: str | None = None,
    ) -> ContentRevision:
        version = int(
            self.db.scalar(
                select(func.max(ContentRevision.version)).where(ContentRevision.content_item_id == item.id)
            )
            or 0
        ) + 1
        revision = ContentRevision(
            content_item_id=item.id,
            version=version,
            title=item.title,
            body=item.body,
            structured_output=item.structured_output or {},
            quality_status=quality_status,
            feedback=feedback,
            prompt_name=item.prompt_name,
            prompt_version=item.prompt_version,
            model=item.generation_model,
        )
        self.db.add(revision)
        self.db.flush()
        return revision

    # ------------------------------------------------------------- revisions

    def request_revision(
        self,
        item_id: uuid.UUID,
        *,
        feedback: str,
        actor: str = "system",
        workflow_run_id: uuid.UUID | None = None,
    ) -> ContentItem:
        """Snapshot the current version and regenerate with feedback.

        Bounded: raises ``BusinessRuleError`` once ``CONTENT_MAX_REVISIONS``
        automatic revisions have been used for this item.
        """

        item = self.content.get_item(item_id)
        if item is None:
            raise NotFoundError("Content item not found")
        if item.status in {ContentItemStatus.APPROVED.value, ContentItemStatus.REJECTED.value}:
            raise BusinessRuleError("Content with a final human decision cannot be revised automatically.")
        if item.status not in REVISIONABLE_STATUSES:
            raise BusinessRuleError(
                "Only generated, checked, in-review or failed content can be revised.",
                details={"status": item.status},
            )
        if not feedback or not feedback.strip():
            raise BusinessRuleError("Revision feedback must not be empty.")

        max_revisions = self.settings.content_max_revisions
        if (item.revision_count or 0) >= max_revisions:
            raise BusinessRuleError(
                f"The maximum of {max_revisions} automatic revisions has been reached; "
                "edit the content manually or reject it.",
                details={"revision_count": item.revision_count, "max_revisions": max_revisions},
            )

        latest_check = self.content.latest_quality_check(item.id)
        quality_status = latest_check.status if latest_check is not None else None

        self.snapshot(item, quality_status=quality_status, feedback=feedback.strip())

        topic = item.topic
        channel = ContentChannel(item.channel)
        category = topic.category if topic else None
        category_slug = category.slug if category else ""
        writer = build_writer(
            channel=channel,
            category_slug=category_slug,
            content_profile=category.content_profile if category else None,
            llm_provider=self._llm_provider(),
            settings=self.settings,
        )
        brief = self._brief_for(item, topic)
        context = WriterContext(
            topic_id=topic.id,
            topic_title=topic.title,
            category_slug=category_slug,
            category_name=category.name if category else category_slug,
            brief=self._brief_context(topic, brief),
            metadata={
                "revision": {
                    "attempt": (item.revision_count or 0) + 1,
                    "max": max_revisions,
                    "feedback": feedback.strip(),
                    "previous_title": item.title,
                    "previous_body_excerpt": (item.body or "")[:1000],
                    "quality_status": quality_status,
                }
            },
        )

        generated = writer.generate(context)
        item.title = generated.title
        item.body = generated.body
        item.structured_output = generated.structured_output
        item.prompt_name = generated.prompt_name
        item.prompt_version = generated.prompt_version
        item.generation_model = generated.model
        item.generation_provider = generated.provider
        item.token_usage = generated.token_usage
        item.content_hash = hashlib.sha256(f"{generated.title}\n{generated.body}".encode()).hexdigest()
        item.status = ContentItemStatus.GENERATED.value
        item.error_message = None
        item.revision_count = (item.revision_count or 0) + 1

        self.audit.add(
            event_type="content_revision",
            entity_type="content_item",
            entity_id=item.id,
            actor=actor,
            details={
                "revision_count": item.revision_count,
                "max_revisions": max_revisions,
                "feedback": feedback.strip()[:500],
            },
        )
        self.db.commit()
        refresh_package_statuses(self.db, item.discovery_cycle_id)
        self.db.commit()
        return item

    # --------------------------------------------------------------- helpers

    def _llm_provider(self):
        from app.providers.llm import build_llm_provider

        return build_llm_provider(self.settings)

    def _brief_for(self, item: ContentItem, topic) -> ResearchBrief:
        if item.research_brief_id:
            brief = self.db.get(ResearchBrief, item.research_brief_id)
            if brief is not None:
                return brief
        brief = self.research.latest_brief_for_topic(item.topic_id)
        if brief is None:
            raise BusinessRuleError("The content item has no research brief to regenerate from.")
        return brief

    @staticmethod
    def _brief_context(topic, brief: ResearchBrief):
        from app.services.content import ContentGenerationService

        return ContentGenerationService._brief_context(topic, brief)

    def summary(self, item_id: uuid.UUID) -> dict[str, Any]:
        revisions = self.list_revisions(item_id)
        return {
            "revision_count": len(revisions),
            "versions": [
                {
                    "version": revision.version,
                    "quality_status": revision.quality_status,
                    "feedback": revision.feedback,
                    "created_at": revision.created_at.isoformat(),
                }
                for revision in revisions
            ],
        }


__all__ = ["RevisionService"]
