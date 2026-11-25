"""Tavily provider tests.

Every request is intercepted by ``httpx.MockTransport``: no socket is opened,
no paid credit is spent and the API key never leaves the process. The real
provider always talks to ``https://api.tavily.com``.
"""

from __future__ import annotations

import httpx
import pytest

from app.providers.search.tavily import (
    TavilyError,
    TavilySearchProvider,
    classify_status,
)

API_KEY = "tvly-test-key-should-never-leak"


def _provider(transport: httpx.BaseTransport) -> TavilySearchProvider:
    return TavilySearchProvider(
        api_key=API_KEY,
        base_url="https://api.tavily.com",
        timeout_seconds=5,
        transport=transport,
    )


def test_tavily_normalizes_results_and_uses_https_bearer_auth() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "request_id": "req-123",
                "results": [
                    {
                        "title": "مقاله‌ی هوش مصنوعی",
                        "url": "https://example.com/ai",
                        "content": "خلاصه‌ی مقاله",
                        "score": 0.91,
                    },
                    {"title": "بدون نشانی معتبر", "url": "ftp://example.com/file", "content": "x"},
                ],
            },
        )

    results = _provider(httpx.MockTransport(handler)).search("هوش مصنوعی", max_results=5, language="fa")

    assert len(captured) == 1
    request = captured[0]
    assert request.url.scheme == "https"
    assert str(request.url) == "https://api.tavily.com/search"
    assert request.headers["authorization"] == f"Bearer {API_KEY}"

    assert len(results) == 1
    result = results[0]
    assert result.provider == "tavily"
    assert result.title == "مقاله‌ی هوش مصنوعی"
    assert result.url == "https://example.com/ai"
    assert result.snippet == "خلاصه‌ی مقاله"
    assert result.metadata["score"] == 0.91
    assert result.metadata["request_id"] == "req-123"
    # The secret is never copied into a result.
    assert API_KEY not in str(result)


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [
        (401, "auth_failed"),
        (403, "auth_failed"),
        (429, "rate_limited"),
        (432, "plan_limit"),
        (433, "plan_limit"),
        (434, "plan_limit"),
        (500, "upstream_error"),
        (418, "http_error"),
    ],
)
def test_tavily_classifies_http_errors(status_code: int, expected: str) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"detail": "nope"})

    with pytest.raises(TavilyError) as caught:
        _provider(httpx.MockTransport(handler)).search("test")

    assert caught.value.reason == expected
    assert caught.value.status_code == status_code
    assert API_KEY not in str(caught.value)


def test_tavily_timeout_is_classified() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    with pytest.raises(TavilyError) as caught:
        _provider(httpx.MockTransport(handler)).search("test")

    assert caught.value.reason == "timeout"


def test_tavily_invalid_payload_is_classified() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    with pytest.raises(TavilyError) as caught:
        _provider(httpx.MockTransport(handler)).search("test")

    assert caught.value.reason == "invalid_response"


def test_tavily_requires_a_key() -> None:
    with pytest.raises(ValueError):
        TavilySearchProvider(api_key="  ")


def test_classify_status_keeps_unknown_codes_generic() -> None:
    assert classify_status(200) == "http_error"
    assert classify_status(400) == "invalid_request"
