"""OpenAI-compatible image-generation provider (no vendor SDK).

Talks to any endpoint exposing ``POST {base_url}/images/generations``. The API
key is read from the environment variable named by the stored config; the key
itself is never persisted, logged, or echoed in error messages.
"""

from __future__ import annotations

import base64
import binascii
import logging

import httpx

from app.core.config import Settings
from app.providers.images.base import (
    ImageGenerationRequest,
    ImageGenerationResult,
    ImageProviderError,
)

logger = logging.getLogger(__name__)

# Default pixel sizes per aspect ratio; overridable per config via
# ``extra_settings.size_map`` because OpenAI-compatible vendors disagree here.
DEFAULT_SIZE_MAP = {
    "1:1": "1024x1024",
    "9:16": "1024x1792",
    "16:9": "1792x1024",
    "4:5": "1024x1280",
}


class OpenAICompatibleImageProvider:
    name = "openai_images"

    def __init__(
        self, *, base_url: str, api_key: str, model: str, settings: Settings, size_map: dict | None = None
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.settings = settings
        self.size_map = {**DEFAULT_SIZE_MAP, **(size_map or {})}

    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        size = self.size_map.get(request.aspect_ratio, self.size_map.get("1:1", "1024x1024"))
        payload = {
            "model": self.model,
            "prompt": request.prompt,
            "n": 1,
            "size": size,
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        timeout = self.settings.image_http_timeout_seconds
        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.post(f"{self.base_url}/images/generations", json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()
                first = (data.get("data") or [{}])[0]
                if first.get("b64_json"):
                    image_bytes = base64.b64decode(first["b64_json"])
                elif first.get("url"):
                    image_bytes = self._download(client, first["url"])
                else:
                    raise ImageProviderError("Image response contained neither b64_json nor url")
        except httpx.HTTPStatusError as exc:
            # Never include the API key or full response body in errors.
            raise ImageProviderError(
                f"Image provider returned HTTP {exc.response.status_code}"
            ) from exc
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, binascii.Error) as exc:
            raise ImageProviderError(f"Image generation failed: {type(exc).__name__}") from exc

        return ImageGenerationResult(
            image_bytes=image_bytes,
            content_type="image/png",
            provider=self.name,
            model=self.model,
            requested_size=size,
        )

    @staticmethod
    def _download(client: httpx.Client, url: str) -> bytes:
        downloaded = client.get(url)
        downloaded.raise_for_status()
        return downloaded.content
