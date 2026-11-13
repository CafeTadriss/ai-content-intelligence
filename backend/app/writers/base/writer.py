"""Base implementation shared by the four channel writers."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

from pydantic import BaseModel

from app.core.config import Settings
from app.models.enums import ContentChannel
from app.prompts import read_writer_prompt, render_writer_prompt
from app.providers.llm.client import StructuredLLMClient
from app.writers.base.context import WriterContext, WriterResult
from app.writers.base.errors import WriterValidationError

logger = logging.getLogger(__name__)

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class BaseContentWriter(ABC, Generic[SchemaT]):
    channel: ContentChannel
    prompt_name: str
    prompt_version: int = 1
    task: str
    output_schema: type[SchemaT]

    # Prompt files relative to app/writers/.
    base_system_file = "base/prompts/system_v1.md"
    persian_rules_file = "base/prompts/persian_rules_v1.md"
    system_file: str
    template_file: str
    user_file: str

    def __init__(self, llm: StructuredLLMClient, settings: Settings) -> None:
        self.llm = llm
        self.settings = settings

    # --------------------------------------------------------------- interface

    def generate(self, context: WriterContext) -> WriterResult:
        feedback = ""
        last_errors: list[str] = []
        for attempt in range(1, self.settings.writer_max_attempts + 1):
            system_prompt = self.build_system_prompt(context)
            user_prompt = self.build_user_prompt(context)
            if feedback:
                user_prompt += (
                    "\n\nIMPORTANT CORRECTIONS: Your previous draft failed these checks:\n"
                    + "\n".join(f"- {error}" for error in feedback)
                    + "\nRewrite the JSON so every check passes. Keep all factual claims "
                    "traceable to the supplied Research Brief."
                )

            draft, response = self.llm.generate(
                self.output_schema,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                prompt_name=self.prompt_name,
                prompt_version=self.prompt_version,
                metadata={
                    "task": self.task,
                    "context": self._mock_context(context),
                },
                temperature=self.temperature,
                max_output_tokens=self.max_output_tokens,
            )
            errors = self.validate(draft, context)
            if not errors:
                title, body = self.render(draft)
                return WriterResult(
                    channel=self.channel,
                    topic_id=context.topic_id,
                    title=title,
                    body=body,
                    structured_output=draft.model_dump(mode="json"),
                    prompt_name=self.prompt_name,
                    prompt_version=self.prompt_version,
                    provider=response.provider,
                    model=response.model,
                    token_usage={
                        "input_tokens": response.input_tokens,
                        "output_tokens": response.output_tokens,
                        "request_duration_ms": response.request_duration_ms,
                        "estimated_cost_usd": response.estimated_cost_usd,
                    },
                    metadata={"attempt": attempt},
                )
            last_errors = errors
            feedback = errors
            logger.warning(
                "writer_validation_failed",
                extra={
                    "topic_id": str(context.topic_id),
                    "channel": self.channel.value,
                    "extra_fields": {"attempt": attempt, "errors": errors},
                },
            )

        summary = "; ".join(last_errors) or "no validation details were reported"
        raise WriterValidationError(
            f"{self.channel.value} writer output failed validation: {summary}",
            details={"errors": last_errors},
        )

    # ------------------------------------------------------------ prompt build

    def build_system_prompt(self, context: WriterContext) -> str:
        return "\n\n".join(
            [
                read_writer_prompt(self.base_system_file).strip(),
                read_writer_prompt(self.persian_rules_file).strip(),
                read_writer_prompt(self.system_file).strip(),
                self.build_category_guideline(context),
                read_writer_prompt(self.template_file).strip(),
            ]
        )

    def build_user_prompt(self, context: WriterContext) -> str:
        return render_writer_prompt(
            self.user_file,
            **self.prompt_values(context),
        )

    def build_category_guideline(self, context: WriterContext) -> str:
        return ""

    @abstractmethod
    def prompt_values(self, context: WriterContext) -> dict[str, str]: ...

    @abstractmethod
    def validate(self, draft: SchemaT, context: WriterContext) -> list[str]: ...

    @abstractmethod
    def render(self, draft: SchemaT) -> tuple[str, str]:
        """Return (title, body) for persistence."""

    def _mock_context(self, context: WriterContext) -> dict[str, Any]:
        return {
            "topic": context.topic_title,
            "category_slug": context.category_slug,
            "summary": context.brief.summary,
            "source_urls": context.brief.source_urls,
            "course": context.brief.course,
            "signature": self.signature_for(context),
        }

    def signature_for(self, context: WriterContext) -> str:
        return ""

    @property
    def temperature(self) -> float:
        return 0.5

    @property
    def max_output_tokens(self) -> int:
        return 4000

    def _common_prompt_values(self, context: WriterContext) -> dict[str, str]:
        return {
            "topic": context.topic_title,
            "category": context.category_slug,
            "category_name": context.category_name,
            "brief_block": context.brief.render(),
            "source_list": "\n".join(context.brief.source_urls) or "(none)",
            "course_block": self._course_block(context),
            "signature": self.signature_for(context),
            "series": self.settings.telegram_academic_series,
            "closing": self.settings.telegram_academic_closing,
        }

    @staticmethod
    def _course_block(context: WriterContext) -> str:
        if context.brief.course:
            course = context.brief.course
            return (
                f"{course.get('title')} — {course.get('department')} — "
                f"{course.get('url') or 'URL not supplied; do not invent one'}"
            )
        return "No relevant course was supplied; do not invent one."
