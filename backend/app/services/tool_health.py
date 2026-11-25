"""Non-fatal health checks for every external tool used by the cycle.

The default check is configuration-only: it is fast, safe to call from the
monitoring page and never depends on a network. Setting ``live=true`` on the
endpoint additionally performs one tiny request per tool that supports it.
Every failure is captured as a status instead of raising, so one broken tool
never hides the health of the others.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.embeddings import PublishedContent
from app.services.embeddings import build_embedding_provider

HealthStatus = Literal["ok", "degraded", "unavailable", "not_configured"]

TOOL_NAMES = {
    "youtube": "یوتیوب",
    "tavily": "جست‌وجوی وب (Tavily)",
    "duckduckgo": "جست‌وجوی وب (DuckDuckGo)",
    "rss": "فید RSS",
    "mcp": "سرور MCP",
    "embeddings": "تعبیه‌سازی برداری",
    "database": "پایگاه داده",
    "vector_store": "انبار برداری (pgvector)",
}


@dataclass
class ToolHealth:
    key: str
    status: HealthStatus
    detail: str
    latency_ms: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": TOOL_NAMES.get(self.key, self.key),
            "status": self.status,
            "detail": self.detail,
            "latency_ms": self.latency_ms,
            "metadata": self.metadata,
        }


class ToolHealthService:
    def __init__(self, db: Session, *, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()

    def build(self, *, live: bool = False) -> dict[str, Any]:
        checks = [
            self._youtube(live),
            self._tavily(live),
            self._duckduckgo(live),
            self._rss(live),
            self._mcp(),
            self._embeddings(live),
            self._database(),
            self._vector_store(),
        ]
        summary = {"ok": 0, "degraded": 0, "unavailable": 0, "not_configured": 0, "total": len(checks)}
        for check in checks:
            summary[check.status] += 1
        return {
            "live": live,
            "generated_at": datetime.now(UTC),
            "tools": [check.as_dict() for check in checks],
            "summary": summary,
        }

    # ---------------------------------------------------------------- checks

    def _youtube(self, live: bool) -> ToolHealth:
        key = self.settings.youtube_api_key
        if not key or not key.get_secret_value().strip():
            return ToolHealth(
                key="youtube",
                status="not_configured",
                detail="کلید API یوتیوب تنظیم نشده است؛ جست‌وجوی یوتیوب و منابع آن غیرفعال است.",
                metadata={"configured": False},
            )
        if not live:
            return ToolHealth(
                key="youtube",
                status="ok",
                detail="کلید API تنظیم است.",
                metadata={"configured": True, "base_url": self.settings.youtube_api_base_url},
            )

        started = time.perf_counter()
        try:
            from app.providers.youtube.data_api import YouTubeDataApiProvider

            provider = YouTubeDataApiProvider(
                api_key=key,
                base_url=self.settings.youtube_api_base_url,
                timeout_seconds=self.settings.youtube_timeout_seconds,
                proxy_url=self.settings.youtube_proxy_url or None,
            )
            ids = provider.search_video_ids(
                "هوش مصنوعی",
                order="relevance",
                max_results=1,
                relevance_language="fa",
            )
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="youtube",
                status="ok",
                detail="جست‌وجوی آزمایشی یوتیوب پاسخ داد.",
                latency_ms=elapsed,
                metadata={"configured": True, "results": len(ids)},
            )
        except Exception as exc:  # pragma: no cover - depends on the network
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="youtube",
                status="unavailable",
                detail=f"جست‌وجوی آزمایشی یوتیوب ناموفق بود: {str(exc)[:180]}",
                latency_ms=elapsed,
                metadata={"configured": True},
            )

    def _tavily(self, live: bool) -> ToolHealth:
        from app.providers.search import tavily_configured
        from app.providers.search.tavily import TavilySearchProvider

        configured = tavily_configured(self.settings)
        primary = self.settings.search_primary_provider
        if not configured:
            return ToolHealth(
                key="tavily",
                status="not_configured",
                detail="کلید API Tavily تنظیم نشده است؛ جست‌وجو روی DuckDuckGo انجام می‌شود.",
                metadata={"configured": False, "primary_provider": primary},
            )
        if not live:
            return ToolHealth(
                key="tavily",
                status="ok",
                detail="کلید API Tavily تنظیم است.",
                metadata={
                    "configured": True,
                    "primary_provider": primary,
                    "base_url": self.settings.tavily_base_url,
                    "search_depth": self.settings.tavily_search_depth,
                },
            )

        started = time.perf_counter()
        try:
            key = self.settings.tavily_api_key
            provider = TavilySearchProvider(
                api_key=key.get_secret_value() if key is not None else "",
                base_url=self.settings.tavily_base_url,
                timeout_seconds=self.settings.tavily_timeout_seconds,
                search_depth=self.settings.tavily_search_depth,
            )
            results = provider.search("هوش مصنوعی", max_results=1, language="fa")
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="tavily",
                status="ok" if results else "degraded",
                detail="جست‌وجوی آزمایشی پاسخ داد." if results else "پاسخ خالی برگشت.",
                latency_ms=elapsed,
                metadata={"configured": True, "results": len(results)},
            )
        except Exception as exc:  # pragma: no cover - depends on the network
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="tavily",
                status="unavailable",
                detail=f"جست‌وجوی آزمایشی Tavily ناموفق بود: {str(exc)[:180]}",
                latency_ms=elapsed,
                metadata={"configured": True, "reason": getattr(exc, "reason", None)},
            )

    def _duckduckgo(self, live: bool) -> ToolHealth:
        from app.providers.search.duckduckgo import DuckDuckGoSearchProvider

        proxy = bool(self.settings.search_proxy_url.strip())
        if not live:
            return ToolHealth(
                key="duckduckgo",
                status="ok",
                detail="ارائه‌دهنده DuckDuckGo فعال است.",
                metadata={
                    "provider": "duckduckgo",
                    "fallback_provider": self.settings.search_fallback_provider,
                    "region": self.settings.search_region,
                    "proxy": proxy,
                },
            )

        started = time.perf_counter()
        try:
            provider = DuckDuckGoSearchProvider(
                timeout_seconds=self.settings.search_timeout_seconds,
                region=self.settings.search_region,
                safesearch=self.settings.search_safesearch,
                user_agent=self.settings.fetch_user_agent,
                proxy_url=self.settings.search_proxy_url,
            )
            results = provider.search("هوش مصنوعی", max_results=1, language="fa")
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="duckduckgo",
                status="ok" if results else "degraded",
                detail="جست‌وجوی آزمایشی پاسخ داد." if results else "پاسخ خالی برگشت.",
                latency_ms=elapsed,
                metadata={"provider": provider.name, "results": len(results), "proxy": proxy},
            )
        except Exception as exc:  # pragma: no cover - depends on the network
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="duckduckgo",
                status="unavailable",
                detail=f"جست‌وجوی آزمایشی ناموفق بود: {str(exc)[:180]}",
                latency_ms=elapsed,
                metadata={"proxy": proxy},
            )

    def _rss(self, live: bool) -> ToolHealth:
        if not live:
            return ToolHealth(
                key="rss",
                status="ok",
                detail="خواننده فید RSS آماده است.",
                metadata={"user_agent": self.settings.rss_user_agent},
            )

        started = time.perf_counter()
        try:
            from app.providers.rss.reader import HttpFeedReader

            reader = HttpFeedReader(settings=self.settings)
            feed = reader.fetch("https://feeds.bbci.co.uk/persian/rss.xml")
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            if feed.error:
                return ToolHealth(
                    key="rss",
                    status="unavailable",
                    detail=f"خواندن فید آزمایشی ناموفق بود: {feed.error[:180]}",
                    latency_ms=elapsed,
                )
            return ToolHealth(
                key="rss",
                status="ok" if feed.items else "degraded",
                detail="فید آزمایشی خوانده شد." if feed.items else "فید آزمایشی خالی بود.",
                latency_ms=elapsed,
                metadata={"items": len(feed.items)},
            )
        except Exception as exc:  # pragma: no cover - depends on the network
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="rss",
                status="unavailable",
                detail=f"خواندن فید آزمایشی ناموفق بود: {str(exc)[:180]}",
                latency_ms=elapsed,
            )

    def _mcp(self) -> ToolHealth:
        try:
            from app.mcp.tools.inputs import (
                resolve_category,
                rss_fetch,
                web_search,
                youtube_lookup,
                youtube_search,
            )

            tools = [
                resolve_category.__name__,
                rss_fetch.__name__,
                web_search.__name__,
                youtube_lookup.__name__,
                youtube_search.__name__,
            ]
            return ToolHealth(
                key="mcp",
                status="ok",
                detail=f"سرور MCP در دسترس است ({len(tools)} ابزار).",
                metadata={"endpoint": "/mcp", "tools": tools},
            )
        except Exception as exc:  # pragma: no cover - import failure only
            return ToolHealth(
                key="mcp",
                status="unavailable",
                detail=f"بارگذاری ابزارهای MCP ناموفق بود: {str(exc)[:180]}",
            )

    def _embeddings(self, live: bool) -> ToolHealth:
        try:
            provider = build_embedding_provider(self.settings)
        except Exception as exc:  # pragma: no cover - defensive
            return ToolHealth(
                key="embeddings",
                status="unavailable",
                detail=f"ساخت ارائه‌دهنده تعبیه‌سازی ناموفق بود: {str(exc)[:180]}",
            )

        requested = self.settings.embedding_provider
        provider_name = getattr(provider, "name", "unknown")
        metadata = {
            "provider": provider_name,
            "requested": requested,
            "dimensions": getattr(provider, "dimensions", self.settings.embedding_dimensions),
        }
        if requested == "openai" and provider_name != "openai":
            return ToolHealth(
                key="embeddings",
                status="degraded",
                detail="تعبیه‌سازی OpenAI درخواست شده اما کلید آن تنظیم نیست؛ حالت محلی استفاده می‌شود.",
                metadata=metadata,
            )
        if not live:
            return ToolHealth(
                key="embeddings",
                status="ok",
                detail=f"ارائه‌دهنده {provider_name} آماده است.",
                metadata=metadata,
            )

        started = time.perf_counter()
        try:
            vector = provider.embed("سلام، این یک آزمون سلامت است.")
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="embeddings",
                status="ok" if vector else "degraded",
                detail="تعبیه‌سازی آزمایشی ساخته شد.",
                latency_ms=elapsed,
                metadata={**metadata, "vector_size": len(vector)},
            )
        except Exception as exc:  # pragma: no cover - depends on the provider
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="embeddings",
                status="unavailable",
                detail=f"تعبیه‌سازی آزمایشی ناموفق بود: {str(exc)[:180]}",
                latency_ms=elapsed,
                metadata=metadata,
            )

    def _database(self) -> ToolHealth:
        started = time.perf_counter()
        try:
            value = self.db.execute(text("SELECT 1")).scalar()
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="database",
                status="ok" if value == 1 else "degraded",
                detail="اتصال پایگاه داده برقرار است.",
                latency_ms=elapsed,
            )
        except Exception as exc:  # pragma: no cover - database down
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            return ToolHealth(
                key="database",
                status="unavailable",
                detail=f"اتصال پایگاه داده ناموفق بود: {str(exc)[:180]}",
                latency_ms=elapsed,
            )

    def _vector_store(self) -> ToolHealth:
        try:
            version = self.db.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            ).scalar()
            rows = int(self.db.scalar(select(func.count(PublishedContent.id))) or 0)
        except Exception as exc:  # pragma: no cover - database down
            return ToolHealth(
                key="vector_store",
                status="unavailable",
                detail=f"بررسی pgvector ناموفق بود: {str(exc)[:180]}",
            )

        metadata = {"extension_version": version, "vectors": rows}
        if version is None:
            return ToolHealth(
                key="vector_store",
                status="degraded",
                detail="افزونه pgvector نصب نیست؛ کنترل تکراری برداری غیرفعال است.",
                metadata=metadata,
            )
        return ToolHealth(
            key="vector_store",
            status="ok",
            detail=f"pgvector نسخه {version} با {rows} بردار فعال است.",
            metadata=metadata,
        )


__all__ = ["TOOL_NAMES", "ToolHealth", "ToolHealthService"]
