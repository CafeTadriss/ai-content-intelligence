"""Keyless YouTube oEmbed fallback for partial manual metadata."""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class YouTubeOEmbedProvider:
    """Look up public video metadata without an API key.

    The oEmbed endpoint is best-effort: every failure returns an empty mapping
    so callers can persist a partial source instead of failing the submission.
    """

    name = "youtube_oembed"

    def __init__(
        self,
        oembed_url: str,
        timeout_seconds: float,
        client: httpx.Client | None = None,
    ) -> None:
        self.oembed_url = oembed_url
        self.timeout_seconds = timeout_seconds
        self._client = client

    def lookup(self, url: str) -> dict[str, Any]:
        params = {"url": url, "format": "json"}
        client = self._client or httpx.Client(timeout=httpx.Timeout(self.timeout_seconds), trust_env=False)
        try:
            response = client.get(self.oembed_url, params=params)
            if response.status_code != 200:
                return {}
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.info("youtube_oembed_failed", extra={"extra_fields": {"error": type(exc).__name__}})
            return {}
        finally:
            if self._client is None:
                client.close()

        return payload if isinstance(payload, dict) else {}


__all__ = ["YouTubeOEmbedProvider"]
