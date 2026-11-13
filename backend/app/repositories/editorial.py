"""Persistence for approvals and editorial selections."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.discovery import Topic
from app.models.editorial import ContentSelection, TopicApproval


class TopicApprovalRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, topic_id: uuid.UUID) -> TopicApproval | None:
        return self.db.scalar(select(TopicApproval).where(TopicApproval.topic_id == topic_id))

    def list_for_cycle(self, cycle_id: uuid.UUID) -> list[TopicApproval]:
        return list(
            self.db.scalars(
                select(TopicApproval)
                .join(Topic, Topic.id == TopicApproval.topic_id)
                .where(Topic.discovery_cycle_id == cycle_id)
                .options(selectinload(TopicApproval.topic))
                .order_by(TopicApproval.reviewed_at)
            )
        )


class ContentSelectionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def list_for_cycle(self, cycle_id: uuid.UUID, selection_type: str) -> list[ContentSelection]:
        return list(
            self.db.scalars(
                select(ContentSelection)
                .where(
                    ContentSelection.discovery_cycle_id == cycle_id,
                    ContentSelection.selection_type == selection_type,
                )
                .options(
                    selectinload(ContentSelection.topic),
                    selectinload(ContentSelection.category),
                )
                .order_by(ContentSelection.selected_at)
            )
        )

    def list_submitted(self, cycle_id: uuid.UUID) -> list[ContentSelection]:
        return list(
            self.db.scalars(
                select(ContentSelection)
                .where(
                    ContentSelection.discovery_cycle_id == cycle_id,
                    ContentSelection.is_submitted.is_(True),
                )
                .options(selectinload(ContentSelection.topic))
            )
        )

    def list_for_topics(
        self, topic_ids: Sequence[uuid.UUID], selection_type: str | None = None
    ) -> list[ContentSelection]:
        if not topic_ids:
            return []
        stmt = select(ContentSelection).where(ContentSelection.topic_id.in_(list(topic_ids)))
        if selection_type:
            stmt = stmt.where(ContentSelection.selection_type == selection_type)
        return list(self.db.scalars(stmt))

    def delete_draft(self, cycle_id: uuid.UUID, selection_type: str) -> None:
        for selection in self.list_for_cycle(cycle_id, selection_type):
            if not selection.is_submitted:
                self.db.delete(selection)
        self.db.flush()

    def add(self, selection: ContentSelection) -> ContentSelection:
        self.db.add(selection)
        self.db.flush()
        return selection
