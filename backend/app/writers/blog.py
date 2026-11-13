"""Blog writer with the eight required structural sections and SEO rules."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.models.enums import ContentChannel
from app.prompts import render_writer_prompt
from app.writers.base.context import WriterContext
from app.writers.base.validators import (
    character_count,
    persian_letter_ratio,
    unexpected_urls,
    word_count,
)
from app.writers.base.writer import BaseContentWriter


class BlogSection(BaseModel):
    heading: str = Field(min_length=5, max_length=200)
    level: Literal[2, 3] = 2
    content: str = Field(min_length=80, max_length=8000)


class BlogFAQ(BaseModel):
    question: str = Field(min_length=5, max_length=300)
    answer: str = Field(min_length=10, max_length=1500)


class BlogSEO(BaseModel):
    primary_keyword: str = Field(min_length=2, max_length=120)
    meta_description: str = Field(min_length=40, max_length=200)
    internal_links: list[str] = Field(default_factory=list, max_length=4)


class BlogDraft(BaseModel):
    title_options: list[str] = Field(min_length=3, max_length=3)
    recommended_title: str = Field(min_length=10, max_length=250)
    introduction: str = Field(min_length=100, max_length=3000)
    sections: list[BlogSection] = Field(min_length=3, max_length=20)
    examples: list[str] = Field(min_length=1, max_length=8)
    faqs: list[BlogFAQ] = Field(min_length=3, max_length=5)
    conclusion_cta: str = Field(min_length=50, max_length=2000)
    sources: list[str] = Field(default_factory=list, max_length=10)
    seo: BlogSEO

    @model_validator(mode="after")
    def _recommended_title_is_suggested(self) -> BlogDraft:
        if self.recommended_title.strip() not in {title.strip() for title in self.title_options}:
            raise ValueError("recommended_title must be one of the three title options")
        return self


class BlogWriter(BaseContentWriter[BlogDraft]):
    channel = ContentChannel.BLOG
    prompt_name = "blog"
    task = "blog"
    output_schema = BlogDraft
    system_file = "blog/prompts/system_v1.md"
    template_file = "blog/prompts/template_v1.md"
    user_file = "blog/prompts/user_v1.md"

    def build_category_guideline(self, context: WriterContext) -> str:
        return render_writer_prompt(
            "blog/prompts/guideline_v1.md",
            category_name=context.category_name,
        ).strip()

    def prompt_values(self, context: WriterContext) -> dict[str, str]:
        return self._common_prompt_values(context)

    def _prose(self, draft: BlogDraft) -> str:
        parts = [
            draft.recommended_title,
            draft.introduction,
            *(f"{section.heading}\n{section.content}" for section in draft.sections),
            *draft.examples,
            *(f"{faq.question}\n{faq.answer}" for faq in draft.faqs),
            draft.conclusion_cta,
        ]
        return "\n\n".join(parts)

    def validate(self, draft: BlogDraft, context: WriterContext) -> list[str]:
        errors: list[str] = []
        prose = self._prose(draft)
        if persian_letter_ratio(prose) < 0.55:
            errors.append("The Blog article must be natural Persian; the Persian letter ratio is too low.")
        words = word_count(prose)
        if not (1200 <= words <= 2600):
            errors.append(f"The Blog article must be approximately ۱۲۰۰ to ۲۶۰۰ Persian words (got {words}).")
        h2 = sum(1 for section in draft.sections if section.level == 2)
        h3 = sum(1 for section in draft.sections if section.level == 3)
        if h2 < 2 or h3 < 1:
            errors.append("The article must use structured H2 and H3 headings.")
        if len({title.strip() for title in draft.title_options}) != 3:
            errors.append("The three title suggestions must be distinct.")
        keyword = draft.seo.primary_keyword.strip().casefold()
        if keyword not in draft.recommended_title.casefold() and keyword not in draft.introduction.casefold():
            errors.append("The primary keyword must appear naturally in the title or introduction.")
        if not any(keyword in section.heading.casefold() for section in draft.sections):
            errors.append("At least one H2 heading must naturally contain the primary keyword.")
        if not (70 <= character_count(draft.seo.meta_description) <= 170):
            errors.append("SEO meta_description must be approximately ۷۰ to ۱۷۰ characters.")
        invalid_sources = unexpected_urls(draft.sources, context.brief.source_urls)
        if invalid_sources:
            errors.append(f"sources contains URLs that are not present in the Research Brief: {invalid_sources}")
        if context.brief.source_urls and not draft.sources:
            errors.append("The Blog source section must include at least one real supplied source URL.")
        if draft.seo.internal_links:
            errors.append("internal_links must be empty unless real internal URLs were supplied.")
        return errors

    def render(self, draft: BlogDraft) -> tuple[str, str]:
        lines = [f"# {draft.recommended_title}", "", draft.introduction, ""]
        for section in draft.sections:
            prefix = "##" if section.level == 2 else "###"
            lines.extend([f"{prefix} {section.heading}", "", section.content, ""])
        lines.extend(["## مثال‌ها و کاربردهای عملی", ""])
        lines.extend(f"- {example}" for example in draft.examples)
        lines.extend(["", "## پرسش‌های متداول", ""])
        for faq in draft.faqs:
            lines.extend([f"### {faq.question}", "", faq.answer, ""])
        lines.extend(["## جمع‌بندی و فراخوان", "", draft.conclusion_cta, ""])
        if draft.sources:
            lines.extend(["## منابع", ""])
            lines.extend(f"- {url}" for url in draft.sources)
        return draft.recommended_title, "\n".join(lines).strip()

    @property
    def max_output_tokens(self) -> int:
        return 16384
