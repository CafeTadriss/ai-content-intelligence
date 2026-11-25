"""Unified tool registry.

Every external tool the content cycle uses is declared here once, with a
stable key, a Persian display title, the pipeline area it belongs to and —
when relevant — the configuration it needs. The MCP server, the cycle
services and the UI all read from this registry, so there is exactly one
place that answers "what tools exist and what do they require".

Keys are stable API surface: renaming a key would break historical
``tool_executions`` rows and MCP clients, so keys are treated as immutable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolSpec:
    """One declared tool.

    ``requires_config`` names the environment variable that must be set for
    the tool to work; ``None`` means the tool works out of the box.
    """

    key: str
    title: str
    description: str
    area: str  # discovery | research | content | publishing | images | infra
    provider: str | None = None
    requires_config: str | None = None
    capabilities: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "title": self.title,
            "description": self.description,
            "area": self.area,
            "provider": self.provider,
            "requires_config": self.requires_config,
            "capabilities": list(self.capabilities),
        }


REGISTRY: dict[str, ToolSpec] = {}


def register(spec: ToolSpec) -> None:
    REGISTRY[spec.key] = spec


def get_tool(key: str) -> ToolSpec | None:
    return REGISTRY.get(key)


def list_tools() -> list[ToolSpec]:
    return list(REGISTRY.values())


register(
    ToolSpec(
        key="web_search",
        title="جست‌وجوی وب",
        description="Search the web through the configured provider chain (Tavily primary, DuckDuckGo fallback).",
        area="discovery",
        provider="tavily",
        capabilities=("search",),
    )
)
register(
    ToolSpec(
        key="youtube_search",
        title="جست‌وجوی یوتیوب",
        description="Search YouTube videos through the Data API.",
        area="research",
        provider="youtube_data_api",
        requires_config="YOUTUBE_API_KEY",
        capabilities=("search", "videos"),
    )
)
register(
    ToolSpec(
        key="youtube_lookup",
        title="اطلاعات ویدئوی یوتیوب",
        description="Look up metadata for one YouTube video, with or without an API key.",
        area="research",
        provider="youtube_oembed",
        capabilities=("metadata",),
    )
)
register(
    ToolSpec(
        key="rss_fetch",
        title="خواندن فید RSS",
        description="Fetch and parse an RSS/Atom feed.",
        area="discovery",
        provider="rss",
        capabilities=("fetch",),
    )
)
register(
    ToolSpec(
        key="web_fetch",
        title="دریافت صفحه وب",
        description="SSRF-safe fetch of one web page.",
        area="research",
        provider="safe_http",
        capabilities=("fetch",),
    )
)
register(
    ToolSpec(
        key="content_extract",
        title="استخراج متن",
        description="Extract readable text from fetched HTML (Trafilatura primary, BeautifulSoup fallback).",
        area="research",
        provider="trafilatura",
        capabilities=("extract",),
    )
)
register(
    ToolSpec(
        key="llm_generate",
        title="تولید محتوای مدل زبانی",
        description="Structured generation through the configured LLM provider.",
        area="content",
        capabilities=("generate",),
    )
)
register(
    ToolSpec(
        key="image_generate",
        title="تولید تصویر",
        description="Generate images through the configured image provider.",
        area="images",
        capabilities=("generate",),
    )
)
register(
    ToolSpec(
        key="telegram_publish",
        title="انتشار تلگرام",
        description="Publish approved content to Telegram through the durable publishing queue.",
        area="publishing",
        capabilities=("publish",),
    )
)


__all__ = ["REGISTRY", "ToolSpec", "get_tool", "list_tools", "register"]
