"""Reels and shared Long-form selection rules.

Long-form is a single selection shared by Blog and YouTube. There is no
channel-specific selection table and no way for an API caller to submit
separate Blog/YouTube topic sets.
"""

from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError, ConflictError, NotFoundError
from app.domain.rules import (
    LONG_FORM_TARGET_ACADEMIC,
    LONG_FORM_TARGET_AI,
    REELS_TARGET_ACADEMIC,
    REELS_TARGET_AI,
)
from app.models.content import ContentItem
from app.models.discovery import Topic
from app.models.editorial import ContentSelection
from app.models.enums import ContentChannel, SelectionType, TopicStatus
from app.repositories.discovery import DiscoveryCycleRepository, TopicRepository
from app.repositories.editorial import ContentSelectionRepository
from app.schemas.selections import (
    SelectedTopicRead,
    SelectionRead,
    SelectionValidationRead,
)
from app.services.runtime_settings import RuntimeSettingsService

SELECTION_TARGETS: dict[str, dict[str, int]] = {
    SelectionType.REELS.value: {
        "ai": REELS_TARGET_AI,
        "academic": REELS_TARGET_ACADEMIC,
    },
    SelectionType.LONG_FORM.value: {
        "ai": LONG_FORM_TARGET_AI,
        "academic": LONG_FORM_TARGET_ACADEMIC,
    },
}

_LOCKED_CHANNELS = {
    SelectionType.REELS.value: [ContentChannel.INSTAGRAM_REELS.value],
    SelectionType.LONG_FORM.value: [
        ContentChannel.BLOG.value,
        ContentChannel.YOUTUBE.value,
    ],
}


@dataclass
class SelectionValidation:
    selection_type: str
    selected: dict[str, int]
    targets: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def total_selected(self) -> int:
        return sum(self.selected.values())

    @property
    def valid(self) -> bool:
        return not self.errors

    def as_read(self, *, submitted: bool = False) -> SelectionValidationRead:
        return SelectionValidationRead(
            selection_type=self.selection_type,
            valid=self.valid,
            submitted=submitted,
            required=dict(self.targets or SELECTION_TARGETS[self.selection_type]),
            selected=dict(self.selected),
            total_selected=self.total_selected,
            errors=self.errors,
            warnings=self.warnings,
        )


