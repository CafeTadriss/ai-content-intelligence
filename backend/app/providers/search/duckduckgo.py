"""DuckDuckGo search provider.

Primary implementation uses the ``ddgs`` package. A small HTML endpoint
fallback is kept so a missing/blocked library does not silently disable
discovery. Business services only see ``SearchResult`` objects.
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup

from app.core.errors import ProviderError
from app.providers.search.base import SearchResult

logger = logging.getLogger(__name__)

_HTML_ENDPOINT = "https://html.duckduckgo.com/html/"

# DuckDuckGo uses ``ir-fa`` for Persian results in Iran. Persian queries must
# also advertise a Persian ``Accept-Language`` header, otherwise the HTML
# fallback tends to return English pages for the same query.
_PERSIAN_REGION = "ir-fa"
_PERSIAN_ACCEPT_LANGUAGE = "fa-IR,fa;q=0.9,en;q=0.6"
_DEFAULT_ACCEPT_LANGUAGE = "en-US,en;q=0.8"

# Sponsored entries (Bing ads surface through DuckDuckGo as ``/aclick``
# redirects) are not organic results: fetching them yields ad/tracking pages
# that poison research evidence, so they are dropped before callers see them.
_AD_HOST_SUFFIXES = (
    "bing.com/aclick",
    "googleadservices.com",
    "doubleclick.net",
    "googlesyndication.com",
)


def _is_ad_result(url: str) -> bool:
    lowered = url.lower()
    if "/aclick?" in lowered or "msclkid=" in lowered:
        return True
    return any(suffix in lowered for suffix in _AD_HOST_SUFFIXES)


class DuckDuckGoSearchProvider:
    name = "duckduckgo"

    def __init__(
        self,
        *,
        timeout_seconds: float = 15.0,
        region: str = "wt-wt",
        safesearch: str = "moderate",
        user_agent: str = "Mozilla/5.0 (compatible; CafeTadrisBot/1.0)",
        proxy_url: str = "",
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.region = region
        self.safesearch = safesearch
        self.user_agent = user_agent
        self.proxy_url = proxy_url.strip()

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        language: str | None = None,
    ) -> list[SearchResult]:
        region, accept_language = self._language_options(language)
        try:
            return self._search_with_ddgs(
                query,
                max_results=max_results,
                region=region,
            )
        except Exception as exc:
            logger.warning(
                "duckduckgo_library_failed",
                extra={"extra_fields": {"query": query, "error": str(exc)}},
            )

        try:
            return self._search_html(
                query,
                max_results=max_results,
                region=region,
                accept_language=accept_language,
            )
        except Exception as exc:
            raise ProviderError(
                "DuckDuckGo search failed",
                details={"query": query, "reason": str(exc)},
            ) from exc

    def _language_options(self, language: str | None) -> tuple[str, str]:
        if language == "fa":
            return _PERSIAN_REGION, _PERSIAN_ACCEPT_LANGUAGE
        return self.region, _DEFAULT_ACCEPT_LANGUAGE

    def _search_with_ddgs(
        self, query: str, *, max_results: int, region: str
    ) -> list[SearchResult]:
        from ddgs import DDGS

        kwargs: dict[str, Any] = {"timeout": int(self.timeout_seconds)}
        if self.proxy_url:
            kwargs["proxy"] = self.proxy_url
        with DDGS(**kwargs) as ddgs:
            raw_results: list[dict[str, Any]] = list(
                ddgs.text(
                    query,
                    region=region,
                    safesearch=self.safesearch,
                    max_results=max_results,
                )
                or []
            )

        results: list[SearchResult] = []
        for item in raw_results:
            url = str(item.get("href") or item.get("url") or "").strip()
            title = str(item.get("title") or "").strip()
            if not url or not title:
                continue
            if _is_ad_result(url):
                continue
            metadata = {key: value for key, value in item.items() if key not in {"href", "url", "title", "body"}}
            results.append(
                SearchResult(
                    title=title,
                    url=url,
                    snippet=str(item.get("body") or "").strip(),
                    provider=self.name,
                    metadata=metadata,
                )
            )
        return results

    def _search_html(
        self,
        query: str,
        *,
        max_results: int,
        region: str,
        accept_language: str,
    ) -> list[SearchResult]:
        headers = {"User-Agent": self.user_agent, "Accept-Language": accept_language}
        client_kwargs: dict[str, Any] = {"timeout": self.timeout_seconds, "headers": headers}
        if self.proxy_url:
            # A local MITM proxy typically uses a self-signed certificate.
            client_kwargs.update({"proxy": self.proxy_url, "verify": False})
        with httpx.Client(**client_kwargs) as client:
            response = client.get(_HTML_ENDPOINT, params={"q": query, "kl": region})
            response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        results: list[SearchResult] = []
        for node in soup.select(".result"):
            title_node = node.select_one(".result__a")
            if title_node is None:
                continue
            title = title_node.get_text(" ", strip=True)
            href = self._decode_redirect(title_node.get("href", ""))
            snippet_node = node.select_one(".result__snippet")
            snippet = snippet_node.get_text(" ", strip=True) if snippet_node else ""
            if not title or not href.startswith(("http://", "https://")):
                continue
            if _is_ad_result(href):
                continue
            results.append(
                SearchResult(
                    title=title,
                    url=href,
                    snippet=snippet,
                    provider=self.name,
                )
            )
            if len(results) >= max_results:
                break
        return results

    @staticmethod
    def _decode_redirect(href: str) -> str:
        """Decode DuckDuckGo's ``/l/?uddg=`` redirect wrapper."""

        if not href:
            return ""
        parsed = urlparse(href)
        if parsed.path.startswith("/l/"):
            query = parse_qs(parsed.query)
            target = query.get("uddg", [""])[0]
            return unquote(target)
        return href


def build_search_provider(settings) -> DuckDuckGoSearchProvider:  # type: ignore[no-untyped-def]
    return DuckDuckGoSearchProvider(
        timeout_seconds=settings.search_timeout_seconds,
        region=settings.search_region,
        safesearch=settings.search_safesearch,
        proxy_url=getattr(settings, "search_proxy_url", "") or "",
    )
