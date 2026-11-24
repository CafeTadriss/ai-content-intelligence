"""OpenRouter image-generation provider.

OpenRouter exposes a dedicated image API at ``POST {base_url}/images``. It is
close to the OpenAI image shape (``data[].b64_json`` / ``data[].url``) but adds
OpenRouter-specific defaults:

* default base URL points at ``https://openrouter.ai/api/v1``
* image models are addressed directly (e.g. ``google/gemini-2.5-flash-image``)
* aspect ratios are sent as ``aspect_ratio`` rather than vendor pixel sizes
* OpenRouter expects ``X-Title`` / ``HTTP-Referer`` attribution headers;
  ``extra_settings`` may carry ``referrer`` / ``title``.

The API key is read from the environment variable named by the stored config
and never persisted, logged, or echoed in error messages.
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

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
# Default image model; override per config through ``model_name`` / env.
DEFAULT_MODEL = "google/gemini-2.5-flash-image"

DEFAULT_SIZE_MAP = {
    "1:1": "1024x1024",
    "9:16": "1024x1792",
    "16:9": "1792x1024",
    "4:5": "1024x1280",
}


class OpenRouterImageProvider:
    name = "openrouter_images"

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        api_key: str,
        model: str = DEFAULT_MODEL,
        settings: Settings,
        size_map: dict | None = None,
        referrer: str | None = None,
        title: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.settings = settings
        self.size_map = {**DEFAULT_SIZE_MAP, **(size_map or {})}
        self.referrer = referrer or ""
        self.title = title or ""

    def generate(self, request: ImageGenerationRequest) -> ImageGenerationResult:
        size = self.size_map.get(request.aspect_ratio, self.size_map.get("1:1", "1024x1024"))
        aspect_ratio = request.aspect_ratio if request.aspect_ratio in self.size_map else "1:1"
        payload = {
            "model": self.model,
            "prompt": request.prompt,
            "n": 1,
            "aspect_ratio": aspect_ratio,
            "response_format": "b64_json",
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        if self.title:
            headers["X-Title"] = self.title
        if self.referrer:
            headers["HTTP-Referer"] = self.referrer

        timeout = self.settings.image_http_timeout_seconds
        try:
            with httpx.Client(timeout=timeout) as client:
                response = client.post(f"{self.base_url}/images", json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()
                first = (data.get("data") or [{}])[0]
                if data.get("error"):
                    raise ImageProviderError("Image provider returned an error")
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
            content_type=first.get("media_type") or "image/png",
            provider=self.name,
            model=self.model,
            requested_size=size,
        )

    @staticmethod
    def _download(client: httpx.Client, url: str) -> bytes:
        downloaded = client.get(url)
        downloaded.raise_for_status()
        return downloaded.content


__all__ = ["OpenRouterImageProvider"]
