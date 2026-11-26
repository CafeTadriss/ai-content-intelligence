"""Writer, prompt and runtime-limit configuration endpoints."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, create_model
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin
from app.core.config import get_settings
from app.prompts import WRITERS_ROOT, read_writer_prompt
from app.services.runtime_settings import LIMIT_BOUNDS, RuntimeSettingsService

router = APIRouter(tags=["writer-config"])

WRITER_PROMPTS = [
    ("telegram_ai", "telegram", "ai", ["system_v1.md", "ai_guideline_v1.md", "template_v1.md", "user_v1.md"]),
    (
        "telegram_academic",
        "telegram",
        "academic",
        ["system_v1.md", "academic_guideline_v1.md", "template_v1.md", "user_v1.md"],
    ),
    ("reels", "instagram_reels", None, ["system_v1.md", "guideline_v1.md", "template_v1.md", "user_v1.md"]),
    ("blog", "blog", None, ["system_v1.md", "guideline_v1.md", "template_v1.md", "user_v1.md"]),
    ("youtube", "youtube", None, ["system_v1.md", "guideline_v1.md", "template_v1.md", "user_v1.md"]),
]


class PromptFileRead(BaseModel):
    path: str
    checksum: str
    characters: int


class WriterConfigRead(BaseModel):
    prompt_name: str
    channel: str
    category: str | None
    prompt_version: int
    provider: str
    model: str
    temperature: float
    max_output_tokens: int
    prompt_files: list[PromptFileRead]


class SearchConfigRead(BaseModel):
    """Read-only view of the search strategy.

    The Tavily key is never returned; only ``tavily_configured`` is exposed.
    Effective values reflect the factory decision, so a missing key shows
    DuckDuckGo as the effective primary instead of a misleading Tavily label.
    """

    primary_provider: str
    fallback_provider: str | None
    strategy: str
    max_credits_per_run: int
    tavily_configured: bool
    tavily_base_url: str
    tavily_search_depth: str
    duckduckgo_region: str
    effective_primary_provider: str
    effective_fallback_provider: str | None


def _search_config(db: Session, settings) -> SearchConfigRead:  # type: ignore[no-untyped-def]
    from app.providers.search import build_search_provider, tavily_configured
    from app.services.runtime_settings import RuntimeSettingsService

    budget = RuntimeSettingsService(db).get("search_max_credits_per_run")
    provider = build_search_provider(settings, max_credits=budget)
    primary = getattr(provider, "primary", None)
    fallback = getattr(provider, "fallback", None)
    return SearchConfigRead(
        primary_provider=settings.search_primary_provider,
        fallback_provider=(
            None if settings.search_fallback_provider == "none" else settings.search_fallback_provider
        ),
        strategy=settings.search_provider_strategy,
        max_credits_per_run=budget,
        tavily_configured=tavily_configured(settings),
        tavily_base_url=settings.tavily_base_url,
        tavily_search_depth=settings.tavily_search_depth,
        duckduckgo_region=settings.search_region,
        effective_primary_provider=getattr(primary, "name", settings.search_primary_provider),
        effective_fallback_provider=getattr(fallback, "name", None),
    )


class WriterConfigPage(BaseModel):
    provider: str
    model: str
    shared_prompt_files: list[PromptFileRead]
    writers: list[WriterConfigRead]
    limits: dict[str, int]
    search: SearchConfigRead



class RuntimeLimitsRead(BaseModel):
    values: dict[str, int]
    bounds: dict[str, list[int]]


def _runtime_limits_update_model() -> type[BaseModel]:
    """Generate the PUT payload from LIMIT_BOUNDS so the two never drift.

    Phase 9: every ``LIMIT_BOUNDS`` key is accepted as an optional field and
    unknown keys are rejected (422) instead of silently no-op-ing. Bounds are
    enforced here (early 422) and again by the service (direct callers).
    """
    fields: dict[str, tuple[type, Any]] = {
        key: (int | None, Field(default=None, ge=low, le=high))
        for key, (low, high) in sorted(LIMIT_BOUNDS.items())
    }
    return create_model(
        "RuntimeLimitsUpdate",
        __config__=ConfigDict(extra="forbid"),
        **fields,
    )


RuntimeLimitsUpdate = _runtime_limits_update_model()


def _prompt_file(relative_path: str) -> PromptFileRead:
    content = read_writer_prompt(relative_path)
    return PromptFileRead(
        path=relative_path,
        checksum=hashlib.sha256(content.encode()).hexdigest(),
        characters=len(content),
    )


@router.get("/writer-config", response_model=WriterConfigPage)
def get_writer_config(db: Annotated[Session, Depends(get_db)]) -> WriterConfigPage:
    settings = get_settings()
    limits = RuntimeSettingsService(db).get_limits()
    temp_by_name = {
        "telegram_ai": 0.5,
        "telegram_academic": 0.5,
        "reels": 0.5,
        "blog": 0.4,
        "youtube": 0.4,
    }
    tokens_by_name = {
        "telegram_ai": 2500,
        "telegram_academic": 2500,
        "reels": 2500,
        "blog": 6000,
        "youtube": 6000,
    }
    writers = []
    for prompt_name, channel, category, files in WRITER_PROMPTS:
        prompt_dir = "reels" if channel == "instagram_reels" else channel
        writers.append(
            WriterConfigRead(
                prompt_name=prompt_name,
                channel=channel,
                category=category,
                prompt_version=1,
                provider=settings.llm_provider,
                model=settings.llm_model,
                temperature=temp_by_name[prompt_name],
                max_output_tokens=tokens_by_name[prompt_name],
                prompt_files=[_prompt_file(f"{prompt_dir}/prompts/{name}") for name in files],
            )
        )
    shared_dir = Path(WRITERS_ROOT) / "base" / "prompts"
    shared = [_prompt_file(f"base/prompts/{path.name}") for path in sorted(shared_dir.glob("*.md"))]
    return WriterConfigPage(
        provider=settings.llm_provider,
        model=settings.llm_model,
        shared_prompt_files=shared,
        writers=writers,
        limits=limits,
        search=_search_config(db, settings),
    )


@router.get("/writer-config/limits", response_model=RuntimeLimitsRead)
def get_runtime_limits(db: Annotated[Session, Depends(get_db)]) -> RuntimeLimitsRead:
    return RuntimeLimitsRead(
        values=RuntimeSettingsService(db).get_limits(),
        bounds={key: [low, high] for key, (low, high) in LIMIT_BOUNDS.items()},
    )


@router.put("/writer-config/limits", response_model=RuntimeLimitsRead)
def update_runtime_limits(
    payload: RuntimeLimitsUpdate,
    db: Annotated[Session, Depends(get_db)],
    _guard: Annotated[None, Depends(require_admin)] = None,
) -> RuntimeLimitsRead:
    from app.core.errors import BusinessRuleError

    values = {key: value for key, value in payload.model_dump().items() if value is not None}
    service = RuntimeSettingsService(db)
    try:
        service.update_limits(values)
    except ValueError as exc:
        raise BusinessRuleError(str(exc)) from exc
    return RuntimeLimitsRead(
        values=service.get_limits(),
        bounds={key: [low, high] for key, (low, high) in LIMIT_BOUNDS.items()},
    )


__all__ = ["router"]
