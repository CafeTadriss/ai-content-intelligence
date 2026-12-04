"""Automation policy service (policy-driven orchestration).

Low-risk stage transitions are **on by default** (full automation): once a
human gate is completed, the next mechanical stage starts without an extra
click. A row in ``automation_policies`` can still turn an individual
transition off; an absent row means enabled.

Human gates — topic approval, editorial selections, content review and
publishing approval — are deliberately absent from this catalog: they can
never be automated.
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessRuleError
from app.models.automation import (
    GENERATION_TO_QUALITY,
    KNOWN_TRANSITIONS,
    SELECTIONS_TO_GENERATION,
    AutomationPolicy,
)
from app.repositories.intelligence import AuditRepository

logger = logging.getLogger(__name__)

TRANSITION_CATALOG: dict[str, dict[str, str]] = {
    SELECTIONS_TO_GENERATION: {
        "label": "Auto-start content generation after selections are submitted",
        "description": (
            "When the last pending editorial selection is submitted, a content "
            "generation workflow is enqueued automatically. Human review of the "
            "generated items is still required."
        ),
    },
    GENERATION_TO_QUALITY: {
        "label": "Auto-start quality check after content generation",
        "description": (
            "When content generation finishes, the deterministic quality check "
            "workflow is enqueued automatically. Failed checks never block or "
            "auto-approve anything; review stays human."
        ),
    },
}

# Static note surfaced through the API and the admin UI.
HUMAN_GATES_NOTE = (
    "دروازه‌های انسانی (تأیید موضوع، انتخاب سرمقاله‌ای، بازبینی محتوا و تأیید انتشار) "
    "هرگز به‌صورت خودکار اجرا نمی‌شوند؛ خودکارسازی فقط گذارهای کم‌ریسک بین این دروازه‌ها را پوشش می‌دهد."
)


class AutomationPolicyService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------ read

    def list_policies(self) -> list[AutomationPolicy]:
        return list(self.db.scalars(select(AutomationPolicy)))

    def snapshot(self) -> list[dict[str, object]]:
        """Full catalog for the API: one entry per known transition."""
        rows = {row.transition: row for row in self.list_policies()}
        items: list[dict[str, object]] = []
        for transition in KNOWN_TRANSITIONS:
            row = rows.get(transition)
            meta = TRANSITION_CATALOG[transition]
            items.append(
                {
                    "transition": transition,
                    "label": meta["label"],
                    "description": meta["description"],
                    "enabled": bool(row.enabled) if row else True,
                    "updated_by": row.updated_by if row else None,
                    "updated_at": row.updated_at if row else None,
                }
            )
        return items

    def is_enabled(self, transition: str) -> bool:
        if transition not in KNOWN_TRANSITIONS:
            return False
        row = self.db.scalar(select(AutomationPolicy).where(AutomationPolicy.transition == transition))
        return bool(row.enabled) if row else True

    # ----------------------------------------------------------------- write

    def set_enabled(self, transition: str, *, enabled: bool, updated_by: str | None = None) -> AutomationPolicy:
        if transition not in KNOWN_TRANSITIONS:
            raise BusinessRuleError(f"Unknown automation transition '{transition}'")
        row = self.db.scalar(select(AutomationPolicy).where(AutomationPolicy.transition == transition))
        if row is None:
            row = AutomationPolicy(transition=transition, enabled=enabled, updated_by=updated_by)
            self.db.add(row)
        else:
            row.enabled = enabled
            row.updated_by = updated_by
        self.db.flush()
        return row

    # --------------------------------------------------------------- auditing

    def record_transition(
        self,
        transition: str,
        *,
        cycle_id: uuid.UUID | None,
        from_workflow_id: uuid.UUID | None = None,
        to_workflow_id: uuid.UUID | None = None,
        extra: dict[str, object] | None = None,
    ) -> None:
        """Append an immutable audit row for an automatic transition.

        Never raises: orchestration must not fail because auditing failed.
        """
        try:
            AuditRepository(self.db).add(
                event_type="automation.transition",
                entity_type="discovery_cycle",
                entity_id=cycle_id,
                actor="system",
                details={
                    "transition": transition,
                    "from_workflow_id": str(from_workflow_id) if from_workflow_id else None,
                    "to_workflow_id": str(to_workflow_id) if to_workflow_id else None,
                    **(extra or {}),
                },
            )
        except Exception:
            self.db.rollback()
            logger.exception(
                "automation_transition_audit_failed",
                extra={"extra_fields": {"transition": transition}},
            )


__all__ = [
    "GENERATION_TO_QUALITY",
    "HUMAN_GATES_NOTE",
    "KNOWN_TRANSITIONS",
    "SELECTIONS_TO_GENERATION",
    "TRANSITION_CATALOG",
    "AutomationPolicyService",
]
