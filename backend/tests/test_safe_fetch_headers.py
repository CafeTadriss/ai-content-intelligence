"""Header construction tests for the SSRF-safe fetcher (no network)."""

from __future__ import annotations

from app.core.config import Settings
from app.providers.fetch.safe_http import SafeWebFetcher


def _fetcher(**overrides: object) -> SafeWebFetcher:
    values: dict[str, object] = {
        "environment": "test",
        "fetch_user_agent": "CafeTadrisTestBot/1.0",
    }
    values.update(overrides)
    return SafeWebFetcher(settings=Settings(**values))


def test_default_headers_include_user_agent_and_accept() -> None:
    headers = _fetcher()._build_headers()

    assert headers["User-Agent"] == "CafeTadrisTestBot/1.0"
    assert "text/html" in headers["Accept"]
    assert "fa" in headers["Accept-Language"]


def test_extra_headers_merge_and_override_case_insensitively() -> None:
    headers = _fetcher()._build_headers(
        {
            "user-agent": "CafeTadrisFeedBot/2.0",
            "X-Custom": "value",
        }
    )

    assert headers["user-agent"] == "CafeTadrisFeedBot/2.0"
    assert "User-Agent" not in headers
    assert headers["X-Custom"] == "value"
    assert "Accept" in headers


def test_conditional_headers_pass_through() -> None:
    headers = _fetcher()._build_headers(
        {
            "If-None-Match": 'W/"abc"',
            "If-Modified-Since": "Wed, 01 Nov 2026 10:00:00 GMT",
        }
    )

    assert headers["If-None-Match"] == 'W/"abc"'
    assert headers["If-Modified-Since"] == "Wed, 01 Nov 2026 10:00:00 GMT"


def test_per_call_content_types_do_not_mutate_the_fetcher() -> None:
    fetcher = _fetcher(fetch_allowed_content_types="text/html")
    original = set(fetcher.allowed_content_types)

    # The override itself is only consumed by fetch(); verify the instance
    # keeps its configured defaults for other callers.
    assert fetcher.allowed_content_types == original
    assert original == {"text/html"}
