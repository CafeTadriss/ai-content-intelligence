"""Tavily search provider (native REST API).

Tavily is the primary search provider. Only the normalized ``SearchResult``
shape leaves this module; callers never see Tavily's payload or the API key.

The key is read from ``Settings.tavily_api_key`` (``SecretStr``) and sent as a
bearer token. It is never logged, stored on a result, or returned by an
endpoint. Errors are classified so the search service can record *why* it
fell back instead of a generic failure.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.errors import ProviderError
from app.providers.search.base import SearchResult

logger = logging.getLogger(__name__)

_PROVIDER = "tavily"


class TavilyError(ProviderError):
    """A classified Tavily failure with a stable ``reason`` code."""

    def __init__(
        self,
        message: str,
        *,
        reason: str,
        status_code: int | None = None,
    ) -> None:
        super().__init__(
            message,
            details={"provider": _PROVIDER, "reason": reason, "status_code": status_code},
        )
        self.reason = reason
        self.status_code = status_code


def classify_status(status_code: int) -> str:
    """Map an HTTP status to a stable fallback reason code."""
    if status_code in (401, 403):
        return "auth_failed"
    if status_code == 429:
        return "rate_limited"
    if status_code in (432, 433, 434):
        return "plan_limit"
    if status_code == 400:
        return "invalid_request"
    if 500 <= status_code < 600:
        return "upstream_error"
    return "http_error"


class TavilySearchProvider:
    name = _PROVIDER

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.tavily.com",
        timeout_seconds: float = 20.0,
        search_depth: str = "basic",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValueError("Tavily API key is required")
        self._api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.search_depth = search_depth
        # ``transport`` exists so tests can intercept requests without any real
        # network call. Production always leaves it as ``None``.
        self._transport = transport

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        language: str | None = None,
    ) -> list[SearchResult]:
        payload: dict[str, Any] = {
            "query": query,
            "max_results": max(1, min(max_results, 20)),
            "search_depth": self.search_depth,
            "include_answer": False,
            "include_raw_content": False,
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            with httpx.Client(
                timeout=self.timeout_seconds,
                headers=headers,
                transport=self._transport,
            ) as client:
                response = client.post(f"{self.base_url}/search", json=payload)
        except httpx.TimeoutException as exc:
            raise TavilyError(
                "Tavily search timed out",
                reason="timeout",
            ) from exc
        except httpx.HTTPError as exc:
            raise TavilyError(
                "Tavily search could not reach the service",
                reason="connection_error",
            ) from exc

        if response.status_code >= 400:
            reason = classify_status(response.status_code)
            raise TavilyError(
                f"Tavily search failed with status {response.status_code}",
                reason=reason,
                status_code=response.status_code,
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise TavilyError("Tavily returned a non-JSON response", reason="invalid_response") from exc

        raw_results = body.get("results") if isinstance(body, dict) else None
        if not isinstance(raw_results, list):
            raise TavilyError("Tavily response has no results array", reason="invalid_response")

        request_id = body.get("request_id")
        results: list[SearchResult] = []
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            title = str(item.get("title") or "").strip()
            if not url.startswith(("http://", "https://")) or not title:
                continue
            metadata: dict[str, Any] = {
                "provider": _PROVIDER,
                "search_depth": self.search_depth,
            }
            if isinstance(item.get("score"), (int, float)):
                metadata["score"] = float(item["score"])
            if request_id:
                metadata["request_id"] = str(request_id)[:64]
            results.append(
                SearchResult(
                    title=title,
                    url=url,
                    snippet=str(item.get("content") or "").strip(),
                    provider=_PROVIDER,
                    metadata=metadata,
                )
            )
        return results


def build_tavily_provider(settings: Any) -> TavilySearchProvider:
    key = settings.tavily_api_key
    raw_key = key.get_secret_value() if hasattr(key, "get_secret_value") else (key or "")
    return TavilySearchProvider(
        api_key=str(raw_key),
        base_url=settings.tavily_base_url,
        timeout_seconds=settings.tavily_timeout_seconds,
        search_depth=settings.tavily_search_depth,
    )


__all__ = ["TavilyError", "TavilySearchProvider", "build_tavily_provider", "classify_status"]
