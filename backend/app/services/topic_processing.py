"""Topic normalization and configurable explainable scoring."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.models.catalog import Course

_PERSIAN_TRANSLATION = str.maketrans(
    {
        "\u064a": "ی",  # Arabic yeh
        "\u0643": "ک",  # Arabic kaf
        "\u0629": "ه",  # teh marbuta
        "\u06c0": "ه",
        "\u06d5": "ه",
        "\u0649": "ی",
    }
)
_ARABIC_DIACRITICS = re.compile(r"[\u064b-\u0652\u0670\u0640]")
_ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")
_ARABIC_INDIC_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_WHITESPACE = re.compile(r"\s+")
_TAGS = re.compile(r"<[^>]+>")
_SEPARATOR = re.compile(r"\s+[|–—]\s+|\s+-\s+")
_PUNCTUATION = re.compile(r"[^\w\s\u0600-\u06ff-]", re.UNICODE)


def normalize_text(value: str) -> str:
    """Normalize text for deduplication and comparison."""

    value = html.unescape(value or "")
    value = _TAGS.sub(" ", value)
    value = value.translate(_PERSIAN_TRANSLATION).translate(_ARABIC_INDIC_DIGITS)
    value = _ARABIC_DIACRITICS.sub("", value)
    value = _ZERO_WIDTH.sub("", value)
    value = value.replace("\u200c", " ")
    value = value.casefold()
    value = _PUNCTUATION.sub(" ", value)
    value = _WHITESPACE.sub(" ", value).strip()
    return value


def normalize_title(value: str) -> str:
    return normalize_text(value)[:500]


def clean_title(value: str) -> str:
    """Clean a search-result title for display while preserving meaning."""

    title = html.unescape(value or "")
    title = _TAGS.sub(" ", title)
    title = _WHITESPACE.sub(" ", title).strip(" \t\n\"'«»")
    if not title:
        return ""

    # Remove a trailing site name only when it is a short suffix of a longer title.
    parts = _SEPARATOR.split(title)
    if len(parts) >= 2:
        candidate = parts[-1].strip()
        head = " ".join(parts[:-1]).strip()
        if head and len(candidate.split()) <= 5 and len(head.split()) >= 4:
            title = head
    return title.strip(" .-|–—")[:500]


@dataclass(frozen=True)
class ScoringWeights:
    trend: float = 0.20
    relevance: float = 0.30
    educational_value: float = 0.20
    audience_interest: float = 0.15
    course_relevance: float = 0.15

    def as_dict(self) -> dict[str, float]:
        return {
            "trend": self.trend,
            "relevance": self.relevance,
            "educational_value": self.educational_value,
            "audience_interest": self.audience_interest,
            "course_relevance": self.course_relevance,
        }


@dataclass(frozen=True)
class ScoringInput:
    title: str
    description: str
    keyword: str
    category_slug: str
    # "ai" or "academic"; user-defined categories pick one editorial profile.
    content_profile: str = ""
    sources: Sequence[Any] = field(default_factory=tuple)
    courses: Sequence[Course] = field(default_factory=tuple)
    reference_date: datetime | None = None


@dataclass(frozen=True)
class ScoreResult:
    trend: float
    relevance: float
    educational_value: float
    audience_interest: float
    course_relevance: float
    overall: float
    long_form_score: float
    long_form_suitability: str
    recommendation_reason: str
    content_angle: str
    matched_course: str | None = None

    def as_scores(self) -> dict[str, float]:
        return {
            "trend": self.trend,
            "relevance": self.relevance,
            "educational_value": self.educational_value,
            "audience_interest": self.audience_interest,
            "course_relevance": self.course_relevance,
            "overall": self.overall,
        }


class TopicScoringService:
    """Deterministic, explainable scoring. No ML infrastructure required."""

    def __init__(self, weights: ScoringWeights | None = None) -> None:
        self.weights = weights or ScoringWeights()

    def score(self, data: ScoringInput) -> ScoreResult:
        now = data.reference_date or datetime.utcnow()
        title = data.title.casefold()
        text = f"{data.title} {data.description} {data.keyword}".casefold()

        trend = self._trend_score(text, now.year, len(data.sources))
        profile = data.content_profile or data.category_slug
        relevance = self._relevance_score(title, text, data.keyword, profile)
        educational = self._educational_score(text)
        audience = self._audience_score(text, profile)
        course_relevance, matched_course = self._course_score(text, data.keyword, data.courses)

        weights = self.weights.as_dict()
        total_weight = sum(weights.values()) or 1.0
        overall = (
            trend * weights["trend"]
            + relevance * weights["relevance"]
            + educational * weights["educational_value"]
            + audience * weights["audience_interest"]
            + course_relevance * weights["course_relevance"]
        ) / total_weight
        overall = round(min(100.0, max(0.0, overall)), 2)
        long_form_score = round(0.5 * overall + 0.3 * educational + 0.2 * relevance, 2)

        if long_form_score >= 72 and educational >= 65:
            suitability = "high"
        elif long_form_score >= 55:
            suitability = "medium"
        else:
            suitability = "low"

        reason = self._recommendation_reason(
            relevance, educational, audience, course_relevance, len(data.sources), matched_course
        )
        angle = self._content_angle(data.keyword, profile)
        return ScoreResult(
            trend=trend,
            relevance=relevance,
            educational_value=educational,
            audience_interest=audience,
            course_relevance=course_relevance,
            overall=overall,
            long_form_score=long_form_score,
            long_form_suitability=suitability,
            recommendation_reason=reason,
            content_angle=angle,
            matched_course=matched_course,
        )

    @staticmethod
    def _trend_score(text: str, current_year: int, source_count: int) -> float:
        score = 45.0
        if str(current_year) in text:
            score += 25
        elif str(current_year - 1) in text:
            score += 12
        if any(marker in text for marker in ("launch", "release", "new ", "update", "announce", "جدید")):
            score += 10
        score += min(15.0, source_count * 3.0)
        return round(min(100.0, score), 2)

    @staticmethod
    def _relevance_score(title: str, text: str, keyword: str, category_slug: str) -> float:
        score = 55.0
        keyword_lower = keyword.casefold()
        if keyword_lower and keyword_lower in title:
            score += 20
        else:
            keyword_words = {word for word in normalize_text(keyword).split() if len(word) > 2}
            title_words = set(normalize_text(title).split())
            if keyword_words:
                overlap = len(keyword_words & title_words) / len(keyword_words)
                score += overlap * 15

        if category_slug == "ai":
            if any(
                term in text
                for term in (
                    "ai",
                    "agent",
                    "llm",
                    "model",
                    "machine learning",
                    "automation",
                )
            ):
                score += 10
        elif category_slug == "academic" and any(
            term in text
            for term in (
                "study",
                "learn",
                "exam",
                "student",
                "memory",
                "focus",
                "کنکور",
                "مطالعه",
                "یادگیری",
            )
        ):
            score += 10
        return round(min(100.0, score), 2)

    @staticmethod
    def _educational_score(text: str) -> float:
        score = 50.0
        if any(
            term in text
            for term in (
                "how to",
                "guide",
                "tutorial",
                "learn",
                "explain",
                "step",
                "روش",
                "آموزش",
                "راهنما",
                "چگونه",
            )
        ):
            score += 18
        if any(term in text for term in ("example", "case study", "مثال", "نمونه")):
            score += 10
        if any(marker in text for marker in ("1.", "2.", "3.", "first", "second")):
            score += 8
        if any(term in text for term in ("research", "evidence", "study found", "پژوهش")):
            score += 8
        return round(min(100.0, score), 2)

    @staticmethod
    def _audience_score(text: str, category_slug: str) -> float:
        score = 55.0
        if any(
            term in text
            for term in (
                "beginner",
                "for students",
                "practical",
                "productivity",
                "مبتدی",
                "دانشجو",
                "کاربردی",
            )
        ):
            score += 12
        if "?" in text or "؟" in text:
            score += 8
        if category_slug == "academic" and any(term in text for term in ("exam", "study", "focus", "کنکور", "تمرکز")):
            score += 10
        if category_slug == "ai" and any(term in text for term in ("business", "work", "career", "marketing", "کسب")):
            score += 10
        return round(min(100.0, score), 2)

    @staticmethod
    def _course_score(text: str, keyword: str, courses: Sequence[Course]) -> tuple[float, str | None]:
        keyword_norm = normalize_text(keyword)
        for course in courses:
            for related in course.related_keywords or []:
                related_norm = normalize_text(related)
                if related_norm and (
                    related_norm in keyword_norm or related_norm in text or keyword_norm in related_norm
                ):
                    return 88.0, course.title
        if courses:
            return 52.0, None
        return 40.0, None

    @staticmethod
    def _recommendation_reason(
        relevance: float,
        educational: float,
        audience: float,
        course: float,
        source_count: int,
        matched_course: str | None,
    ) -> str:
        parts = [
            f"Relevant to the category ({relevance:.0f}/100)",
            f"educational value {educational:.0f}/100",
            f"audience interest {audience:.0f}/100",
            f"supported by {source_count} source(s)",
        ]
        if matched_course:
            parts.append(f"aligned with the course '{matched_course}' ({course:.0f}/100)")
        return "; ".join(parts) + "."

    @staticmethod
    def _content_angle(keyword: str, category_slug: str) -> str:
        if category_slug == "ai":
            return (
                f"Explain {keyword} through one concrete workflow, a practical example, "
                "and a clear limitation readers should know before trying it."
            )
        return (
            f"Reframe {keyword} as an actionable study strategy, backed by evidence, "
            "with one realistic student scenario and a small next step."
        )
