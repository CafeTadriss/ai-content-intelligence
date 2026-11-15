"""Small text helpers shared by input services.

Normalization is deliberately conservative: it only removes formatting noise
(line endings, trailing spaces, excessive blank lines) and never rewrites
paragraph order or wording.
"""

from __future__ import annotations

import re

_BLANK_LINES = re.compile(r"\n{3,}")


def normalize_text(text: str) -> str:
    """Normalize line endings, trailing spaces and excessive blank lines."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = normalized.strip()
    lines = [line.rstrip() for line in normalized.split("\n")]
    normalized = "\n".join(lines)
    return _BLANK_LINES.sub("\n\n", normalized)


def count_words(text: str) -> int:
    """Count whitespace-separated words; empty text has zero words."""
    return len(text.split()) if text.strip() else 0


def character_count(text: str) -> int:
    """Character count excluding trailing whitespace."""
    return len(text.rstrip())


__all__ = ["character_count", "count_words", "normalize_text"]
