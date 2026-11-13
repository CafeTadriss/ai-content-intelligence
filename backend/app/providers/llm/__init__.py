"""LLM provider factory and shared exports."""

from __future__ import annotations

from app.core.config import Settings
from app.providers.llm.base import LLMProvider, LLMRequest, LLMResponse
from app.providers.llm.client import StructuredLLMClient
from app.providers.llm.mock import MockLLMProvider
from app.providers.llm.openai_compatible import OpenAICompatibleLLMProvider


def build_llm_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "mock":
        return MockLLMProvider(settings)
    if settings.llm_provider == "openai_compatible":
        return OpenAICompatibleLLMProvider(settings)
    raise ValueError(f"Unsupported LLM provider: {settings.llm_provider}")


__all__ = [
    "LLMProvider",
    "LLMRequest",
    "LLMResponse",
    "MockLLMProvider",
    "OpenAICompatibleLLMProvider",
    "StructuredLLMClient",
    "build_llm_provider",
]
