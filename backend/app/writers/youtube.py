"""YouTube script writer."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.enums import ContentChannel
from app.prompts import render_writer_prompt
from app.writers.base.context import WriterContext
from app.writers.base.validators import persian_letter_ratio, unexpected_urls, word_count
from app.writers.base.writer import BaseContentWriter


class YouTubeSection(BaseModel):
    heading: str = Field(min_length=5, max_length=200)
    content: str = Field(min_length=80, max_length=8000)
    transition: str = Field(min_length=5, max_length=500)


class YouTubeDraft(BaseModel):
    hook: str = Field(min_length=15, max_length=400)
    presenter_intro: str = Field(min_length=10, max_length=600)
    promise: str = Field(min_length=10, max_length=400)
    sections: list[YouTubeSection] = Field(min_length=3, max_length=12)
    examples: list[str] = Field(min_length=1, max_length=8)
    advantages: list[str] = Field(min_length=2, max_length=8)
    limitations: list[str] = Field(min_length=1, max_length=8)
    resources: list[str] = Field(default_factory=list, max_length=10)
    conclusion: str = Field(min_length=50, max_length=2000)
    cta: str = Field(min_length=10, max_length=500)
    visual_notes: str = Field(min_length=20, max_length=1200)


class YouTubeWriter(BaseContentWriter[YouTubeDraft]):
    channel = ContentChannel.YOUTUBE
    prompt_name = "youtube"
    task = "youtube"
    output_schema = YouTubeDraft
    system_file = "youtube/prompts/system_v1.md"
    template_file = "youtube/prompts/template_v1.md"
    user_file = "youtube/prompts/user_v1.md"

    def build_category_guideline(self, context: WriterContext) -> str:
        return render_writer_prompt(
            "youtube/prompts/guideline_v1.md",
            category_name=context.category_name,
        ).strip()

    def prompt_values(self, context: WriterContext) -> dict[str, str]:
        return self._common_prompt_values(context)

    def _prose(self, draft: YouTubeDraft) -> str:
        parts = [
            draft.hook,
            draft.presenter_intro,
            draft.promise,
            *(f"{section.heading}\n{section.content}\n{section.transition}" for section in draft.sections),
            *draft.examples,
            *draft.advantages,
            *draft.limitations,
            draft.conclusion,
            draft.cta,
        ]
        return "\n\n".join(parts)

    def validate(self, draft: YouTubeDraft, context: WriterContext) -> list[str]:
        errors: list[str] = []
        prose = self._prose(draft)
        if persian_letter_ratio(prose) < 0.55:
            errors.append("The YouTube script must be natural spoken Persian; the Persian letter ratio is too low.")
        words = word_count(prose)
        if not (850 <= words <= 1400):
            errors.append(f"The YouTube script must be approximately ۸۵۰ to ۱۴۰۰ words (got {words}).")
        invalid_resources = unexpected_urls(draft.resources, context.brief.source_urls)
        if invalid_resources:
            errors.append(f"resources contains URLs that are not present in the Research Brief: {invalid_resources}")
        if context.brief.source_urls and not draft.resources:
            errors.append("The YouTube script must list verified resources from the supplied brief.")
        if len({section.heading.strip() for section in draft.sections}) != len(draft.sections):
            errors.append("YouTube sections must have distinct headings.")
        return errors

    def render(self, draft: YouTubeDraft) -> tuple[str, str]:
        lines = [
            "# اسکریپت ویدیوی یوتیوب",
            "",
            f"قلاب: {draft.hook}",
            "",
            f"معرفی مجری: {draft.presenter_intro}",
            "",
            f"وعده‌ی ویدیو: {draft.promise}",
            "",
        ]
        for section in draft.sections:
            lines.extend(
                [
                    f"## {section.heading}",
                    "",
                    section.content,
                    "",
                    f"انتقال: {section.transition}",
                    "",
                ]
            )
        lines.extend(["## مثال‌ها و نمایش عملی", ""])
        lines.extend(f"- {example}" for example in draft.examples)
        lines.extend(["", "## مزیت‌ها", ""])
        lines.extend(f"- {item}" for item in draft.advantages)
        lines.extend(["", "## محدودیت‌ها", ""])
        lines.extend(f"- {item}" for item in draft.limitations)
        lines.extend(["", "## منابع مفید", ""])
        lines.extend(f"- {url}" for url in draft.resources)
        lines.extend(
            [
                "",
                "## جمع‌بندی",
                "",
                draft.conclusion,
                "",
                "## فراخوان",
                "",
                draft.cta,
                "",
                "## یادداشت تصویری",
                "",
                draft.visual_notes,
            ]
        )
        title = draft.promise[:180] if draft.promise else "ویدیوی کافه‌تدریس"
        return title, "\n".join(lines).strip()

    @property
    def max_output_tokens(self) -> int:
        return 16384
