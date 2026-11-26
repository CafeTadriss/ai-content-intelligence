"""Image provider factory.

Resolves the active ``ImageProviderConfig`` row into a live provider. The API
key is fetched from the environment variable referenced by the config — the
database never stores the key itself.

Supported provider types:

* ``mock`` — deterministic local PNG, no network.
* ``openai_images`` — any OpenAI-compatible ``/images/generations`` endpoint.
* ``openrouter_images`` — OpenRouter's image-generation endpoint (defaults to
  ``https://openrouter.ai/api/v1`` with an image model such as ``openrouter/auto``).
"""

from __future__ import annotations

import os

from app.core.config import Settings
from app.core.errors import BusinessRuleError
from app.models.intelligence import ImageProviderConfig
from app.providers.images.base import ImageProvider, ImageProviderError
from app.providers.images.mock import MockImageProvider
from app.providers.images.openai_compatible import OpenAICompatibleImageProvider
from app.providers.images.openrouter import OpenRouterImageProvider

DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "google/gemini-2.5-flash-image"


def build_image_provider(config: ImageProviderConfig, settings: Settings) -> ImageProvider:
    if config.provider_type == "mock":
        return MockImageProvider()

    if config.provider_type not in {"openai_images", "openrouter_images"}:
        raise BusinessRuleError(
            f"Unsupported image provider type '{config.provider_type}'.",
            details={"provider_type": config.provider_type},
        )

    api_key = resolve_api_key(config, settings)
    if not api_key:
        raise BusinessRuleError(
            f"The image API key is missing. Set the '{config.api_key_env_var}' environment "
            "variable (process environment or the .env deployment file), or configure an "
            "active image provider row with the name of the env var that holds the key.",
            details={"api_key_env_var": config.api_key_env_var},
        )

    if config.provider_type == "openai_images":
        return OpenAICompatibleImageProvider(
            base_url=config.base_url,
            api_key=api_key,
            model=config.model_name,
            settings=settings,
            size_map=(config.extra_settings or {}).get("size_map"),
        )

    extra = config.extra_settings or {}
    return OpenRouterImageProvider(
        base_url=config.base_url or DEFAULT_OPENROUTER_BASE_URL,
        api_key=api_key,
        model=config.model_name or DEFAULT_OPENROUTER_MODEL,
        settings=settings,
        size_map=extra.get("size_map"),
        referrer=extra.get("referrer"),
        title=extra.get("title"),
    )


def resolve_api_key(config: ImageProviderConfig, settings: Settings) -> str:
    """Resolve the provider key without ever storing or echoing it.

    Resolution order:
    1. The environment variable named by the config (DB-backed configs point
       at their own env var; the environment fallback uses ``IMAGE_API_KEY``).
    2. For the transient environment-fallback config, the application settings
       value — settings also read the ``.env`` deployment file, so setting
       ``IMAGE_API_KEY`` (plus optionally ``IMAGE_PROVIDER_BASE_URL`` and
       ``IMAGE_MODEL_NAME``) in ``.env`` is enough to generate images.
    """

    env_name = (config.api_key_env_var or "").strip()
    if env_name:
        direct = os.environ.get(env_name, "").strip()
        if direct:
            return direct
    if config.name == "env" and settings.image_api_key is not None:
        value = settings.image_api_key.get_secret_value().strip()
        if value:
            return value
    return ""


_resolve_api_key = resolve_api_key  # backwards-compatible private alias


__all__ = ["ImageProviderError", "build_image_provider"]
