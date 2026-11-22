"""OpenAI-compatible chat-completions provider (no vendor SDK dependency)."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import httpx

from app.core.config import Settings
from app.core.errors import ProviderError
from app.providers.llm.base import LLMRequest, LLMResponse

logger = logging.getLogger(__name__)


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


class OpenAICompatibleLLMProvider:
    name = "openai_compatible"

    def __init__(self, settings: Settings) -> None:
        if not settings.llm_api_key:
            raise ProviderError(
                "LLM API key is not configured",
                details={"provider": settings.llm_provider},
            )
        self.settings = settings
        self.model = settings.llm_model
        self._api_key = settings.llm_api_key.get_secret_value()
        self._url = f"{settings.llm_base_url.rstrip('/')}/chat/completions"

    def generate_structured(self, request: LLMRequest) -> LLMResponse:
        response_format: dict[str, Any] | None = {
            "type": "json_schema",
            "json_schema": {
                "name": request.schema_name,
                "strict": True,
                "schema": request.schema,
            },
        }
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "temperature": request.temperature,
            "max_tokens": request.max_output_tokens,
        }

        last_error: str | None = None
        for attempt in range(self.settings.llm_max_retries + 1):
            if response_format is not None:
                payload["response_format"] = response_format
            started = time.perf_counter()
            try:
                proxy = self.settings.llm_proxy_url if self.settings.llm_proxy_url else None
                with httpx.Client(
                    timeout=httpx.Timeout(self.settings.llm_timeout_seconds),
                    trust_env=False,
                    proxy=proxy,
                    verify=False,
                ) as client:
                    response = client.post(
                        self._url,
                        headers={
                            "Authorization": f"Bearer {self._api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
            except httpx.TimeoutException:
                last_error = "LLM request timed out"
                logger.warning("llm_timeout", extra={"extra_fields": {"attempt": attempt + 1}})
                self._backoff(attempt)
                continue
            except httpx.HTTPError as exc:
                last_error = f"LLM transport error: {exc}"
                self._backoff(attempt)
                continue

            duration_ms = int((time.perf_counter() - started) * 1000)

            if response.status_code == 400 and response_format is not None:
                # Some compatible servers do not implement json_schema. Fall back
                # to json_object, then to plain JSON parsing.
                response_format = {"type": "json_object"} if response_format["type"] == "json_schema" else None
                last_error = f"Structured output rejected: {response.text[:500]}"
                continue

            if response.status_code in {429, 500, 502, 503, 504}:
                last_error = f"LLM provider returned HTTP {response.status_code}"
                logger.warning(
                    "llm_retryable_status",
                    extra={"extra_fields": {"status": response.status_code, "attempt": attempt + 1}},
                )
                self._backoff(attempt)
                continue

            if response.status_code >= 400:
                raise ProviderError(
                    "LLM provider rejected the request",
                    details={"status": response.status_code, "body": response.text[:500]},
                )

            try:
                data = response.json()
                choice = data["choices"][0]
                content_text = choice["message"]["content"]
                finish_reason = choice.get("finish_reason")
                if finish_reason == "length":
                    # Truncated JSON cannot be trusted or repaired by a retry
                    # with the same ceiling, so fail fast with a precise code.
                    raise ProviderError(
                        "LLM output was truncated because max_tokens was reached",
                        code="llm_output_truncated",
                        details={
                            "model": data.get("model") or self.model,
                            "max_tokens": request.max_output_tokens,
                            "finish_reason": finish_reason,
                        },
                    )
                # A truncated payload is still parsed so the caller can inspect
                # it, but ``finish_reason`` lets the structured client reject it
                # with a precise, provider-independent error.
                content = json.loads(_strip_code_fences(content_text))
                if not isinstance(content, dict):
                    raise ValueError("LLM output is not a JSON object")
            except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
                last_error = f"Malformed LLM response: {exc}"
                logger.warning(
                    "llm_malformed_response",
                    extra={"extra_fields": {"attempt": attempt + 1, "error": str(exc)}},
                )
                self._backoff(attempt)
                continue

            usage = data.get("usage") or {}
            input_tokens = usage.get("prompt_tokens")
            output_tokens = usage.get("completion_tokens")
            estimated_cost = None
            if input_tokens is not None and output_tokens is not None:
                estimated_cost = round(
                    (input_tokens / 1000) * self.settings.llm_estimated_cost_per_1k_input
                    + (output_tokens / 1000) * self.settings.llm_estimated_cost_per_1k_output,
                    6,
                )
            return LLMResponse(
                content=content,
                raw_text=content_text,
                provider=self.name,
                model=data.get("model") or self.model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                request_duration_ms=duration_ms,
                estimated_cost_usd=estimated_cost,
                finish_reason=finish_reason,
            )

        raise ProviderError(
            "LLM provider failed after retries",
            details={"reason": last_error, "model": self.model},
        )

    def _backoff(self, attempt: int) -> None:
        if attempt < self.settings.llm_max_retries:
            time.sleep(min(8.0, 1.5 * (2**attempt)))
