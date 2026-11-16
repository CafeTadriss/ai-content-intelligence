"""Runtime limit overrides for discovery, selections and content processes."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.domain.rules import (
    APPROVAL_TARGET_ACADEMIC,
    APPROVAL_TARGET_AI,
    DISCOVERY_TARGET_ACADEMIC,
    DISCOVERY_TARGET_AI,
    LONG_FORM_TARGET_ACADEMIC,
    LONG_FORM_TARGET_AI,
    REELS_TARGET_ACADEMIC,
    REELS_TARGET_AI,
)

logger = logging.getLogger(__name__)

DEFAULT_LIMITS: dict[str, int] = {
    "discovery_target_ai": DISCOVERY_TARGET_AI,
    "discovery_target_academic": DISCOVERY_TARGET_ACADEMIC,
    "discovery_results_per_keyword": 5,
    "discovery_max_queries_per_category": 40,
    "approval_target_ai": APPROVAL_TARGET_AI,
    "approval_target_academic": APPROVAL_TARGET_ACADEMIC,
    "reels_target_ai": REELS_TARGET_AI,
    "reels_target_academic": REELS_TARGET_ACADEMIC,
    "long_form_target_ai": LONG_FORM_TARGET_AI,
    "long_form_target_academic": LONG_FORM_TARGET_ACADEMIC,
    "discovery_processes": 2,
    "content_processes": 2,
}

LIMIT_BOUNDS: dict[str, tuple[int, int]] = {
    "discovery_target_ai": (1, 500),
    "discovery_target_academic": (1, 500),
    "discovery_results_per_keyword": (1, 20),
    "discovery_max_queries_per_category": (1, 200),
    "approval_target_ai": (1, 250),
    "approval_target_academic": (1, 250),
    "reels_target_ai": (1, 250),
    "reels_target_academic": (1, 250),
    "long_form_target_ai": (1, 250),
    "long_form_target_academic": (1, 250),
    "discovery_processes": (1, 8),
    "content_processes": (1, 8),
}


class RuntimeSettingsService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_limits(self) -> dict[str, int]:
        limits = dict(DEFAULT_LIMITS)
        try:
            from app.models.settings import RuntimeSetting

            for row in self.db.query(RuntimeSetting).all():
                if row.key in limits and isinstance(row.value, int):
                    limits[row.key] = int(row.value)
        except Exception as exc:
            logger.debug("runtime_settings_unavailable", extra={"extra_fields": {"error": type(exc).__name__}})
            self.db.rollback()
        return limits

    def get(self, key: str) -> int:
        return self.get_limits().get(key, DEFAULT_LIMITS.get(key, 0))

    def update_limits(self, values: dict[str, Any]) -> dict[str, int]:
        from app.models.settings import RuntimeSetting

        for key, value in values.items():
            if key not in DEFAULT_LIMITS:
                continue
            low, high = LIMIT_BOUNDS[key]
            if not isinstance(value, int) or not (low <= value <= high):
                raise ValueError(f"{key} must be an integer between {low} and {high}")
            row = self.db.get(RuntimeSetting, key)
            if row is None:
                self.db.add(RuntimeSetting(key=key, value=value))
            else:
                row.value = value
        self.db.commit()
        return self.get_limits()

    # -- typed helpers used by services -----------------------------------

    def approval_targets(self) -> dict[str, int]:
        limits = self.get_limits()
        return {"ai": limits["approval_target_ai"], "academic": limits["approval_target_academic"]}

    def selection_targets(self, selection_type: str) -> dict[str, int]:
        limits = self.get_limits()
        if selection_type == "reels":
            return {"ai": limits["reels_target_ai"], "academic": limits["reels_target_academic"]}
        return {"ai": limits["long_form_target_ai"], "academic": limits["long_form_target_academic"]}


__all__ = ["DEFAULT_LIMITS", "LIMIT_BOUNDS", "RuntimeSettingsService"]
