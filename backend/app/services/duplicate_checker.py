"""Duplicate detection with the two editorial rules.

Rule 1 (forbidden): the same topic, with the same angle and the same main
points, in a channel where it has already been published.

Rule 2 (allowed): the same topic with a different angle, depth or application,
provided the difference from the previous content is explicitly stated.

The checker combines vector similarity with token overlap. It never decides on
its own: it returns a structured verdict that services enforce.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.services.embeddings import EmbeddingsService, SimilarContent
from app.services.topic_processing import normalize_text

_TOKEN = re.compile(r"[\w\u0600-\u06ff]+", re.UNICODE)

_STOPWORDS = {
    "و",
    "در",
    "به",
    "از",
    "که",
    "این",
    "را",
    "با",
    "برای",
    "است",
    "آن",
    "یک",
    "تا",
    "هم",
    "یا",
    "بر",
    "ما",
    "شما",
    "آنها",
    "بود",
    "شد",
    "می",
    "های",
    "ها",
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "are",
    "was",
    "were",
    "will",
    "have",
    "has",
}


class DuplicateStatus(str, Enum):
    UNIQUE = "unique"
    ALLOWED_WITH_NOTE = "allowed_with_note"
    FORBIDDEN = "forbidden"


class DuplicateReason(str, Enum):
    UNIQUE = "unique"
    SAME_TOPIC_SAME_ANGLE = "same_topic_same_angle"
    SAME_TOPIC_NEW_ANGLE = "same_topic_new_angle"


@dataclass
class DuplicateCheck:
    status: DuplicateStatus
    reason: DuplicateReason
    similarity: float
    title_overlap: float
    angle_overlap: float
    requires_note: bool
    message: str
    matched_id: str | None = None
    matched_title: str | None = None
    matched_channel: str | None = None
    matched_link: str | None = None
    matched_published_at: str | None = None
    candidates: list[dict[str, object]] = field(default_factory=list)

    @property
    def is_blocking(self) -> bool:
        return self.status is DuplicateStatus.FORBIDDEN

    def as_metadata(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "reason": self.reason.value,
            "similarity": round(self.similarity, 4),
            "title_overlap": round(self.title_overlap, 4),
            "angle_overlap": round(self.angle_overlap, 4),
            "requires_note": self.requires_note,
            "matched_id": self.matched_id,
            "matched_title": self.matched_title,
            "matched_channel": self.matched_channel,
        }


def _tokens(text: str) -> set[str]:
    return {token for token in _TOKEN.findall(normalize_text(text or "")) if token not in _STOPWORDS and len(token) > 1}


def token_overlap(left: str, right: str) -> float:
    """Jaccard similarity over meaningful tokens (0..1)."""
    left_tokens = _tokens(left)
    right_tokens = _tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


class DuplicateChecker:
    """Evaluate a candidate against already-published content."""

    def __init__(self, db: Session, settings: Settings | None = None, service: EmbeddingsService | None = None) -> None:
        self.settings = settings or get_settings()
        self.embeddings = service or EmbeddingsService(db)

    def check(
        self,
        *,
        title: str,
        text: str = "",
        angle: str = "",
        category_slug: str,
        channel: str | None = None,
        distinctness_note: str | None = None,
        threshold: float | None = None,
    ) -> DuplicateCheck:
        """Compare a candidate with published content.

        ``channel`` limits the comparison to one publishing channel. When it is
        ``None`` the check is cross-channel and informational (used at topic
        discovery time).
        """
        similarity_threshold = threshold if threshold is not None else self.settings.duplicate_similarity_threshold
        query = f"{title}\n{angle}\n{text}"[:8000]
        candidates: list[SimilarContent] = self.embeddings.find_similar(
            text=query,
            category_slug=category_slug,
            channel=None,
            threshold=None,
            limit=max(self.settings.duplicate_max_results, 10),
        )
        if not candidates:
            return DuplicateCheck(
                status=DuplicateStatus.UNIQUE,
                reason=DuplicateReason.UNIQUE,
                similarity=0.0,
                title_overlap=0.0,
                angle_overlap=0.0,
                requires_note=False,
                message="No similar published content was found.",
            )

        title_limit = self.settings.duplicate_title_overlap_threshold
        angle_limit = self.settings.duplicate_angle_overlap_threshold
        note_provided = bool(distinctness_note and len(distinctness_note.strip()) >= 20)

        scored: list[tuple[tuple[bool, bool, bool, float], SimilarContent, float, float, bool]] = []
        for candidate in candidates:
            matched = candidate.content
            title_overlap = token_overlap(title, matched.title)
            angle_overlap = token_overlap(angle or title, matched.angle or matched.title)
            same_channel = channel is not None and matched.channel == channel
            topic_match = title_overlap >= title_limit
            angle_match = angle_overlap >= angle_limit
            rank = (topic_match, same_channel, angle_match, candidate.similarity)
            scored.append((rank, candidate, title_overlap, angle_overlap, same_channel))

        _, best, title_overlap, angle_overlap, same_channel = max(scored, key=lambda item: item[0])
        matched = best.content
        topic_match = title_overlap >= title_limit
        angle_match = angle_overlap >= angle_limit

        if not topic_match and best.similarity < similarity_threshold:
            return DuplicateCheck(
                status=DuplicateStatus.UNIQUE,
                reason=DuplicateReason.UNIQUE,
                similarity=best.similarity,
                title_overlap=title_overlap,
                angle_overlap=angle_overlap,
                requires_note=False,
                message="No similar published content was found.",
            )

        # Rule 1: same topic + same angle in the same channel is forbidden.
        # An explicit note cannot override this rule.
        if topic_match and angle_match and (same_channel or channel is None):
            return DuplicateCheck(
                status=DuplicateStatus.FORBIDDEN,
                reason=DuplicateReason.SAME_TOPIC_SAME_ANGLE,
                similarity=best.similarity,
                title_overlap=title_overlap,
                angle_overlap=angle_overlap,
                requires_note=True,
                message=(
                    "این موضوع با همان زاویه و همان نکات اصلی قبلاً منتشر شده است. "
                    "انتشار دوباره در همان کانال مجاز نیست؛ زاویه یا عمق متفاوت را صریحاً بنویسید."
                ),
                matched_id=str(matched.id),
                matched_title=matched.title,
                matched_channel=matched.channel,
                matched_link=matched.link,
                matched_published_at=matched.published_at.isoformat() if matched.published_at else None,
            )

        # Rule 2: same or very similar topic with a different angle/depth — allowed
        # only when the difference is explicitly stated.
        reason = DuplicateReason.SAME_TOPIC_NEW_ANGLE
        return DuplicateCheck(
            status=DuplicateStatus.ALLOWED_WITH_NOTE,
            reason=reason,
            similarity=best.similarity,
            title_overlap=title_overlap,
            angle_overlap=angle_overlap,
            requires_note=not note_provided,
            message=(
                "موضوع مشابه قبلاً منتشر شده است. اگر زاویه، عمق یا کاربرد متفاوت است، "
                "تفاوت را صریحاً در یادداشت تمایز بنویسید."
            ),
            matched_id=str(matched.id),
            matched_title=matched.title,
            matched_channel=matched.channel,
            matched_link=matched.link,
            matched_published_at=matched.published_at.isoformat() if matched.published_at else None,
        )

    def must_block(self, result: DuplicateCheck, distinctness_note: str | None) -> bool:
        """Final gate used before publishing: forbidden, or allowed but no note given."""
        if result.status is DuplicateStatus.FORBIDDEN:
            return True
        return result.status is DuplicateStatus.ALLOWED_WITH_NOTE and not (distinctness_note or "").strip()


__all__ = [
    "DuplicateCheck",
    "DuplicateChecker",
    "DuplicateReason",
    "DuplicateStatus",
    "token_overlap",
]
