"""Phase 1: LLM truncation detection.

A response that stopped because of the token ceiling (``finish_reason ==
"length"``) is never treated as a successful result, regardless of provider.
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from app.core.errors import ProviderError
from app.providers.llm.base import LLMRequest, LLMResponse
from app.providers.llm.client import StructuredLLMClient


class Demo(BaseModel):
    title: str


class _FakeProvider:
    name = "fake"
    model = "fake-model"

    def __init__(self, finish_reason: str | None) -> None:
        self.finish_reason = finish_reason

    def generate_structured(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            content={"title": "نتیجه‌ی ناقص"},
            raw_text='{"title": "نتیجه‌ی ناقص"',
            provider=self.name,
            model=self.model,
            finish_reason=self.finish_reason,
        )


def test_structured_client_rejects_truncated_output() -> None:
    client = StructuredLLMClient(_FakeProvider("length"), max_attempts=1)
    with pytest.raises(ProviderError) as excinfo:
        client.generate(
            Demo,
            system_prompt="s",
            user_prompt="u",
            prompt_name="demo",
            prompt_version=1,
        )
    assert excinfo.value.code == "llm_output_truncated"


def test_structured_client_accepts_clean_stop() -> None:
    client = StructuredLLMClient(_FakeProvider("stop"), max_attempts=1)
    payload, response = client.generate(
        Demo,
        system_prompt="s",
        user_prompt="u",
        prompt_name="demo",
        prompt_version=1,
    )
    assert payload.title == "نتیجه‌ی ناقص"
    assert response.finish_reason == "stop"


def test_missing_finish_reason_is_tolerated() -> None:
    # Providers that do not report a stop reason must not be rejected blindly.
    client = StructuredLLMClient(_FakeProvider(None), max_attempts=1)
    payload, _ = client.generate(
        Demo,
        system_prompt="s",
        user_prompt="u",
        prompt_name="demo",
        prompt_version=1,
    )
    assert payload.title == "نتیجه‌ی ناقص"


def test_openai_compatible_provider_raises_truncated_code(monkeypatch) -> None:
    """The HTTP provider maps finish_reason=length to a precise ProviderError."""

    from app.core.config import Settings
    from app.providers.llm.openai_compatible import OpenAICompatibleLLMProvider

    settings = Settings(llm_provider="openai_compatible", llm_api_key="test-key", environment="test")

    class FakeResponse:
        status_code = 200
        text = ""

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "model": "gpt-test",
                "choices": [
                    {"finish_reason": "length", "message": {"content": '{"summary": "partial'}}
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }

    provider = OpenAICompatibleLLMProvider(settings)
    request = LLMRequest(
        system_prompt="s",
        user_prompt="u",
        schema={"type": "object"},
        schema_name="demo",
    )
    monkeypatch.setattr(
        "httpx.Client.post",
        lambda *args, **kwargs: FakeResponse(),
    )
    with pytest.raises(ProviderError) as excinfo:
        provider.generate_structured(request)
    assert excinfo.value.code == "llm_output_truncated"
