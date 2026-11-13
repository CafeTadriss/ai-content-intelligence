"""Business invariant tests."""

from __future__ import annotations

from app.domain.rules import (
    APPROVAL_TARGET_ACADEMIC,
    APPROVAL_TARGET_AI,
    APPROVAL_TARGET_TOTAL,
    DISCOVERY_TARGET_ACADEMIC,
    DISCOVERY_TARGET_AI,
    DISCOVERY_TARGET_TOTAL,
    EXPECTED_BLOG_ITEMS,
    EXPECTED_REELS_ITEMS,
    EXPECTED_TELEGRAM_ITEMS,
    EXPECTED_TOTAL_CONTENT_ITEMS,
    EXPECTED_YOUTUBE_ITEMS,
    LONG_FORM_TARGET_ACADEMIC,
    LONG_FORM_TARGET_AI,
    REELS_TARGET_ACADEMIC,
    REELS_TARGET_AI,
)


def test_weekly_targets_are_exact() -> None:
    assert DISCOVERY_TARGET_AI == 30
    assert DISCOVERY_TARGET_ACADEMIC == 30
    assert DISCOVERY_TARGET_TOTAL == 60
    assert APPROVAL_TARGET_AI == 15
    assert APPROVAL_TARGET_ACADEMIC == 15
    assert APPROVAL_TARGET_TOTAL == 30
    assert REELS_TARGET_AI == 7
    assert REELS_TARGET_ACADEMIC == 7
    assert LONG_FORM_TARGET_AI == 7
    assert LONG_FORM_TARGET_ACADEMIC == 7
    assert EXPECTED_TELEGRAM_ITEMS == 30
    assert EXPECTED_REELS_ITEMS == 14
    assert EXPECTED_BLOG_ITEMS == 14
    assert EXPECTED_YOUTUBE_ITEMS == 14
    assert EXPECTED_TOTAL_CONTENT_ITEMS == 72


def test_seeded_prompt_files_exist() -> None:
    from app.prompts import WRITERS_ROOT

    expected = [
        "base/prompts/system_v1.md",
        "base/prompts/persian_rules_v1.md",
        "telegram/prompts/system_v1.md",
        "telegram/prompts/ai_guideline_v1.md",
        "telegram/prompts/academic_guideline_v1.md",
        "telegram/prompts/template_v1.md",
        "telegram/prompts/user_v1.md",
        "reels/prompts/system_v1.md",
        "reels/prompts/guideline_v1.md",
        "reels/prompts/template_v1.md",
        "reels/prompts/user_v1.md",
        "blog/prompts/system_v1.md",
        "blog/prompts/guideline_v1.md",
        "blog/prompts/template_v1.md",
        "blog/prompts/user_v1.md",
        "youtube/prompts/system_v1.md",
        "youtube/prompts/guideline_v1.md",
        "youtube/prompts/template_v1.md",
        "youtube/prompts/user_v1.md",
    ]
    for relative_path in expected:
        assert (WRITERS_ROOT / relative_path).exists(), relative_path
