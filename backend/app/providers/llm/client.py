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
        from app.telemetry import get_tracer, record_llm_tokens, record_span_error, record_span_ok

        prompt = user_prompt
        last_error: str | None = None
        last_issues: list[str] = []
        schema_contract = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        for attempt in range(1, self.max_attempts + 1):
            # Phase 7: one span per LLM attempt — the provider call plus the
            # schema validation that accepts or rejects its output. Attributes
            # carry prompt/attempt/token counts only, never prompt bodies.
            with get_tracer().start_as_current_span(
                "llm.generate",
                attributes={
                    "llm.prompt": prompt_name,
                    "llm.prompt_version": prompt_version,
                    "llm.attempt": attempt,
                    "llm.provider": self.provider.name,
                    "llm.model": self.provider.model,
                },
            ) as span:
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
                try:
                    response = self.provider.generate_structured(request)
                except Exception as exc:
                    # The context manager also records this; explicit is fine.
                    record_span_error(span, exc)
                    raise
                span.set_attribute("llm.input_tokens", response.input_tokens or 0)
                span.set_attribute("llm.output_tokens", response.output_tokens or 0)
                record_llm_tokens(
                    response.provider,
                    response.model,
                    prompt_name,
                    input_tokens=response.input_tokens or 0,
                    output_tokens=response.output_tokens or 0,
                )

                # Provider-agnostic truncation guard. A provider may return a
                # parseable but incomplete object; it must never be accepted.
                if (response.finish_reason or "").lower() == "length":
                    exc = ProviderError(
                        f"LLM output for '{prompt_name}' was truncated at the token limit",
                        code="llm_output_truncated",
                        details={
                            "prompt_name": prompt_name,
                            "max_output_tokens": max_output_tokens,
                            "provider": response.provider,
                            "model": response.model,
                        },
                    )
                    record_span_error(span, exc)
                    raise exc
                try:
                    validated = schema.model_validate(response.content)
                except ValidationError as exc:
                    # A validation failure is not re-raised here (the retry
                    # loop rebuilds the prompt), so record it on the span.
                    record_span_error(span, exc)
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
                else:
                    record_span_ok(span)
                    return validated, response

        summary = "; ".join(last_issues[:4])
        message = f"LLM output for '{prompt_name}' failed schema validation"
        if summary:
            message = f"{message}: {summary}"[:900]
        raise ProviderError(
            message,
            details={"validation_error": last_error, "issues": last_issues},
        )