class SelectionService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.cycles = DiscoveryCycleRepository(db)
        self.topics = TopicRepository(db)
        self.selections = ContentSelectionRepository(db)
        self.runtime = RuntimeSettingsService(db)

    def _targets(self, selection_type: str) -> dict[str, int]:
        try:
            return self.runtime.selection_targets(selection_type)
        except Exception:
            return dict(SELECTION_TARGETS[selection_type])

    def get(self, cycle_id: uuid.UUID, selection_type: str) -> SelectionRead:
        self._ensure_cycle(cycle_id)
        self._validate_type(selection_type)
        rows = self.selections.list_for_cycle(cycle_id, selection_type)
        topics = [
            SelectedTopicRead(
                id=row.topic.id,
                title=row.topic.title,
                category_id=row.category_id,
                category_slug=row.category.slug if row.category else "",
                overall_score=row.topic.overall_score,
                long_form_suitability=row.topic.long_form_suitability,
                status=row.topic.status,
            )
            for row in rows
        ]
        by_category = Counter(topic.category_slug for topic in topics)
        targets = self._targets(selection_type)
        return SelectionRead(
            cycle_id=cycle_id,
            selection_type=selection_type,
            submitted=bool(rows) and all(row.is_submitted for row in rows),
            required=dict(targets),
            selected={slug: by_category.get(slug, 0) for slug in targets},
            total_selected=len(topics),
            topics=topics,
            selected_at=rows[0].selected_at if rows else None,
        )

    def validate(self, cycle_id: uuid.UUID, selection_type: str, topic_ids: list[uuid.UUID]) -> SelectionValidation:
        cycle = self._ensure_cycle(cycle_id)
        self._validate_type(selection_type)
        targets = self._targets(selection_type)
        errors: list[str] = []
        warnings: list[str] = []

        if len(set(topic_ids)) != len(topic_ids):
            errors.append("The selection contains duplicate topics.")

        cycle_topics = self.topics.list_for_cycle(cycle_id)
        topic_by_id = {topic.id: topic for topic in cycle_topics}
        selected_topics: list[Topic] = []
        for topic_id in set(topic_ids):
            topic = topic_by_id.get(topic_id)
            if topic is None:
                errors.append(f"Topic {topic_id} does not belong to this cycle.")
                continue
            if topic.status != TopicStatus.APPROVED.value:
                errors.append(f"Topic '{topic.title}' is not approved and cannot be selected.")
                continue
            selected_topics.append(topic)

        counts: Counter[str] = Counter(
            topic.category.slug if topic.category else "unknown" for topic in selected_topics
        )
        selected = {slug: counts.get(slug, 0) for slug in targets}

        for slug, target in targets.items():
            actual = selected[slug]
            if actual > target:
                errors.append(f"Category '{slug}' allows at most {target} selections; {actual} are selected.")
            elif actual < target and selection_type in {
                SelectionType.REELS.value,
                SelectionType.LONG_FORM.value,
            }:
                warnings.append(
                    f"Category '{slug}' requires exactly {target} selections; {target - actual} more are needed."
                )

        # Submissions must be exact; the same validator is used by submit.
        if not errors:
            for slug, target in targets.items():
                if selected[slug] != target:
                    errors.append(
                        f"Category '{slug}' requires exactly {target} selections; {selected[slug]} are selected."
                    )

        if len(topic_ids) > sum(targets.values()):
            errors.append(f"A maximum of {sum(targets.values())} topics can be selected for {selection_type}.")

        if self._has_started_generation(cycle_id, selection_type):
            warnings.append(
                "Content generation has already started for this selection; "
                "changes are locked until the cycle is reset."
            )

        if cycle.status not in ("completed", "partial"):
            warnings.append("Discovery has not completed for this cycle yet.")

        return SelectionValidation(
            selection_type=selection_type,
            selected=selected,
            targets=targets,
            errors=errors,
            warnings=warnings,
        )

    def save_draft(self, cycle_id: uuid.UUID, selection_type: str, topic_ids: list[uuid.UUID]) -> SelectionRead:
        self._ensure_cycle(cycle_id)
        self._validate_type(selection_type)
        self._ensure_not_locked(cycle_id, selection_type)

        cycle_topics = {topic.id: topic for topic in self.topics.list_for_cycle(cycle_id)}
        targets = self._targets(selection_type)
        for topic_id in set(topic_ids):
            topic = cycle_topics.get(topic_id)
            if topic is None:
                raise BusinessRuleError(f"Topic {topic_id} does not belong to this cycle.")
            if topic.status != TopicStatus.APPROVED.value:
                raise BusinessRuleError(f"Topic '{topic.title}' is not approved and cannot be selected.")

        if len(set(topic_ids)) != len(topic_ids):
            raise BusinessRuleError("The selection contains duplicate topics.")

        counts: Counter[str] = Counter(cycle_topics[topic_id].category.slug for topic_id in set(topic_ids))
        for slug, limit in targets.items():
            if counts.get(slug, 0) > limit:
                raise BusinessRuleError(f"Category '{slug}' allows at most {limit} selections.")

        self._replace(cycle_id, selection_type, topic_ids, submitted=False)
        self.db.commit()
        return self.get(cycle_id, selection_type)

    def submit(self, cycle_id: uuid.UUID, selection_type: str, topic_ids: list[uuid.UUID]) -> SelectionRead:
        self._ensure_cycle(cycle_id)
        self._validate_type(selection_type)
        self._ensure_not_locked(cycle_id, selection_type)
        validation = self.validate(cycle_id, selection_type, topic_ids)
        if not validation.valid:
            raise BusinessRuleError(
                f"Invalid {selection_type} selection",
                details={
                    "errors": validation.errors,
                    "selected": validation.selected,
                    "required": self._targets(selection_type),
                },
            )
        self._replace(cycle_id, selection_type, topic_ids, submitted=True)
        self.db.commit()
        return self.get(cycle_id, selection_type)

    def _replace(
        self,
        cycle_id: uuid.UUID,
        selection_type: str,
        topic_ids: list[uuid.UUID],
        *,
        submitted: bool,
    ) -> None:
        cycle_topics = {topic.id: topic for topic in self.topics.list_for_cycle(cycle_id)}
        for row in self.selections.list_for_cycle(cycle_id, selection_type):
            self.db.delete(row)
        self.db.flush()
        for topic_id in topic_ids:
            topic = cycle_topics[topic_id]
            self.selections.add(
                ContentSelection(
                    topic_id=topic.id,
                    discovery_cycle_id=cycle_id,
                    selection_type=selection_type,
                    category_id=topic.category_id,
                    is_submitted=submitted,
                )
            )

    def _ensure_cycle(self, cycle_id: uuid.UUID):  # type: ignore[no-untyped-def]
        cycle = self.cycles.get(cycle_id)
        if cycle is None:
            raise NotFoundError("Discovery cycle not found")
        return cycle

    @staticmethod
    def _validate_type(selection_type: str) -> None:
        if selection_type not in SELECTION_TARGETS:
            raise NotFoundError(f"Unknown selection type: {selection_type}")

    def _has_started_generation(self, cycle_id: uuid.UUID, selection_type: str) -> bool:
        count = self.db.scalar(
            select(func.count())
            .select_from(ContentItem)
            .where(
                ContentItem.discovery_cycle_id == cycle_id,
                ContentItem.channel.in_(_LOCKED_CHANNELS[selection_type]),
            )
        )
        return bool(count)

    def _ensure_not_locked(self, cycle_id: uuid.UUID, selection_type: str) -> None:
        if self._has_started_generation(cycle_id, selection_type):
            raise ConflictError(
                "Content generation has started for this selection. "
                "Selections are locked to protect the weekly output invariant."
            )
