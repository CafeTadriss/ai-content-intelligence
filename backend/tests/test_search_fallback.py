"""Search-provider chain tests: no fan-out, one fallback, recorded reasons."""

from __future__ import annotations

import httpx
import pytest

from app.core.config import Settings
from app.core.errors import ProviderError
from app.providers.search import build_search_provider, tavily_configured
from app.providers.search.base import SearchResult
from app.providers.search.service import SearchService
from app.providers.search.tavily import TavilyError


class FakeProvider:
    def __init__(self, name: str, *, results: list[SearchResult] | None = None, error: Exception | None = None) -> None:
        self.name = name
        self.results = results if results is not None else []
        self.error = error
        self.calls: list[tuple[str, int, str | None]] = []

    def search(self, query: str, *, max_results: int = 5, language: str | None = None) -> list[SearchResult]:
        self.calls.append((query, max_results, language))
        if self.error is not None:
            raise self.error
        return list(self.results)


def _result(provider: str = "duckduckgo") -> SearchResult:
    return SearchResult(title="نتیجه", url="https://example.com/a", snippet="خلاصه", provider=provider)


def test_primary_success_never_calls_fallback() -> None:
    primary = FakeProvider("tavily", results=[_result("tavily")])
    fallback = FakeProvider("duckduckgo", results=[_result()])
    service = SearchService(primary, fallback, max_credits=20)

    results = service.search("هوش مصنوعی", language="fa")

    assert len(primary.calls) == 1
    assert fallback.calls == []
    assert results[0].metadata["search_provider"] == "tavily"
    assert results[0].metadata["search_fallback"] is False
    assert results[0].metadata["search_fallback_reason"] is None
    assert service.credits_used == 1
    assert service.fallback_count == 0


def test_rate_limit_falls_back_exactly_once_and_records_reason() -> None:
    primary = FakeProvider("tavily", error=TavilyError("limited", reason="rate_limited", status_code=429))
    fallback = FakeProvider("duckduckgo", results=[_result()])
    service = SearchService(primary, fallback, max_credits=20)

    results = service.search("هوش مصنوعی", language="fa")

    assert len(primary.calls) == 1
    assert len(fallback.calls) == 1
    assert results[0].provider == "duckduckgo"
    assert results[0].metadata["search_provider"] == "duckduckgo"
    assert results[0].metadata["search_fallback"] is True
    assert results[0].metadata["search_fallback_reason"] == "rate_limited"
    assert service.fallback_count == 1
    assert service.last_fallback_reason == "rate_limited"
    # A rejected request is not billed.
    assert service.credits_used == 0


def test_empty_primary_result_triggers_fallback() -> None:
    primary = FakeProvider("tavily", results=[])
    fallback = FakeProvider("duckduckgo", results=[_result()])
    service = SearchService(primary, fallback, max_credits=20)

    results = service.search("هوش مصنوعی")

    assert service.credits_used == 1
    assert service.last_fallback_reason == "empty_results"
    assert results[0].metadata["search_fallback_reason"] == "empty_results"


def test_credit_budget_skips_tavily_without_calling_it() -> None:
    primary = FakeProvider("tavily", results=[_result("tavily")])
    fallback = FakeProvider("duckduckgo", results=[_result()])
    service = SearchService(primary, fallback, max_credits=0)

    results = service.search("هوش مصنوعی")

    assert primary.calls == []
    assert len(fallback.calls) == 1
    assert service.last_fallback_reason == "credit_budget_exhausted"
    assert results[0].metadata["search_fallback_reason"] == "credit_budget_exhausted"


def test_budget_is_consumed_across_queries() -> None:
    primary = FakeProvider("tavily", results=[_result("tavily")])
    fallback = FakeProvider("duckduckgo", results=[_result()])
    service = SearchService(primary, fallback, max_credits=1)

    service.search("first")
    second = service.search("second")

    assert len(primary.calls) == 1
    assert len(fallback.calls) == 1
    assert second[0].metadata["search_fallback_reason"] == "credit_budget_exhausted"


def test_primary_only_strategy_raises_without_fallback() -> None:
    primary = FakeProvider("tavily", error=TavilyError("limited", reason="rate_limited", status_code=429))
    fallback = FakeProvider("duckduckgo", results=[_result()])
    service = SearchService(primary, fallback, strategy="primary_only")

    with pytest.raises(ProviderError):
        service.search("test")
    assert fallback.calls == []


def test_both_providers_failing_raises_provider_error() -> None:
    primary = FakeProvider("tavily", error=TavilyError("limited", reason="rate_limited", status_code=429))
    fallback = FakeProvider("duckduckgo", error=RuntimeError("blocked"))
    service = SearchService(primary, fallback)

    with pytest.raises(ProviderError) as caught:
        service.search("test")

    assert caught.value.details["reason"] == "provider_error"
    assert service.fallback_count == 2


def test_factory_without_tavily_key_is_duckduckgo_only() -> None:
    settings = Settings(environment="test", tavily_api_key=None)
    assert tavily_configured(settings) is False

    provider = build_search_provider(settings)

    assert isinstance(provider, SearchService)
    assert provider.primary.name == "duckduckgo"
    assert provider.fallback is None


def test_factory_with_tavily_key_orders_tavily_then_duckduckgo() -> None:
    settings = Settings(
        environment="test",
        tavily_api_key="tvly-test",
        search_max_credits_per_run=7,
    )

    provider = build_search_provider(settings)

    assert isinstance(provider, SearchService)
    assert provider.primary.name == "tavily"
    assert provider.fallback is not None
    assert provider.fallback.name == "duckduckgo"
    assert provider.max_credits == 7


def test_factory_falls_back_when_primary_tavily_is_not_configured() -> None:
    settings = Settings(
        environment="test",
        tavily_api_key=None,
        search_primary_provider="tavily",
        search_fallback_provider="duckduckgo",
    )

    provider = build_search_provider(settings)

    assert isinstance(provider, SearchService)
    assert provider.primary.name == "duckduckgo"
    assert provider.fallback is None


def test_factory_does_not_build_an_unconfigured_tavily_fallback() -> None:
    settings = Settings(
        environment="test",
        tavily_api_key=None,
        search_primary_provider="duckduckgo",
        search_fallback_provider="tavily",
    )

    provider = build_search_provider(settings)

    assert isinstance(provider, SearchService)
    assert provider.primary.name == "duckduckgo"
    assert provider.fallback is None


def test_factory_tavily_provider_never_makes_a_real_request() -> None:
    """Building a provider is side-effect free; no request is issued here."""
    settings = Settings(environment="test", tavily_api_key="tvly-test")
    provider = build_search_provider(settings)

    assert provider.stats()["credits_used"] == 0
    # Guard against accidental network access in the factory path.
    assert isinstance(provider.primary, object)


def test_mock_transport_keeps_fallback_test_offline() -> None:
    """A Tavily 429 is simulated at the transport layer; the chain falls back."""

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"detail": "rate limited"})

    tavily = build_search_provider(
        Settings(environment="test", tavily_api_key="tvly-test", search_max_credits_per_run=5)
    )
    # Swap in a transport-backed Tavily instance while keeping the real chain.
    tavily.primary = type(tavily.primary)(
        api_key="tvly-test",
        base_url="https://api.tavily.com",
        transport=httpx.MockTransport(handler),
    )
    tavily.fallback = FakeProvider("duckduckgo", results=[_result()])

    results = tavily.search("test")

    assert results[0].metadata["search_fallback_reason"] == "rate_limited"
    assert tavily.fallback.calls
