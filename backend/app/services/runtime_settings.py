"""Runtime limit overrides for discovery, selections and content processes."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.rules import (
    APPROVAL_TARGET_ACADEMIC,
    APPROVAL_TARGET_AI,
    DISCOVERY_TARGET_ACADEMIC,
    DISCOVERY_TARGET_AI,
    LONG_FORM_TARGET_ACADEMIC,
    LONG_FORM_TARGET_AI,
    REELS_TARGET_ACADEMIC,
    REELS_TARGET_AI,
    RESEARCH_MAX_SUPPLEMENTARY_QUERIES,
)
from app.models.catalog import Category

logger = logging.getLogger(__name__)


def _deployment_default(setting_name: str, fallback: int) -> int:
    """Seed a runtime default from the deployment's env-derived settings.

    Reading happens once at import time; if settings are unavailable for any
    reason the shipped fallback wins, so imports never fail.
    """
    try:
        return int(getattr(get_settings(), setting_name, fallback))
    except Exception:
        return fallback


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
    # Defaults for user-created categories. AI and Academic keep their
    # dedicated keys above; every other category uses these values.
    "discovery_target_default": DISCOVERY_TARGET_AI,
    "approval_target_default": APPROVAL_TARGET_AI,
    "reels_target_default": REELS_TARGET_AI,
    "long_form_target_default": LONG_FORM_TARGET_AI,
    "discovery_processes": 2,
    "content_processes": 2,
    # Phase 5: gap-closing supplementary searches per research run (0 = off).
    "research_max_supplementary_queries": RESEARCH_MAX_SUPPLEMENTARY_QUERIES,
    # Phase 9: search budget (0 = search disabled) and cache TTL join the
    # runtime-editable set. The deployment's env value seeds the default so
    # behavior is unchanged until an admin overrides it at runtime.
    "search_max_credits_per_run": _deployment_default("search_max_credits_per_run", 20),
    "source_cache_ttl_days": _deployment_default("source_cache_ttl_days", 30),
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
    "discovery_target_default": (1, 500),
    "approval_target_default": (1, 250),
    "reels_target_default": (1, 250),
    "long_form_target_default": (1, 250),
    "discovery_processes": (1, 8),
    "content_processes": (1, 8),
    "research_max_supplementary_queries": (0, 20),
    "search_max_credits_per_run": (0, 500),
    "source_cache_ttl_days": (1, 365),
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
            # Phase 9: unknown keys are rejected, never silently skipped —
            # the API schema is generated from LIMIT_BOUNDS, and this is the
            # second line of defense for direct service callers.
            if key not in DEFAULT_LIMITS:
                raise ValueError(f"Unknown runtime limit: {key}")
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

    def category_slugs(self) -> list[str]:
        """Active category slugs in a stable, human-friendly order."""
        try:
            rows = (
                self.db.query(Category.slug)
                .filter(Category.is_active.is_(True))
                .order_by(Category.created_at, Category.slug)
                .all()
            )
            slugs = [row[0] for row in rows if row[0]]
            if slugs:
                return slugs
        except Exception:
            self.db.rollback()
        return ["ai", "academic"]

    def _category_targets(self, prefix: str, specific: dict[str, str]) -> dict[str, int]:
        limits = self.get_limits()
        default = limits[f"{prefix}_default"]
        targets: dict[str, int] = {}
        for slug in self.category_slugs():
            key = specific.get(slug)
            targets[slug] = limits[key] if key and key in limits else default
        return targets

    def discovery_targets(self) -> dict[str, int]:
        return self._category_targets(
            "discovery_target",
            {
                "ai": "discovery_target_ai",
                "academic": "discovery_target_academic",
            },
        )

    def approval_targets(self) -> dict[str, int]:
        return self._category_targets(
            "approval_target",
            {
                "ai": "approval_target_ai",
                "academic": "approval_target_academic",
            },
        )

    def selection_targets(self, selection_type: str) -> dict[str, int]:
        prefix = "reels_target" if selection_type == "reels" else "long_form_target"
        return self._category_targets(
            prefix,
            {
                "ai": f"{prefix}_ai",
                "academic": f"{prefix}_academic",
            },
        )


__all__ = ["DEFAULT_LIMITS", "LIMIT_BOUNDS", "RuntimeSettingsService"]
