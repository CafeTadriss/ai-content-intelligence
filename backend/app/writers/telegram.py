"""Telegram writers for the AI and Academic categories.

The two categories use separate prompts, schemas and validators. They share only
the infrastructure in :mod:`app.writers.base`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.core.config import Settings
from app.models.enums import ContentChannel
from app.prompts import read_writer_prompt
from app.writers.base.context import WriterContext
from app.writers.base.validators import (
    character_count,
    contains_emoji_marker,
    persian_letter_ratio,
    unexpected_urls,
    word_count,
)
from app.writers.base.writer import BaseContentWriter

_MIN_PERSIAN_RATIO = 0.55


class TelegramAIDraft(BaseModel):
    format: Literal["explanatory", "infographic"] = "explanatory"
    title: str = Field(min_length=3, max_length=200)
    caption: str = Field(min_length=200, max_length=1200)
    cover_image_brief: str = Field(min_length=20, max_length=1200)
    infographic_brief: str | None = Field(default=None, max_length=2000)
    source_urls: list[str] = Field(default_factory=list, max_length=8)
    signature: str = Field(min_length=3, max_length=200)

    @model_validator(mode="after")
    def _infographic_brief_required(self) -> TelegramAIDraft:
        if self.format == "infographic" and not self.infographic_brief:
            raise ValueError("infographic_brief is required for the infographic format")
        return self


class TelegramAcademicDraft(BaseModel):
    title_options: list[str] = Field(min_length=3, max_length=3)
    hook: str = Field(min_length=10, max_length=300)
    reframing: str = Field(min_length=10, max_length=300)
    explanation: str = Field(min_length=20, max_length=700)
    practical_points: list[str] = Field(min_length=3, max_length=4)
    conclusion: str = Field(min_length=10, max_length=300)
    episode_links: list[str] = Field(default_factory=list, max_length=4)
    signature: str = Field(min_length=3, max_length=200)

    @model_validator(mode="after")
    def _title_options_are_short(self) -> TelegramAcademicDraft:
        for title in self.title_options:
            if word_count(title) > 10:
                raise ValueError("Each Academic title option must be approximately eight words maximum")
        return self


class TelegramAIWriter(BaseContentWriter[TelegramAIDraft]):
    channel = ContentChannel.TELEGRAM
    prompt_name = "telegram_ai"
    task = "telegram_ai"
    output_schema = TelegramAIDraft
    system_file = "telegram/prompts/system_v1.md"
    template_file = "telegram/prompts/template_v1.md"
    user_file = "telegram/prompts/user_v1.md"

    def build_category_guideline(self, context: WriterContext) -> str:
        return read_writer_prompt("telegram/prompts/ai_guideline_v1.md").strip()

    def prompt_values(self, context: WriterContext) -> dict[str, str]:
        values = self._common_prompt_values(context)
        values["signature"] = self.settings.telegram_ai_signature
        return values

    def signature_for(self, context: WriterContext) -> str:
        return self.settings.telegram_ai_signature

    def validate(self, draft: TelegramAIDraft, context: WriterContext) -> list[str]:
        errors: list[str] = []
        errors.extend(_persian_errors(draft.caption, "caption"))
        # A topic title may legitimately contain an English product or model name.
        errors.extend(_persian_errors(draft.title, "title", minimum=0.25))
        if "🎯" not in draft.caption:
            errors.append("The caption must contain a conclusion marked with 🎯.")
        if not contains_emoji_marker(draft.caption, ("💡", "📌")):
            errors.append("The caption must contain a limitation or note marked with 💡 or 📌.")
        if draft.signature != self.settings.telegram_ai_signature:
            errors.append("signature must match the configured AI Telegram signature.")
        if draft.signature not in draft.caption:
            errors.append("The caption must end with the configured signature.")
        if draft.format == "infographic":
            if not (250 <= character_count(draft.caption) <= 500):
                errors.append("Infographic captions must be approximately ۲۵۰ to ۵۰۰ characters.")
            if not draft.infographic_brief:
                errors.append("Infographic posts require an infographic_brief.")
        elif character_count(draft.caption) > 1200:
            errors.append("The main Telegram post must not exceed approximately ۱۲۰۰ characters.")
        errors.extend(_source_errors(draft.source_urls, context, field="source_urls"))
        if context.brief.source_urls and draft.format == "explanatory" and not draft.source_urls:
            errors.append("Explanatory posts must include at least one real supplied source URL.")
        return errors

    def render(self, draft: TelegramAIDraft) -> tuple[str, str]:
        body = draft.caption.strip()
        missing = [url for url in draft.source_urls if url not in body]
        if missing:
            body = f"{body}\n\n🔗 منابع:\n" + "\n".join(missing)
        return draft.title, body

    @property
    def max_output_tokens(self) -> int:
        return 8192


class TelegramAcademicWriter(BaseContentWriter[TelegramAcademicDraft]):
    channel = ContentChannel.TELEGRAM
    prompt_name = "telegram_academic"
    task = "telegram_academic"
    output_schema = TelegramAcademicDraft
    system_file = "telegram/prompts/system_v1.md"
    template_file = "telegram/prompts/template_v1.md"
    user_file = "telegram/prompts/user_v1.md"

    def build_category_guideline(self, context: WriterContext) -> str:
        return read_writer_prompt("telegram/prompts/academic_guideline_v1.md").strip()

    def prompt_values(self, context: WriterContext) -> dict[str, str]:
        values = self._common_prompt_values(context)
        values["signature"] = self.settings.telegram_academic_signature
        return values

    def signature_for(self, context: WriterContext) -> str:
        return self.settings.telegram_academic_signature

    def _body_text(self, draft: TelegramAcademicDraft) -> str:
        points = "\n".join(f"• {point}" for point in draft.practical_points)
        links = "\n".join(draft.episode_links)
        parts = [
            f"📚 {self.settings.telegram_academic_series}",
            draft.hook,
            draft.reframing,
            draft.explanation,
            points,
        ]
        if links:
            parts.append(links)
        parts.extend([draft.conclusion, draft.signature])
        return "\n\n".join(part.strip() for part in parts if part and part.strip())

    def validate(self, draft: TelegramAcademicDraft, context: WriterContext) -> list[str]:
        errors: list[str] = []
        body = self._body_text(draft)
        errors.extend(_persian_errors(body, "body"))
        length = character_count(body)
        if not (550 <= length <= 850):
            errors.append(f"Academic Telegram body must be approximately ۵۵۰ to ۸۵۰ characters (got {length}).")
        if "🌱" not in draft.conclusion:
            errors.append("The Academic conclusion must include 🌱.")
        if self.settings.telegram_academic_closing not in draft.conclusion:
            errors.append("The Academic conclusion must use the configured recurring closing sentence.")
        if draft.signature != self.settings.telegram_academic_signature:
            errors.append("signature must match the configured Academic department signature.")
        errors.extend(_source_errors(draft.episode_links, context, field="episode_links", allow_empty=True))
        if len({title.strip() for title in draft.title_options}) != 3:
            errors.append("The three title options must be distinct.")
        return errors

    def render(self, draft: TelegramAcademicDraft) -> tuple[str, str]:
        return draft.title_options[0].strip(), self._body_text(draft)

    @property
    def max_output_tokens(self) -> int:
        return 8192


def _persian_errors(text: str, field: str, *, minimum: float = _MIN_PERSIAN_RATIO) -> list[str]:
    if persian_letter_ratio(text) < minimum:
        return [f"{field} must be natural Persian prose; the Persian letter ratio is too low."]
    return []


def _source_errors(
    urls: list[str],
    context: WriterContext,
    *,
    field: str,
    allow_empty: bool = False,
) -> list[str]:
    errors: list[str] = []
    if not urls and not allow_empty:
        return errors
    invalid = unexpected_urls(urls, context.brief.source_urls)
    if invalid:
        errors.append(f"{field} contains URLs that are not present in the Research Brief: {invalid}")
    return errors


def build_telegram_writer(
    *,
    category_slug: str,
    llm,
    settings: Settings,
    content_profile: str | None = None,
) -> BaseContentWriter:
    profile = content_profile if content_profile in {"ai", "academic"} else category_slug
    if profile == "ai":
        return TelegramAIWriter(llm, settings)
    if profile == "academic":
        return TelegramAcademicWriter(llm, settings)
    raise ValueError(f"Unsupported Telegram category: {category_slug}")


# Keep the unused-import checker honest about prompt rendering helpers used by subclasses.
__all__ = [
    "TelegramAIDraft",
    "TelegramAIWriter",
    "TelegramAcademicDraft",
    "TelegramAcademicWriter",
    "build_telegram_writer",
]
