"""Search provider contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class SearchResult:
    """Normalized search result independent of the provider implementation."""

    title: str
    url: str
    snippet: str = ""
    provider: str = "duckduckgo"
    metadata: dict[str, Any] = field(default_factory=dict)


class SearchProvider(Protocol):
    name: str

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        language: str | None = None,
    ) -> list[SearchResult]:
        """Return search results for a query.

        Implementations may raise ``ProviderError`` when the upstream service is
        unavailable. Callers decide whether to continue with partial results.
        """
        ...
