"""Provider-independent image-generation contracts.

The workflow is human-controlled: a prompt is written, shown to the user
("Copy Prompt"), explicitly approved, and only then handed to a provider.
The provider therefore receives the *exact approved prompt*, byte for byte.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ImageGenerationRequest:
    prompt: str
    aspect_ratio: str = "1:1"
    # Optional per-call tweaks; providers decide what to honour.
    metadata: dict | None = None


@dataclass
class ImageGenerationResult:
    image_bytes: bytes
    content_type: str
    provider: str
    model: str
    # Provider-reported size actually produced (best effort).
    requested_size: str | None = None


class ImageProviderError(Exception):
    """Raised for transport/protocol failures; never includes secret values."""


class ImageProvider:
    name: str
    model: str

    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        """Generate one image for the prompt. Implementations must be sync."""
        ...
