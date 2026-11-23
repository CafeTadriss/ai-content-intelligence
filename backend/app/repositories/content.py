"""Persistence for content packages, items and quality checks."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.content import ContentItem, ContentPackage, PromptTemplate, QualityCheck
from app.models.discovery import Topic
from app.models.enums import ContentItemStatus


class ContentRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------ packages

    def get_package(self, package_id: uuid.UUID) -> ContentPackage | None:
        return self.db.get(ContentPackage, package_id)

    def get_package_for_topic(self, topic_id: uuid.UUID) -> ContentPackage | None:
        return self.db.scalar(
            select(ContentPackage)
            .where(ContentPackage.topic_id == topic_id)
            .options(selectinload(ContentPackage.items))
        )

    def list_packages(
        self,
        cycle_id: uuid.UUID,
        *,
        category_ids: list[uuid.UUID] | None = None,
    ) -> list[ContentPackage]:
        filters = [Topic.discovery_cycle_id == cycle_id]
        if category_ids is not None:
            filters.append(Topic.category_id.in_(category_ids))
        return list(
            self.db.scalars(
                select(ContentPackage)
                .join(Topic, Topic.id == ContentPackage.topic_id)
                .where(*filters)
                .options(
                    selectinload(ContentPackage.items),
                    selectinload(ContentPackage.topic).selectinload(Topic.category),
                    selectinload(ContentPackage.research_brief),
                )
                .order_by(ContentPackage.created_at)
            )
        )

    def add_package(self, package: ContentPackage) -> ContentPackage:
        self.db.add(package)
        self.db.flush()
        return package

    # --------------------------------------------------------------- items

    def get_item(self, item_id: uuid.UUID) -> ContentItem | None:
        return self.db.scalar(
            select(ContentItem)
            .where(ContentItem.id == item_id)
            .options(
                selectinload(ContentItem.topic).selectinload(Topic.category),
                selectinload(ContentItem.research_brief),
                selectinload(ContentItem.quality_checks),
            )
        )

    def get_item_for_package_channel(self, package_id: uuid.UUID, channel: str) -> ContentItem | None:
        return self.db.scalar(
            select(ContentItem).where(
                ContentItem.content_package_id == package_id,
                ContentItem.channel == channel,
            )
        )

    def list_items(
        self,
        *,
        cycle_id: uuid.UUID,
        channel: str | None = None,
        category_slug: str | None = None,
        category_ids: Sequence[uuid.UUID] | None = None,
        status: str | None = None,
        topic_id: uuid.UUID | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> tuple[list[ContentItem], int]:
        filters = [ContentItem.discovery_cycle_id == cycle_id]
        if channel:
            filters.append(ContentItem.channel == channel)
        if status:
            filters.append(ContentItem.status == status)
        if topic_id:
            filters.append(ContentItem.topic_id == topic_id)
        if category_ids is not None:
            filters.append(Topic.category_id.in_(list(category_ids)))
        stmt = (
            select(ContentItem)
            .join(Topic, Topic.id == ContentItem.topic_id)
            .where(*filters)
            .options(
                selectinload(ContentItem.topic).selectinload(Topic.category),
                selectinload(ContentItem.research_brief),
                selectinload(ContentItem.quality_checks),
            )
            .order_by(ContentItem.created_at)
        )
        if category_slug:
            stmt = stmt.where(Topic.category.has(slug=category_slug))
        total = int(self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
        return list(self.db.scalars(stmt.limit(limit).offset(offset))), total

    def list_cycle_items(self, cycle_id: uuid.UUID) -> list[ContentItem]:
        return list(
            self.db.scalars(
                select(ContentItem)
                .where(ContentItem.discovery_cycle_id == cycle_id)
                .options(selectinload(ContentItem.topic).selectinload(Topic.category))
                .order_by(ContentItem.channel, ContentItem.created_at)
            )
        )

    def count_by_channel(self, cycle_id: uuid.UUID) -> dict[str, int]:
        stmt = (
            select(ContentItem.channel, func.count(ContentItem.id))
            .where(ContentItem.discovery_cycle_id == cycle_id)
            .group_by(ContentItem.channel)
        )
        return {channel: int(count) for channel, count in self.db.execute(stmt)}

    def count_by_channel_status(self, cycle_id: uuid.UUID) -> dict[str, dict[str, int]]:
        stmt = (
            select(ContentItem.channel, ContentItem.status, func.count(ContentItem.id))
            .where(ContentItem.discovery_cycle_id == cycle_id)
            .group_by(ContentItem.channel, ContentItem.status)
        )
        result: dict[str, dict[str, int]] = {}
        for channel, status, count in self.db.execute(stmt):
            result.setdefault(channel, {})[status] = int(count)
        return result

    def pending_items(self, cycle_id: uuid.UUID) -> list[ContentItem]:
        return list(
            self.db.scalars(
                select(ContentItem).where(
                    ContentItem.discovery_cycle_id == cycle_id,
                    ContentItem.status.in_(
                        [
                            ContentItemStatus.PENDING.value,
                            ContentItemStatus.GENERATING.value,
                            ContentItemStatus.GENERATED.value,
                        ]
                    ),
                )
            )
        )

    def add_item(self, item: ContentItem) -> ContentItem:
        self.db.add(item)
        self.db.flush()
        return item

    def status_counts(self, cycle_id: uuid.UUID) -> dict[str, int]:
        stmt = (
            select(ContentItem.status, func.count(ContentItem.id))
            .where(ContentItem.discovery_cycle_id == cycle_id)
            .group_by(ContentItem.status)
        )
        return {status: int(count) for status, count in self.db.execute(stmt)}

    # ------------------------------------------------------------ quality

    def add_quality_check(self, check: QualityCheck) -> QualityCheck:
        self.db.add(check)
        self.db.flush()
        return check

    def latest_quality_check(self, item_id: uuid.UUID) -> QualityCheck | None:
        return self.db.scalar(
            select(QualityCheck)
            .where(QualityCheck.content_item_id == item_id)
            .order_by(QualityCheck.created_at.desc())
            .limit(1)
        )

    def list_quality_checks(self, item_id: uuid.UUID) -> list[QualityCheck]:
        return list(
            self.db.scalars(
                select(QualityCheck)
                .where(QualityCheck.content_item_id == item_id)
                .order_by(QualityCheck.created_at.desc())
            )
        )

    def list_quality_checks_for_cycle(self, cycle_id: uuid.UUID) -> list[QualityCheck]:
        return list(
            self.db.scalars(
                select(QualityCheck)
                .join(ContentItem, ContentItem.id == QualityCheck.content_item_id)
                .where(ContentItem.discovery_cycle_id == cycle_id)
                .options(selectinload(QualityCheck.content_item))
                .order_by(QualityCheck.created_at.desc())
            )
        )

    # ------------------------------------------------------------ prompts

    def list_prompt_templates(self) -> list[PromptTemplate]:
        return list(
            self.db.scalars(
                select(PromptTemplate).order_by(PromptTemplate.channel, PromptTemplate.name, PromptTemplate.version)
            )
        )

    def get_prompt_template(self, name: str, version: int) -> PromptTemplate | None:
        return self.db.scalar(
            select(PromptTemplate).where(
                PromptTemplate.name == name,
                PromptTemplate.version == version,
            )
        )

    def add_prompt_template(self, template: PromptTemplate) -> PromptTemplate:
        self.db.add(template)
        self.db.flush()
        return template

    def items_by_ids(self, item_ids: Sequence[uuid.UUID]) -> list[ContentItem]:
        if not item_ids:
            return []
        return list(self.db.scalars(select(ContentItem).where(ContentItem.id.in_(list(item_ids)))))
