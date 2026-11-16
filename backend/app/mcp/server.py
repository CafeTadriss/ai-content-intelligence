"""FastMCP server exposing the content-cycle input tools.

Mounted by the FastAPI app at ``/mcp`` (Streamable HTTP). External agents and
the in-app UI call the same tool implementations as the cycle service, so there
is one behavior to test and maintain.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastmcp import FastMCP

from app.db.session import SessionLocal
from app.mcp.tools.inputs import (
    resolve_category,
    rss_fetch,
    web_search,
    youtube_lookup,
    youtube_search,
)
from app.schemas.sources import ManualWebInput
from app.services.cycle_sources import CycleSourceService
from app.services.manual_input import ManualInputService

logger = logging.getLogger(__name__)

mcp = FastMCP(
    "cafetadris-inputs",
    instructions=(
        "Input tools for the CafeTadris content cycle. Search YouTube, DuckDuckGo "
        "or RSS feeds, and add manual sources. Manual sources always have priority 1."
    ),
)


@mcp.tool
def search_web(query: str, max_results: int = 5, language: str | None = None) -> dict[str, Any]:
    """Search the web with DuckDuckGo."""
    try:
        results = web_search(query, max_results=max_results, language=language)
        return {"tool": "duckduckgo", "query": query, "results": results}
    except Exception as exc:
        logger.warning("mcp_web_search_failed", extra={"extra_fields": {"error": type(exc).__name__}})
        return {"tool": "duckduckgo", "query": query, "results": [], "error": str(exc)[:500]}


@mcp.tool
def search_youtube(query: str, max_results: int = 5, language: str | None = None) -> dict[str, Any]:
    """Search YouTube videos."""
    try:
        results = youtube_search(query, max_results=max_results, language=language)
        return {"tool": "youtube", "query": query, "results": results}
    except Exception as exc:
        logger.warning("mcp_youtube_search_failed", extra={"extra_fields": {"error": type(exc).__name__}})
        return {"tool": "youtube", "query": query, "results": [], "error": str(exc)[:500]}


@mcp.tool
def lookup_youtube(url: str) -> dict[str, Any]:
    """Look up metadata for a YouTube video URL."""
    try:
        return youtube_lookup(url)
    except Exception as exc:
        return {"url": url, "provider": "unavailable", "error": str(exc)[:500]}


@mcp.tool
def fetch_rss(feed_url: str, max_items: int = 10) -> dict[str, Any]:
    """Fetch an RSS/Atom feed."""
    try:
        return rss_fetch(feed_url, max_items=max_items)
    except Exception as exc:
        return {"url": feed_url, "items": [], "error": str(exc)[:500]}


@mcp.tool
def add_input_source(
    url: str,
    category: str,
    cycle_id: str | None = None,
    title: str | None = None,
    note: str | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Add a manual source (priority 1) for later use in a content cycle."""
    with SessionLocal() as db:
        category_model = resolve_category(db, category)
        if cycle_id:
            outcome = CycleSourceService(db).add_manual(
                cycle_id=uuid.UUID(cycle_id),
                category_id=category_model.id,
                url=url,
                title=title,
                note=note,
                tags=tags,
            )
            source = outcome.source
        else:
            outcome = ManualInputService(db).ingest_web(
                ManualWebInput(category_id=category_model.id, url=url, title=title, note=note, tags=tags or []),
                category_model,
            )
            source = outcome.source
        return {
            "source_id": str(source.id),
            "category": category_model.slug,
            "priority": source.priority,
            "input_method": source.input_method,
            "deduplicated": outcome.deduplicated,
            "upgraded": outcome.upgraded,
            "processing_status": source.processing_status,
        }


__all__ = ["mcp"]
