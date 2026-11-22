"""Provider-independent LLM contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class LLMRequest:
    system_prompt: str
    user_prompt: str
    schema: dict[str, Any]
    schema_name: str
    temperature: float = 0.4
    max_output_tokens: int = 4000
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMResponse:
    content: dict[str, Any]
    raw_text: str
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    request_duration_ms: int | None = None
    estimated_cost_usd: float | None = None
    # Provider-reported stop reason. ``"length"`` means the model hit the token
    # ceiling and the payload is incomplete; callers must never treat it as a
    # valid result.
    finish_reason: str | None = None


class LLMProvider(Protocol):
    name: str
    model: str

    def generate_structured(self, request: LLMRequest) -> LLMResponse:
        """Return a JSON object conforming to the requested schema.

        Raises ``ProviderError`` on transport or protocol failures. Output
        schema validation is the responsibility of ``StructuredLLMClient``.
        """
        ...
