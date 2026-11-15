"""Tests for the deterministic language heuristic."""

from __future__ import annotations

import pytest

from app.shared.language import detect_language


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("این یک متن فارسی برای تشخیص زبان است.", "fa"),
        ("This is a short English sentence used for language detection.", "en"),
        # Persian is below the 20% threshold, so the Latin majority wins.
        ("This is mostly English text with یک واژه", "en"),
        # Persian is at least 20% of the letters, so it is classified as Persian.
        ("Hello world this is mixed با چند کلمه فارسی", "fa"),
        ("", None),
        (None, None),
        ("1234567890 9876543210", None),
        ("سلام", None),
        ("   \n\t  ", None),
    ],
)
def test_detect_language_heuristic(text: str | None, expected: str | None) -> None:
    assert detect_language(text) == expected


def test_detect_language_ignores_punctuation_and_digits_for_letter_ratios() -> None:
    assert detect_language("فارسی ۱۲۳۴۵۶۷۸۹۰ ۱۲۳۴") == "fa"
    assert detect_language("1234567890 abcdefghij") == "en"
