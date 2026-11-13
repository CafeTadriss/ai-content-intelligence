"""Read-only writer and prompt configuration endpoints."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import get_settings
from app.prompts import WRITERS_ROOT, read_writer_prompt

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


class WriterConfigPage(BaseModel):
    provider: str
    model: str
    shared_prompt_files: list[PromptFileRead]
    writers: list[WriterConfigRead]


def _prompt_file(relative_path: str) -> PromptFileRead:
    content = read_writer_prompt(relative_path)
    return PromptFileRead(
        path=relative_path,
        checksum=hashlib.sha256(content.encode()).hexdigest(),
        characters=len(content),
    )


@router.get("/writer-config", response_model=WriterConfigPage)
def get_writer_config() -> WriterConfigPage:
    settings = get_settings()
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
    )


__all__ = ["router"]
