"""Writer contracts shared by all four independent channel writers."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.models.enums import ContentChannel


@dataclass(frozen=True)
class BriefContext:
    """Immutable projection of a Research Brief for prompt construction."""

    topic_title: str
    category_slug: str
    summary: str
    why_matters: str
    key_facts: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    examples: list[str]
    statistics: list[dict[str, Any]]
    audience_questions: list[str]
    content_angle: str
    suggested_cta: str
    sources: list[dict[str, Any]]
    course: dict[str, Any] | None
    version: int

    @property
    def source_urls(self) -> list[str]:
        return [str(source.get("url")) for source in self.sources if source.get("url")]

    def render(self) -> str:
        def cited(items: list[dict[str, Any]]) -> str:
            if not items:
                return "- (none supplied)"
            lines = []
            for item in items:
                statement = item.get("statement") or item.get("description") or item
                indexes = item.get("source_indexes") if isinstance(item, dict) else None
                citation = f" [sources: {', '.join(map(str, indexes))}]" if indexes else ""
                lines.append(f"- {statement}{citation}")
            return "\n".join(lines)

        stats = self.statistics or []
        stat_lines = (
            "\n".join(f"- {item.get('statement')} {item.get('value') or ''}".strip() for item in stats)
            if stats
            else "- (none supplied; do not invent statistics)"
        )
        course_block = "No specific course was matched; do not invent a course or URL."
        if self.course:
            course_block = (
                f"{self.course.get('title')} — {self.course.get('department')} — "
                f"URL: {self.course.get('url') or 'NOT SUPPLIED (do not invent)'}"
            )
        source_lines = (
            "\n".join(
                f"[{source.get('index', index + 1)}] {source.get('title')} — {source.get('url')} "
                f"(quality: {source.get('quality', 'unknown')})"
                for index, source in enumerate(self.sources)
            )
            or "(no sources supplied)"
        )
        questions = "\n".join(f"- {question}" for question in self.audience_questions) or "- (none)"

        return (
            f"TOPIC: {self.topic_title}\n"
            f"CATEGORY: {self.category_slug}\n"
            f"RESEARCH BRIEF VERSION: {self.version}\n\n"
            f"SUMMARY:\n{self.summary}\n\n"
            f"WHY IT MATTERS:\n{self.why_matters}\n\n"
            f"KEY FACTS:\n{cited(self.key_facts)}\n\n"
            f"CLAIMS:\n{cited(self.claims)}\n\n"
            f"EVIDENCE:\n{cited(self.evidence)}\n\n"
            f"EXAMPLES:\n{cited([{'statement': e} for e in self.examples])}\n\n"
            f"STATISTICS:\n{stat_lines}\n\n"
            f"AUDIENCE QUESTIONS:\n{questions}\n\n"
            f"RECOMMENDED ANGLE:\n{self.content_angle}\n\n"
            f"SUGGESTED CTA:\n{self.suggested_cta}\n\n"
            f"COURSE:\n{course_block}\n\n"
            f"SOURCES (only these URLs may be cited):\n{source_lines}"
        )


@dataclass
class WriterContext:
    topic_id: uuid.UUID
    topic_title: str
    category_slug: str
    category_name: str
    brief: BriefContext
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class WriterResult:
    channel: ContentChannel
    topic_id: uuid.UUID
    title: str
    body: str
    structured_output: dict[str, Any]
    prompt_name: str
    prompt_version: int
    provider: str
    model: str
    token_usage: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)


class ContentWriter(Protocol):
    channel: ContentChannel
    prompt_name: str
    prompt_version: int

    def generate(self, context: WriterContext) -> WriterResult: ...
