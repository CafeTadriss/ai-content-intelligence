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
        proxy_url: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.oembed_url = oembed_url
        self.timeout_seconds = timeout_seconds
        self._proxy_url = proxy_url or ""
        self._client = client

    def lookup(self, url: str) -> dict[str, Any]:
        params = {"url": url, "format": "json"}
        proxy = self._proxy_url if self._proxy_url else None
        client = self._client or httpx.Client(
            timeout=httpx.Timeout(self.timeout_seconds),
            trust_env=False,
            proxy=proxy,
            verify=False,
        )
        try:
            response = client.get(self.oembed_url, params=params)
            if response.status_code != 200:
                logger.warning(
                    "youtube_oembed_non_200",
                    extra={"extra_fields": {"status_code": response.status_code, "proxy": bool(proxy)}},
                )
                return {}
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning(
                "youtube_oembed_failed",
                extra={
                    "extra_fields": {
                        "error": type(exc).__name__,
                        "proxy": bool(proxy),
                        "hint": "" if proxy else "Set YOUTUBE_PROXY_URL if YouTube is not directly reachable",
                    }
                },
            )
            return {}
        finally:
            if self._client is None:
                client.close()

        return payload if isinstance(payload, dict) else {}


__all__ = ["YouTubeOEmbedProvider"]
