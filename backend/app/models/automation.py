"""Automation policies: which low-risk pipeline transitions run automatically.

Every row is an explicit, admin-controlled opt-in. With no rows (the shipped
default) the pipeline behaves exactly like the pre-automation baseline: every
stage is started by a human action. Human gates — topic approval, content
selections, content review and publishing approval — are never automated and
are therefore not represented here at all.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

SELECTIONS_TO_GENERATION = "selections_to_generation"
GENERATION_TO_QUALITY = "generation_to_quality"

KNOWN_TRANSITIONS: tuple[str, ...] = (SELECTIONS_TO_GENERATION, GENERATION_TO_QUALITY)


class AutomationPolicy(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """One opt-in switch per automated pipeline transition.

    The ``transition`` key is unique; the service layer treats a missing row as
    ``enabled=False`` so an empty table is the safe, pre-automation baseline.
    """

    __tablename__ = "automation_policies"
    __table_args__ = (Index("ix_automation_policies_transition", "transition", unique=True),)

    transition: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String(120))


__all__ = [
    "GENERATION_TO_QUALITY",
    "KNOWN_TRANSITIONS",
    "SELECTIONS_TO_GENERATION",
    "AutomationPolicy",
]
