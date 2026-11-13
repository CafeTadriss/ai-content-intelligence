"""Writer output contract and validator tests."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from app.core.config import get_settings
from app.models.enums import ContentChannel
from app.providers.llm.mock import MockLLMProvider
from app.writers import build_writer, writer_prompt_name
from app.writers.base.context import BriefContext, WriterContext
from app.writers.base.validators import persian_letter_ratio, word_count
from app.writers.telegram import TelegramAIDraft, TelegramAIWriter


def make_context(slug: str = "ai", name: str = "هوش مصنوعی") -> WriterContext:
    title = "روش مطالعه‌ی عمیق" if slug == "academic" else "ایجنت‌های هوش مصنوعی"
    brief = BriefContext(
        topic_title=title,
        category_slug=slug,
        summary=(
            f"منابع ارائه‌شده درباره‌ی {title} توضیح می‌دهند که این موضوع برای مخاطب "
            "کافه‌تدریس کاربردی است و می‌توان آن را با یک تمرین کوچک شروع کرد."
        ),
        why_matters=f"{title} به یک مهارت کاربردی در برنامه‌ی هفته وصل می‌شود.",
        key_facts=[
            {"statement": f"منبع شماره‌ی ۱ درباره‌ی {title} اطلاعات پایه‌ای ارائه می‌کند.", "source_indexes": [1]}
        ],
        claims=[{"statement": f"منابع، ارتباط {title} با نیاز مخاطب را نشان می‌دهند.", "source_indexes": [1]}],
        evidence=[{"statement": f"شواهد منبع درباره‌ی {title} قابل استفاده است.", "source_indexes": [1]}],
        examples=[f"یک مثال عملی برای {title}."],
        statistics=[],
        audience_questions=[f"{title} چیست؟", f"چطور شروع کنیم؟"],
        content_angle=f"راهنمای عملی {title}.",
        suggested_cta="یک قدم کوچک بردارید و نتیجه را یادداشت کنید.",
        sources=[
            {
                "index": 1,
                "title": f"منبع {title}",
                "url": "https://example.com/research/source-1",
                "quality": "high",
            }
        ],
        course=None,
        version=1,
    )
    return WriterContext(
        topic_id=uuid.uuid4(),
        topic_title=title,
        category_slug=slug,
        category_name=name,
        brief=brief,
    )


@pytest.mark.parametrize("slug,name", [("ai", "هوش مصنوعی"), ("academic", "آکادمیک")])
def test_all_writers_generate_valid_persian_output(slug: str, name: str) -> None:
    settings = get_settings()
    context = make_context(slug, name)
    for channel in (
        ContentChannel.TELEGRAM,
        ContentChannel.INSTAGRAM_REELS,
        ContentChannel.BLOG,
        ContentChannel.YOUTUBE,
    ):
        writer = build_writer(
            channel=channel,
            category_slug=slug,
            llm_provider=MockLLMProvider(),
            settings=settings,
        )
        result = writer.generate(context)
        assert result.channel == channel
        assert result.prompt_name == writer_prompt_name(channel, slug)
        assert result.prompt_version == 1
        assert result.title.strip()
        assert persian_letter_ratio(result.body) >= 0.55
        assert result.structured_output


def test_channel_length_contracts() -> None:
    settings = get_settings()
    context = make_context()
    blog = build_writer(
        channel=ContentChannel.BLOG,
        category_slug="ai",
        llm_provider=MockLLMProvider(),
        settings=settings,
    ).generate(context)
    youtube = build_writer(
        channel=ContentChannel.YOUTUBE,
        category_slug="ai",
        llm_provider=MockLLMProvider(),
        settings=settings,
    ).generate(context)
    assert 1200 <= word_count(blog.body) <= 2600
    assert 850 <= word_count(youtube.body) <= 1400


def test_blog_and_youtube_share_sources_but_keep_independent_prompts() -> None:
    settings = get_settings()
    context = make_context()
    blog = build_writer(
        channel=ContentChannel.BLOG,
        category_slug="ai",
        llm_provider=MockLLMProvider(),
        settings=settings,
    ).generate(context)
    youtube = build_writer(
        channel=ContentChannel.YOUTUBE,
        category_slug="ai",
        llm_provider=MockLLMProvider(),
        settings=settings,
    ).generate(context)
    assert context.brief.source_urls[0] in blog.body
    assert context.brief.source_urls[0] in youtube.body
    assert blog.prompt_name != youtube.prompt_name
    assert blog.structured_output != youtube.structured_output


def test_telegram_ai_schema_requires_infographic_brief() -> None:
    with pytest.raises(ValidationError):
        TelegramAIDraft(
            format="infographic",
            title="عنوان",
            caption="متن " * 80,
            cover_image_brief="یک تصویر ساده با یک نقطه‌ی کانونی",
            infographic_brief=None,
            source_urls=[],
            signature="کانال هوش‌مصنوعی کافه‌تدریس: @Cafetadrispro",
        )


def test_telegram_ai_validator_rejects_missing_markers() -> None:
    settings = get_settings()
    context = make_context()
    writer = TelegramAIWriter(MockLLMProvider(), settings)  # type: ignore[arg-type]
    draft = TelegramAIDraft(
        format="explanatory",
        title="عنوان",
        caption="یک متن فارسی کوتاه بدون نشانه‌های لازم که فقط برای آزمون نوشته شده است. " * 4,
        cover_image_brief="یک تصویر ساده با یک نقطه‌ی کانونی",
        infographic_brief=None,
        source_urls=[],
        signature=settings.telegram_ai_signature,
    )
    errors = writer.validate(draft, context)
    assert any("🎯" in error for error in errors)
    assert any("💡" in error or "📌" in error for error in errors)
    assert any("source" in error.lower() for error in errors)
