"""Writer registry.

Writers are independent modules with separate prompts, schemas and validators.
This factory is the only place that maps a channel and category to a writer.
"""

from __future__ import annotations

from app.core.config import Settings
from app.models.enums import ContentChannel
from app.providers.llm.base import LLMProvider
from app.providers.llm.client import StructuredLLMClient
from app.writers.base.writer import BaseContentWriter
from app.writers.blog import BlogWriter
from app.writers.reels import ReelsWriter
from app.writers.telegram import TelegramAcademicWriter, TelegramAIWriter
from app.writers.youtube import YouTubeWriter

PROMPT_NAMES = {
    ContentChannel.TELEGRAM: ("telegram_ai", "telegram_academic"),
    ContentChannel.INSTAGRAM_REELS: ("reels",),
    ContentChannel.BLOG: ("blog",),
    ContentChannel.YOUTUBE: ("youtube",),
}


def build_writer(
    *,
    channel: ContentChannel,
    category_slug: str,
    llm_provider: LLMProvider,
    settings: Settings,
    max_attempts: int | None = None,
) -> BaseContentWriter:
    llm = StructuredLLMClient(
        llm_provider,
        max_attempts=max_attempts or settings.writer_max_attempts,
    )
    if channel == ContentChannel.TELEGRAM:
        if category_slug == "ai":
            return TelegramAIWriter(llm, settings)
        if category_slug == "academic":
            return TelegramAcademicWriter(llm, settings)
        raise ValueError(f"Unsupported Telegram category: {category_slug}")
    if channel == ContentChannel.INSTAGRAM_REELS:
        return ReelsWriter(llm, settings)
    if channel == ContentChannel.BLOG:
        return BlogWriter(llm, settings)
    if channel == ContentChannel.YOUTUBE:
        return YouTubeWriter(llm, settings)
    raise ValueError(f"Unsupported channel: {channel}")


def writer_prompt_name(channel: ContentChannel, category_slug: str) -> str:
    if channel == ContentChannel.TELEGRAM:
        if category_slug == "ai":
            return "telegram_ai"
        if category_slug == "academic":
            return "telegram_academic"
    if channel == ContentChannel.INSTAGRAM_REELS:
        return "reels"
    if channel == ContentChannel.BLOG:
        return "blog"
    if channel == ContentChannel.YOUTUBE:
        return "youtube"
    raise ValueError(f"Unsupported channel/category: {channel}/{category_slug}")


__all__ = ["PROMPT_NAMES", "build_writer", "writer_prompt_name"]
