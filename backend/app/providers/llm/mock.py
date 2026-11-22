"""Deterministic local LLM provider for development and automated tests.

This provider does not call any external service. It is explicitly selected via
``LLM_PROVIDER=mock`` and is never used silently in production. It exists so the
entire weekly workflow can be exercised without an API key. Output quality is
intentionally basic; structural contracts, traceability and business rules are
still enforced by the same validators used with a real model.
"""

from __future__ import annotations

import hashlib
import time

from app.core.config import Settings
from app.core.errors import ProviderError
from app.providers.llm.base import LLMRequest, LLMResponse


class MockLLMProvider:
    name = "mock"
    model = "mock-deterministic-v1"

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings

    def generate_structured(self, request: LLMRequest) -> LLMResponse:
        started = time.perf_counter()
        task = str(request.metadata.get("task") or "")
        context = request.metadata.get("context") or {}
        if not task:
            raise ProviderError("Mock provider requires metadata.task")

        from app.providers.llm.mock_responses import build_mock_response

        content = build_mock_response(task, context)
        raw = str(content)
        duration_ms = int((time.perf_counter() - started) * 1000)
        input_tokens = max(1, len(request.system_prompt + request.user_prompt) // 4)
        output_tokens = max(1, len(raw) // 4)
        return LLMResponse(
            content=content,
            raw_text=raw,
            provider=self.name,
            model=self.model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            request_duration_ms=duration_ms,
            estimated_cost_usd=0.0,
            finish_reason="stop",
        )

    @staticmethod
    def fingerprint(value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
