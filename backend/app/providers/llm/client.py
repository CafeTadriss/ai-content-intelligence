"""Structured generation wrapper with schema validation and retry feedback."""

from __future__ import annotations

import json
import logging
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.core.errors import ProviderError
from app.providers.llm.base import LLMProvider, LLMRequest, LLMResponse

logger = logging.getLogger(__name__)

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class StructuredLLMClient:
    def __init__(self, provider: LLMProvider, *, max_attempts: int = 2) -> None:
        self.provider = provider
        self.max_attempts = max_attempts

    def generate(
        self,
        schema: type[SchemaT],
        *,
        system_prompt: str,
        user_prompt: str,
        prompt_name: str,
        prompt_version: int,
        metadata: dict[str, Any] | None = None,
        temperature: float = 0.4,
        max_output_tokens: int = 4000,
    ) -> tuple[SchemaT, LLMResponse]:
        prompt = user_prompt
        last_error: str | None = None
        last_issues: list[str] = []
        schema_contract = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        for attempt in range(1, self.max_attempts + 1):
            request = LLMRequest(
                system_prompt=system_prompt,
                user_prompt=prompt,
                schema=schema.model_json_schema(),
                schema_name=prompt_name,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
                metadata={
                    **(metadata or {}),
                    "prompt_name": prompt_name,
                    "prompt_version": prompt_version,
                    "attempt": attempt,
                },
            )
            response = self.provider.generate_structured(request)
            # Provider-agnostic truncation guard. A provider may return a
            # parseable but incomplete object; it must never be accepted.
            if (response.finish_reason or "").lower() == "length":
                raise ProviderError(
                    f"LLM output for '{prompt_name}' was truncated at the token limit",
                    code="llm_output_truncated",
                    details={
                        "prompt_name": prompt_name,
                        "max_output_tokens": max_output_tokens,
                        "provider": response.provider,
                        "model": response.model,
                    },
                )
            try:
                validated = schema.model_validate(response.content)
                return validated, response
            except ValidationError as exc:
                last_error = str(exc)
                last_issues = [
                    f"{'.'.join(str(part) for part in error['loc']) or '<root>'}: {error['msg']}"
                    for error in exc.errors()[:6]
                ]
                logger.warning(
                    "llm_schema_validation_failed",
                    extra={
                        "extra_fields": {
                            "prompt_name": prompt_name,
                            "prompt_version": prompt_version,
                            "attempt": attempt,
                            "errors": exc.errors()[:5],
                            "raw_output": response.raw_text[:1500],
                        }
                    },
                )
                if attempt < self.max_attempts:
                    prompt = (
                        user_prompt
                        + "\n\nIMPORTANT: Your previous response was rejected by the JSON "
                        + "schema validator.\nValidation errors:\n"
                        + "\n".join(f"- {issue}" for issue in last_issues)
                        + "\nReturn a corrected JSON object that uses EXACTLY the required "
                        + "top-level keys and nested keys. Do not rename keys, do not add "
                        + "extra keys, and do not wrap the JSON in Markdown fences.\n"
                        + "Required JSON Schema:\n"
                        + schema_contract
                    )

        summary = "; ".join(last_issues[:4])
        message = f"LLM output for '{prompt_name}' failed schema validation"
        if summary:
            message = f"{message}: {summary}"[:900]
        raise ProviderError(
            message,
            details={"validation_error": last_error, "issues": last_issues},
        )
