"""Deterministic language heuristic.

This is intentionally a small, dependency-free script/ratio detector. It is not
a statistical language model: it only separates Persian/Arabic-script text from
Latin-script text well enough to populate the free-form ``language`` column.
Replace the implementation behind this function if better detection is needed.
"""

from __future__ import annotations

# Persian/Arabic script block. Digits and punctuation are included in the block,
# so only alphabetic members are counted as letters.
_ARABIC_SCRIPT_START = 0x0600
_ARABIC_SCRIPT_END = 0x06FF

_MIN_TEXT_CHARS = 10
_PERSIAN_LETTER_RATIO = 0.20
_LATIN_LETTER_RATIO = 0.50


def _is_arabic_script_letter(character: str) -> bool:
    return _ARABIC_SCRIPT_START <= ord(character) <= _ARABIC_SCRIPT_END and character.isalpha()


def _is_latin_letter(character: str) -> bool:
    return character.isascii() and character.isalpha()


def detect_language(text: str | None) -> str | None:
    """Return ``"fa"``, ``"en"`` or ``None`` for the given text.

    Rules (deterministic and documented):
    - text shorter than 10 characters is never classified;
    - ``"fa"`` when at least 20% of all letters belong to the Persian/Arabic
      script;
    - otherwise ``"en"`` when Latin (ASCII) letters are at least 50% of all
      letters;
    - otherwise ``None`` (for example digits-only text or scripts this heuristic
      does not recognize).
    """
    if text is None:
        return None

    candidate = text.strip()
    if len(candidate) < _MIN_TEXT_CHARS:
        return None

    persian_letters = 0
    latin_letters = 0
    total_letters = 0
    for character in candidate:
        if not character.isalpha():
            continue
        total_letters += 1
        if _is_arabic_script_letter(character):
            persian_letters += 1
        elif _is_latin_letter(character):
            latin_letters += 1

    if total_letters == 0:
        return None

    if persian_letters / total_letters >= _PERSIAN_LETTER_RATIO:
        return "fa"
    if latin_letters / total_letters >= _LATIN_LETTER_RATIO:
        return "en"
    return None


__all__ = ["detect_language"]
