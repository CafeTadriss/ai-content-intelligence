# Input Modules Integration Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development (recommended) or executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrate manual/auto input tools (YouTube, DuckDuckGo, RSS, manual URL) into the content cycle discovery flow with priority system (manual=1, auto=2), vector duplicate detection, pgvector storage, monitoring, configurable discovery counts, and proxy support.

**Architecture:**
- FastMCP server (`backend/app/mcp/`) exposes YouTube, DuckDuckGo, RSS and manual-input tools via HTTP/SSE
- Content cycle discovery page (`/cycles/[cycleId]/discovery`) embeds manual-input form and calls MCP tools via backend proxy
- Manual inputs land in `input_sources` with `priority=1`; auto discovery via MCP tools uses `priority=2`
- pgvector `embeddings` table stores vectorized content; duplicate check runs on every source ingestion
- Monitoring middleware + `CycleMonitoringService` track progress and errors per stage
- `WriterConfigService` exposes adjustable discovery/selection counts via API

**Tech Stack:** FastMCP, httpx with proxy, pgvector, Python 3.11+, Next.js 16, Alembic

---

## File Structure

```
backend/app/
  core/config.py                  ← Add llm_proxy_url, youtube_proxy_url
  providers/
    llm/openai_compatible.py      ← Use LLM_PROXY_URL
    youtube/data_api.py           ← Use YOUTUBE_PROXY_URL
    youtube/oembed.py             ← Use YOUTUBE_PROXY_URL
    search/duckduckgo.py          ← Use proxy when YOUTUBE_PROXY_URL is set
  mcp/
    __init__.py
    server.py                     ← FastMCP server with HTTP/SSE transport
    tools/
      __init__.py
      youtube.py                  ← MCP tool: youtube_search, youtube_lookup
      duckduckgo.py               ← MCP tool: web_search
      rss.py                      ← MCP tool: rss_fetch
      manual_input.py             ← MCP tool: add_manual_source (priority=1)
  models/
    embeddings.py                 ← Embedding model for pgvector
  services/
    duplicate_checker.py          ← Vector similarity duplicate detection
    monitoring.py                  ← Cycle monitoring: logs/errors/progress
    discovery.py                   ← Integrate MCP tools, deprioritize auto
    writer_config.py               ← Add adjustable discovery/selection counts
  api/v1/
    cycles.py                      ← Add manual source endpoint, monitoring
    writer_config.py              ← Expose limits endpoint

frontend/src/app/
  cycles/[cycleId]/
    discovery/page.tsx            ← Add manual source button, MCP tool calls
    monitoring/page.tsx           ← Monitoring dashboard (logs + progress)

migrations/versions/
  xxx_add_embeddings_table.py    ← pgvector embeddings table

.env.example                      ← Add LLM_PROXY_URL, YOUTUBE_PROXY_URL
```

---

## Task 1: Proxy support (LLM + YouTube)

**Files:**
- Modify: `backend/app/core/config.py`
- Modify: `backend/app/providers/llm/openai_compatible.py`
- Modify: `backend/app/providers/youtube/data_api.py`
- Modify: `backend/app/providers/youtube/oembed.py`
- Modify: `backend/app/providers/search/duckduckgo.py`
- Modify: `.env.example`

- [ ] **Step 1: Add proxy config fields**

Edit `backend/app/core/config.py` — add after the existing YouTube/LLM settings:

```python
# Proxy support (optional; when empty, requests go direct)
llm_proxy_url: str = ""
youtube_proxy_url: str = ""
```

- [ ] **Step 2: Add proxy to LLM provider**

Edit `backend/app/providers/llm/openai_compatible.py` — modify the `httpx.Client` construction:

```python
proxy = self.settings.llm_proxy_url if self.settings.llm_proxy_url else None
with httpx.Client(
    timeout=httpx.Timeout(self.settings.llm_timeout_seconds),
    trust_env=False,
    proxy=proxy,          # ADD THIS
    verify=False,          # ADD THIS (always disabled per user requirement)
) as client:
```

- [ ] **Step 3: Add proxy to YouTube Data API provider**

Edit `backend/app/providers/youtube/data_api.py` — add proxy to the client constructor:

```python
def __init__(self, api_key: str, *, timeout_seconds: float = 20.0,
             proxy_url: str | None = None) -> None:
    self._api_key = api_key
    self._timeout = timeout_seconds
    self._proxy_url = proxy_url or os.environ.get("YOUTUBE_PROXY_URL", "")
```

In `get_videos` / `get_channels`, change the client creation:
```python
proxy = self._proxy_url if self._proxy_url else None
client = self._client or httpx.Client(
    timeout=httpx.Timeout(self._timeout),
    trust_env=False,
    proxy=proxy,    # ADD
    verify=False,    # ADD
)
```

- [ ] **Step 4: Add proxy to YouTube oEmbed provider**

Edit `backend/app/providers/youtube/oembed.py`:

```python
def __init__(
    self,
    oembed_url: str,
    timeout_seconds: float,
    proxy_url: str | None = None,
    client: httpx.Client | None = None,
) -> None:
    self.oembed_url = oembed_url
    self.timeout_seconds = timeout_seconds
    self._proxy_url = proxy_url or os.environ.get("YOUTUBE_PROXY_URL", "")
    self._client = client
```

In `lookup`:
```python
proxy = self._proxy_url if self._proxy_url else None
client = self._client or httpx.Client(
    timeout=httpx.Timeout(self.timeout_seconds),
    trust_env=False,
    proxy=proxy,
    verify=False,
)
```

- [ ] **Step 5: Add proxy to DuckDuckGo search provider**

Edit `backend/app/providers/search/duckduckgo.py` — read proxy from env and pass to client:

```python
_proxy = os.environ.get("YOUTUBE_PROXY_URL", "")  # reuse same var for search
...
with httpx.Client(
    timeout=self.timeout_seconds,
    headers=headers,
    proxy=_proxy if _proxy else None,
    verify=False,
) as client:
```

- [ ] **Step 6: Update .env.example**

Add to `.env.example`:
```bash
# Proxy support (optional — leave empty for direct connection)
LLM_PROXY_URL=
YOUTUBE_PROXY_URL=
```

- [ ] **Step 7: Commit**

```bash
git add backend/app/core/config.py \
  backend/app/providers/llm/openai_compatible.py \
  backend/app/providers/youtube/data_api.py \
  backend/app/providers/youtube/oembed.py \
  backend/app/providers/search/duckduckgo.py \
  .env.example
git commit -m "feat(proxy): add LLM_PROXY_URL and YOUTUBE_PROXY_URL support"
```

---

## Task 2: YouTube bug investigation and fix

> The user says "YouTube in manual sources has a problem". Investigate by tracing the YouTube manual-input code path.

**Files:**
- Modify: `backend/app/services/manual_input.py`
- Modify: `backend/app/providers/youtube/oembed.py`
- Test: `backend/tests/`

- [ ] **Step 1: Trace YouTube manual-input code path**

Read `backend/app/services/manual_input.py` lines 100-200 (ingest_youtube method) and `backend/app/providers/youtube/oembed.py` to understand the full flow.

- [ ] **Step 2: Identify the bug**

Common YouTube manual-input bugs:
- oEmbed returns empty `{}` when video not found → partial source with no title
- Video ID not parsed correctly from certain URL formats
- YouTube Data API key missing → fallback to oEmbed but oEmbed fails silently
- Network timeout → catch and return empty, then partial source stored

- [ ] **Step 3: Add error visibility**

Add logging to `YouTubeOEmbedProvider.lookup` so failures are visible:

```python
logger.warning(
    "youtube_oembed_failed",
    extra={"extra_fields": {"video_url": url, "error": str(exc)}},
)
```

- [ ] **Step 4: Fix the specific bug**

Apply fix based on investigation. Common fix patterns:
- If oEmbed fails, return partial source with `title=url` as fallback, don't raise
- If URL parsing returns None, raise `BusinessRuleError("Invalid YouTube URL")`
- If both API and oEmbed fail, store source with `status=no_extractable_text` and user-visible error

- [ ] **Step 5: Add test for YouTube manual input**

Create `backend/tests/test_youtube_manual_input.py`:
```python
def test_youtube_url_parsing():
    from app.providers.youtube.urls import parse_youtube_video_id
    assert parse_youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_video_id("https://youtu.be/shorts/abc") is None
    assert parse_youtube_video_id("") is None

def test_oembed_fallback_returns_partial():
    # When API key missing, oEmbed should return partial metadata
    # not raise an exception
    pass
```

- [ ] **Step 6: Run tests and commit**

```bash
cd backend && .venv/bin/python -m pytest tests/test_youtube_manual_input.py -v
git add backend/app/providers/youtube/ backend/tests/test_youtube_manual_input.py
git commit -m "fix(youtube): resolve manual-input bug in oEmbed fallback"
```

---

## Task 3: MCP server with YouTube, DuckDuckGo, RSS, manual-input tools

**Files:**
- Create: `backend/app/mcp/__init__.py`
- Create: `backend/app/mcp/server.py`
- Create: `backend/app/mcp/tools/__init__.py`
- Create: `backend/app/mcp/tools/youtube.py`
- Create: `backend/app/mcp/tools/duckduckgo.py`
- Create: `backend/app/mcp/tools/rss.py`
- Create: `backend/app/mcp/tools/manual_input.py`
- Modify: `backend/app/main.py` (mount MCP server)
- Modify: `backend/app/core/config.py` (add MCP server settings)

- [ ] **Step 1: Create MCP tools directory structure**

```python
# backend/app/mcp/__init__.py
"""MCP tools server — exposes YouTube, DuckDuckGo, RSS and manual-input tools."""
```

- [ ] **Step 2: Create YouTube MCP tool**

Create `backend/app/mcp/tools/youtube.py`:

```python
"""YouTube MCP tools."""
from __future__ import annotations

import os
from typing import Any

from fastmcp import FastMCP

from app.core.config import get_settings
from app.providers.youtube.data_api import YouTubeDataApiProvider
from app.providers.youtube.oembed import YouTubeOEmbedProvider
from app.providers.youtube.urls import parse_youtube_video_id

mcp = FastMCP("youtube-tools")


@mcp.tool()
def youtube_lookup(url: str) -> dict[str, Any]:
    """Look up YouTube video metadata from a URL (Data API + oEmbed fallback)."""
    video_id = parse_youtube_video_id(url)
    if not video_id:
        return {"error": "Invalid YouTube URL", "url": url}

    settings = get_settings()
    api_key = settings.youtube_api_key.get_secret_value() if settings.youtube_api_key else None
    proxy_url = settings.youtube_proxy_url or os.environ.get("YOUTUBE_PROXY_URL", "")

    if api_key:
        provider = YouTubeDataApiProvider(
            api_key=api_key,
            proxy_url=proxy_url or None,
        )
        videos = provider.get_videos([video_id])
        if video_id in videos:
            v = videos[video_id]
            return {
                "video_id": v.id,
                "title": v.title,
                "description": v.description[:500],
                "channel_id": v.channel_id,
                "channel_title": v.channel_title,
                "published_at": str(v.published_at) if v.published_at else None,
                "duration_seconds": v.duration_seconds,
                "view_count": v.view_count,
                "thumbnail_url": v.thumbnail_url,
            }

    # Fallback to oEmbed
    oembed = YouTubeOEmbedProvider(
        oembed_url=settings.youtube_oembed_url,
        timeout_seconds=settings.youtube_timeout_seconds,
        proxy_url=proxy_url or None,
    )
    result = oembed.lookup(url)
    if not result:
        return {"error": "Could not fetch video metadata", "url": url}
    return {
        "video_id": video_id,
        "title": result.get("title", ""),
        "author_name": result.get("author_name", ""),
        "thumbnail_url": result.get("thumbnail_url", ""),
    }


@mcp.tool()
def youtube_search(query: str, max_results: int = 5) -> dict[str, Any]:
    """Search YouTube for videos matching query (uses Data API search.list)."""
    # Implementation using YouTubeDataApiProvider.search()
    pass
```

- [ ] **Step 3: Create DuckDuckGo MCP tool**

Create `backend/app/mcp/tools/duckduckgo.py`:

```python
"""DuckDuckGo MCP tool."""
from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from app.providers.search.duckduckgo import DuckDuckGoSearchProvider

mcp = FastMCP("search-tools")


@mcp.tool()
def web_search(query: str, max_results: int = 5) -> dict[str, Any]:
    """Search the web using DuckDuckGo."""
    settings = get_settings()
    provider = DuckDuckGoSearchProvider(
        timeout=settings.search_timeout_seconds,
    )
    results = provider.search(query, limit=max_results)
    return {
        "query": query,
        "results": [
            {
                "title": r.title,
                "url": r.url,
                "description": r.description,
                "source": "duckduckgo",
            }
            for r in results
        ],
    }
```

- [ ] **Step 4: Create RSS MCP tool**

Create `backend/app/mcp/tools/rss.py`:

```python
"""RSS MCP tool."""
from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

mcp = FastMCP("rss-tools")


@mcp.tool()
def rss_fetch(feed_url: str, max_items: int = 10) -> dict[str, Any]:
    """Fetch and parse an RSS/Atom feed."""
    # Use the existing RSS feedparser-based logic from rss_feeds.py
    pass
```

- [ ] **Step 5: Create manual-input MCP tool (priority=1)**

Create `backend/app/mcp/tools/manual_input.py`:

```python
"""Manual input MCP tool — adds a source with priority=1 (manual)."""
from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

mcp = FastMCP("manual-input-tools")


@mcp.tool()
def add_manual_source(
    source_type: str,          # "web" | "youtube" | "text" | "pdf"
    url_or_content: str,
    category_id: str,
    title: str | None = None,
    note: str | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Add a manual source with priority=1 (highest priority).

    Returns the created InputSource contract and whether it was deduplicated.
    """
    # Call the existing ManualInputService or InputSourceService
    # Set priority=1 explicitly
    pass
```

- [ ] **Step 6: Create MCP server that combines all tools**

Create `backend/app/mcp/server.py`:

```python
"""Combined FastMCP server with HTTP/SSE transport."""
from __future__ import annotations

from fastmcp import FastMCP
from fastmcp.server.http import http_server

from app.mcp.tools import youtube, duckduckgo, rss, manual_input

# Create combined server
mcp_server = FastMCP("CafeTadris Tools")

# Register tool registries from each module
# (FastMCP allows mounting from multiple sources)
```

Actually for FastMCP, we register the tools directly:

```python
# backend/app/mcp/server.py
from fastmcp import FastMCP

mcp = FastMCP("cafetadris-tools")

# Import and register tools from submodules
from app.mcp.tools import youtube as yt_tools
from app.mcp.tools import duckduckgo as ddg_tools
from app.mcp.tools import rss as rss_tools
from app.mcp.tools import manual_input as mi_tools

# Re-export for external mounting
__all__ = ["mcp"]
```

- [ ] **Step 7: Mount MCP server in main.py**

Edit `backend/app/main.py` — add MCP server as a FastAPI sub-mount:

```python
from fastapi import FastAPI
from fastmcp.server.http import mount_mcp_server

from app.mcp.server import mcp

app = FastAPI()

# Mount MCP server at /mcp
mount_mcp_server(app, mcp, path="/mcp")
```

Note: `mount_mcp_server` may not exist in fastmcp. Instead, use the SSE transport:

```python
# Alternative: run MCP as background task with SSE endpoints
from fastapi import APIRouter
from sse_starlette.sse import EventSourceResponse

mcp_router = APIRouter(prefix="/mcp", tags=["mcp"])

@mcp_router.get("/events")
async def mcp_events():
    # MCP SSE events endpoint
    pass
```

- [ ] **Step 8: Verify fastmcp is installed**

Check `backend/requirements.txt` or `pyproject.toml` for fastmcp.

If not present, add to the requirements file:
```
fastmcp>=0.1.0
```

- [ ] **Step 9: Test MCP server**

```bash
cd backend && .venv/bin/python -c "from app.mcp.server import mcp; print('MCP server loads OK')"
```

- [ ] **Step 10: Commit**

```bash
git add backend/app/mcp/ backend/app/main.py backend/requirements.txt
git commit -m "feat(mcp): add FastMCP server with YouTube, DuckDuckGo, RSS tools"
```

---

## Task 4: Integrate MCP tools into content cycle discovery page

**Goal:** Add "Add Manual Source" button to `/cycles/[cycleId]/discovery`, wire up MCP tools for auto-discovery (YouTube/DuckDuckGo/RSS), connect manual inputs to the cycle's topic pipeline.

**Files:**
- Modify: `backend/app/api/v1/cycles.py` — add manual source endpoint
- Modify: `backend/app/services/discovery.py` — call MCP tools for YouTube/DuckDuckGo/RSS discovery
- Modify: `backend/app/services/input_sources.py` — expose `priority` field
- Create: `frontend/src/app/cycles/[cycleId]/discovery/components/add-source-modal.tsx`
- Modify: `frontend/src/app/cycles/[cycleId]/discovery/page.tsx` — add manual source button
- Modify: `frontend/src/lib/api.ts` — add `apiPost` for `/cycles/{cycleId}/sources`
- Modify: `frontend/src/lib/types.ts` — add manual-source request/response types

- [ ] **Step 1: Add manual-source API endpoint to cycles**

Edit `backend/app/api/v1/cycles.py` — add after existing endpoints:

```python
@router.post("/cycles/{cycle_id}/sources", response_model=InputSourceIngestResponse, status_code=201)
def add_manual_source_to_cycle(
    cycle_id: uuid.UUID,
    payload: ManualSourceToCyclePayload,
    service: ServiceDep,
) -> InputSourceIngestResponse:
    """Add a manual source to a cycle's input pool with priority=1."""
    # 1. Resolve cycle
    cycle = DiscoveryCycleRepository(db).get(cycle_id)
    if not cycle:
        raise NotFoundError("Cycle not found")
    # 2. Call ManualInputService.ingest_* with priority=1
    # 3. Link the source to the cycle via cycle_id in raw_metadata or separate table
    # 4. Return InputContract
```

New payload schema:
```python
class ManualSourceToCyclePayload(BaseModel):
    source_type: Literal["web", "youtube", "text", "pdf"]
    url_or_content: str
    category_id: uuid.UUID          # Must match cycle's category or be AI/Academic
    title: str | None = None
    note: str | None = None
    tags: list[str] | None = None
```

- [ ] **Step 2: Wire MCP YouTube/DuckDuckGo into DiscoveryService**

Edit `backend/app/services/discovery.py` — add MCP-based search:

```python
async def search_with_mcp_tools(
    self,
    cycle: DiscoveryCycle,
    keyword: str,
    category: Category,
) -> list[SearchResult]:
    """Use MCP tools (YouTube search, DuckDuckGo, RSS) instead of only DuckDuckGo."""
    results: list[SearchResult] = []

    # 1. DuckDuckGo search via MCP tool
    ddg_result = call_mcp_tool("web_search", {"query": keyword, "max_results": 5})
    for r in ddg_result.get("results", []):
        results.append(SearchResult(
            title=r["title"], url=r["url"], description=r["description"],
            source="duckduckgo", video_id=None,
        ))

    # 2. YouTube search via MCP tool (if YouTube API key set)
    if self.settings.youtube_api_key:
        yt_result = call_mcp_tool("youtube_search", {"query": keyword, "max_results": 5})
        for r in yt_result.get("results", []):
            results.append(SearchResult(
                title=r["title"], url=r["url"], description=r.get("description", ""),
                source="youtube", video_id=r.get("video_id"),
            ))

    # 3. RSS feeds for this category (if any)
    for feed_url in get_rss_feeds_for_category(category.id):
        rss_result = call_mcp_tool("rss_fetch", {"feed_url": feed_url, "max_items": 5})
        for item in rss_result.get("items", []):
            results.append(SearchResult(
                title=item["title"], url=item["link"],
                description=item.get("description", ""),
                source="rss", video_id=None,
            ))

    return results
```

- [ ] **Step 3: Create AddSourceModal component**

Create `frontend/src/app/cycles/[cycleId]/discovery/components/add-source-modal.tsx`:

```tsx
"use client";
// Modal with source type tabs (web/youtube/text/pdf)
// On submit: POST /cycles/{cycleId}/sources
// Show result: source ID, deduplicated flag, priority
// On success: close modal and show inline alert
```

- [ ] **Step 4: Update discovery page with Add Source button**

Edit `frontend/src/app/cycles/[cycleId]/discovery/page.tsx` — add:

```tsx
// In the PageHeader actions, add:
<button type="button" className="button button-ghost" onClick={() => setShowAddSource(true)}>
  + افزودن منبع دستی
</button>

// Add modal:
{showAddSource && <AddSourceModal cycleId={cycleId} onClose={() => setShowAddSource(false)} onAdded={progress.reload} />}
```

- [ ] **Step 5: Set priority=1 for manual sources**

Edit `backend/app/services/input_sources.py` — in the `ingest()` method:

```python
priority = priority_for(method)  # This already sets priority
# But for manual inputs from cycle, always set to 1 (highest)
if method == InputMethod.MANUAL:
    source.priority = 1  # Override: manual always gets highest priority
```

Wait — check the existing code. The `priority` is already set based on `InputMethod`. `InputMethod.MANUAL` should already give `priority=1`. Verify this by reading the `priority_for` function.

- [ ] **Step 6: Connect input_sources to topics**

The key question: how does an `InputSource` become a `Topic` in the cycle?

Options:
A. When source is ingested → check duplicate → if new, create `Topic` immediately
B. When source is ingested → store in `input_sources` → Discovery workflow reads from `input_sources` and creates topics

Option B is better: keep the existing flow where discovery workflow creates topics, but make it read from `input_sources` (with priority ordering) instead of running its own search.

Edit `backend/app/services/discovery.py` — in the discovery workflow, instead of:
```python
search_results = self.search(query=keyword.text, category=category)
```
Use:
```python
# Check input_sources first (priority 1 = manual)
manual_sources = self.sources.get_for_cycle(cycle_id=cycle.id, category=category, priority=1)
# Then do auto-discovery (priority 2)
auto_sources = self.sources.get_for_cycle(cycle_id=cycle.id, category=category, priority=2)
# Merge: manual first, then auto, dedup by dedupe_key
```

- [ ] **Step 7: Commit**

```bash
git add backend/app/api/v1/cycles.py \
  backend/app/services/discovery.py \
  backend/app/services/input_sources.py \
  frontend/src/app/cycles/[cycleId]/
git commit -m "feat(cycle-discovery): integrate MCP tools and manual source input"
```

---

## Task 5: pgvector setup and vector duplicate detection

**Goal:** Store `data/ai.json` as pgvector embeddings; run similarity checks on every source ingestion to detect duplicates.

**Files:**
- Create: `backend/app/models/embeddings.py`
- Create: `backend/migrations/versions/xxx_add_embeddings_table.py`
- Create: `backend/app/services/embeddings.py`
- Create: `backend/app/services/duplicate_checker.py`
- Create: `backend/app/services/vector_loader.py` (load data/ai.json)
- Modify: `backend/app/services/input_sources.py` (check duplicates on ingest)
- Modify: `backend/app/core/config.py` (add embedding model config)

- [ ] **Step 1: Create Embedding model**

Create `backend/app/models/embeddings.py`:

```python
"""Embedding model for pgvector duplicate detection."""
from __future__ import annotations

import uuid

from sqlalchemy import (
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class PublishedContent(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Vectorized published content for duplicate detection.

    Uses pgvector (vector(1536)) for cosine similarity search.
    """
    __tablename__ = "published_content"

    category_slug: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    link: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    embedding: Mapped[bytes] = mapped_column(postgresql.BYTEA, nullable=False)
    # vector(1536) stored as BYTEA for portability
    source_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published_at: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        Index("ix_published_content_category_channel", "category_slug", "channel"),
    )
```

- [ ] **Step 2: Create pgvector migration**

Create `backend/migrations/versions/xxx_add_embeddings_table.py`:

```python
"""Add published_content table with pgvector."""
from alembic import op
import sqlalchemy as sa
from pg蓉vector_loader import enable_vector_extension

revision = "xxxxxxxx"
down_revision = "b8f2c5d9a104"
...

def upgrade() -> None:
    # Enable pgvector extension
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector SCHEMA public")

    # Create table
    op.create_table("published_content", ...)

    # Add vector column with dimension 1536 (OpenAI text-embedding-3-small)
    # Note: pgvector requires dimension at column creation time
    op.execute("""
        ALTER TABLE published_content
        ADD COLUMN embedding vector(1536)
        GENERATED ALWAYS AS (encode(embedding, 'hex')::bytea) STORED
    """)
```

Note: pgvector `GENERATED ALWAYS AS` syntax varies by version. Use a separate migration approach:

```python
# Use pgvector's vector(1536) type directly in column definition
from sqlalchemy.dialects.postgresql import vector

op.create_table(
    "published_content",
    Column("id", UUID, primary_key=True),
    Column("category_slug", String(32), nullable=False),
    Column("embedding", Vector(1536), nullable=False),  # Requires pgvector 0.5+
    ...
)
```

- [ ] **Step 3: Create embeddings service**

Create `backend/app/services/embeddings.py`:

```python
"""Embedding generation and vector storage using OpenAI embeddings API."""
from __future__ import annotations

import os
from typing import Any

import httpx
import numpy as np

from app.core.config import get_settings
from app.models.embeddings import PublishedContent
from app.repositories.embeddings import PublishedContentRepository


class EmbeddingsService:
    """Generate embeddings and store/retrieve from pgvector."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = PublishedContentRepository(db)
        self._embedding_dim = 1536  # text-embedding-3-small

    def _get_embedding(self, text: str) -> np.ndarray:
        """Call OpenAI embeddings API (or mock for dev)."""
        settings = get_settings()

        # Use LLM proxy if set
        proxy_url = settings.llm_proxy_url or os.environ.get("LLM_PROXY_URL", "")

        if settings.llm_provider == "mock":
            # Deterministic mock: hash-based pseudo-embedding
            h = hash(text) % (2**32)
            vec = np.zeros(self._embedding_dim, dtype=np.float32)
            seed = int.from_bytes(str(h).encode(), "little")
            rng = np.random.default_rng(seed)
            vec[:] = rng.standard_normal(self._embedding_dim)
            norm = np.linalg.norm(vec)
            return vec / norm if norm > 0 else vec

        api_key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else ""
        headers = {"Authorization": f"Bearer {api_key}"}
        payload = {
            "model": "text-embedding-3-small",
            "input": text[:8000],
        }
        timeout = httpx.Timeout(30.0)
        proxy = proxy_url if proxy_url else None

        with httpx.Client(proxy=proxy, verify=False, timeout=timeout) as client:
            resp = client.post(
                f"{settings.llm_base_url}/embeddings",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            embedding = data["data"][0]["embedding"]
            return np.array(embedding, dtype=np.float32)

    def store_content(
        self,
        category_slug: str,
        channel: str,
        title: str,
        text: str,
        link: str,
        source_id: str | None = None,
        published_at: str | None = None,
    ) -> PublishedContent:
        """Generate embedding and store content in pgvector."""
        combined = f"{title}\n\n{text[:2000]}"
        vector = self._get_embedding(combined)
        return self.repo.add(
            category_slug=category_slug,
            channel=channel,
            title=title,
            text=text,
            link=link,
            embedding=vector.tobytes(),
            source_id=source_id,
            published_at=published_at,
        )

    def find_similar(
        self,
        text: str,
        category_slug: str,
        channel: str,
        threshold: float = 0.85,
        limit: int = 3,
    ) -> list[PublishedContent]:
        """Find similar published content by cosine similarity."""
        vector = self._get_embedding(text)
        return self.repo.similarity_search(
            vector=vector,
            category_slug=category_slug,
            channel=channel,
            threshold=threshold,
            limit=limit,
        )
```

Wait — the embedding dimension must match what we generate. `text-embedding-3-small` produces 1536-dim vectors. But we don't have an embedding API key in dev. For mock, use 1536-dim random vectors normalized to unit length.

- [ ] **Step 4: Create repository for embeddings**

Create `backend/app/repositories/embeddings.py`:

```python
"""Repository for published_content (pgvector)."""
from __future__ import annotations

import numpy as np
from sqlalchemy import func, literal_column
from sqlalchemy.dialects.postgresql import bytea
from sqlalchemy.orm import Session

from app.models.embeddings import PublishedContent


class PublishedContentRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(
        self,
        category_slug: str,
        channel: str,
        title: str,
        text: str,
        link: str,
        embedding: bytes,
        source_id: str | None = None,
        published_at: str | None = None,
    ) -> PublishedContent:
        row = PublishedContent(
            category_slug=category_slug,
            channel=channel,
            title=title,
            text=text,
            link=link,
            embedding=embedding,
            source_id=source_id,
            published_at=published_at,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return row

    def similarity_search(
        self,
        vector: np.ndarray,
        category_slug: str,
        channel: str,
        threshold: float,
        limit: int,
    ) -> list[PublishedContent]:
        """pgvector cosine similarity: 1 - (vec <=> column) >= threshold."""
        vec_bytes = vector.tobytes()
        query = (
            self.db.query(PublishedContent)
            .filter(PublishedContent.category_slug == category_slug)
            .filter(PublishedContent.channel == channel)
            .filter(
                func.bytea_send(PublishedContent.embedding)
                .op("<=>")(func.bytea_send(literal_column(f"'{vec_bytes}'::bytea")))
                .op(">=")(threshold)
            )
            .limit(limit)
        )
        return query.all()
```

pgvector similarity syntax: `vector <=> embedding` returns cosine distance. So `1 - (vec <=> embedding) >= threshold` for similarity.

- [ ] **Step 5: Create vector loader for data/ai.json**

Create `backend/app/services/vector_loader.py`:

```python
"""Load data/ai.json into the embeddings table."""
from __future__ import annotations

import json
from pathlib import Path

from app.services.embeddings import EmbeddingsService


def load_ai_content(db: Session) -> int:
    """Load all entries from data/ai.json into published_content.

    Returns the number of entries loaded.
    """
    path = Path(__file__).parent.parent.parent.parent / "data" / "ai.json"
    if not path.exists():
        return 0

    with open(path) as f:
        items = json.load(f)

    svc = EmbeddingsService(db)
    loaded = 0
    for item in items:
        try:
            svc.store_content(
                category_slug="ai",
                channel=item["channel"],
                title=item["text"][:200] if item["text"] else "",
                text=item["text"],
                link=item["link"],
                source_id=f"telegram_{item['message_id']}",
                published_at=item["date"],
            )
            loaded += 1
        except Exception:
            pass  # Skip duplicates (link unique constraint)
    return loaded
```

- [ ] **Step 6: Create duplicate checker service**

Create `backend/app/services/duplicate_checker.py`:

```python
"""Vector-based duplicate detection with two rules."""
from dataclasses import dataclass
from __future__ import annotations

from typing import Literal

from app.models.embeddings import PublishedContent
from app.repositories.embeddings import PublishedContentRepository
from app.services.embeddings import EmbeddingsService


@dataclass
class DuplicateCheckResult:
    is_duplicate: bool
    reason: str | None          # "SAME_TOPIC_SAME_CHANNEL" | "DIFFERENT_ANGLE_ACCEPTABLE"
    matched_content: PublishedContent | None
    similarity_score: float | None


class DuplicateChecker:
    """Detect duplicate topics using vector similarity + rules.

    Rule 1 — FORBIDDEN: same topic, same angle, same main points, same channel
    Rule 2 — ALLOWED:   same topic, different angle/depth/application
                        (difference must be explicitly stated)
    """

    def __init__(self, db: Session) -> None:
        self.db = db
        self.embeddings = EmbeddingsService(db)
        self.repo = PublishedContentRepository(db)

    def check(
        self,
        title: str,
        text: str,
        category_slug: str,   # "ai" | "academic"
        channel: str,          # "telegram_ai" | "blog" | "youtube" | etc.
        threshold: float = 0.85,
    ) -> DuplicateCheckResult:
        """Check if a new topic+content is a duplicate of published content."""

        # Step 1: Vector similarity search in same category+channel
        similar = self.embeddings.find_similar(
            text=f"{title}\n\n{text[:2000]}",
            category_slug=category_slug,
            channel=channel,
            threshold=threshold,
            limit=3,
        )

        if not similar:
            return DuplicateCheckResult(
                is_duplicate=False,
                reason=None,
                matched_content=None,
                similarity_score=None,
            )

        best_match = similar[0]
        # Compute exact similarity
        import numpy as np
        new_vec = self.embeddings._get_embedding(f"{title}\n\n{text[:2000]}")
        stored_vec = np.frombuffer(best_match.embedding, dtype=np.float32)
        similarity = float(np.dot(new_vec, stored_vec))

        # Rule 1: same category + same channel + high similarity
        if similarity >= threshold and best_match.category_slug == category_slug:
            # Need to check if angle is different
            # Simple heuristic: if title has different keywords than best_match.title
            # Consider it a different angle
            title_similarity = self._title_similarity(title, best_match.title)
            if title_similarity >= 0.7:
                return DuplicateCheckResult(
                    is_duplicate=True,
                    reason="SAME_TOPIC_SAME_CHANNEL",
                    matched_content=best_match,
                    similarity_score=similarity,
                )
            else:
                return DuplicateCheckResult(
                    is_duplicate=False,
                    reason="DIFFERENT_ANGLE_ACCEPTABLE",
                    matched_content=best_match,
                    similarity_score=similarity,
                )

        return DuplicateCheckResult(
            is_duplicate=False,
            reason=None,
            matched_content=best_match,
            similarity_score=similarity,
        )

    def _title_similarity(self, title1: str, title2: str) -> float:
        """Simple word-overlap similarity for title comparison."""
        words1 = set(title1.lower().split())
        words2 = set(title2.lower().split())
        if not words1 or not words2:
            return 0.0
        intersection = words1 & words2
        union = words1 | words2
        return len(intersection) / len(union)
```

- [ ] **Step 7: Wire duplicate check into input ingestion**

Edit `backend/app/services/input_sources.py` — after `dedupe_key` check:

```python
# After ingest, run duplicate check if content has meaningful text
if source.extracted_text and len(source.extracted_text) > 50:
    checker = DuplicateChecker(self.db)
    result = checker.check(
        title=source.title or "",
        text=source.extracted_text,
        category_slug=source.category.slug if source.category else "",
        channel=source.source_type.value,  # Use source_type as channel proxy
    )
    if result.is_duplicate:
        logger.warning(
            "duplicate_detected",
            extra={
                "extra_fields": {
                    "source_id": str(source.id),
                    "reason": result.reason,
                    "matched_id": str(result.matched_content.id),
                }
            },
        )
        # Store duplicate info in raw_metadata
        source.raw_metadata["duplicate_check"] = {
            "is_duplicate": True,
            "reason": result.reason,
            "matched_id": str(result.matched_content.id),
            "similarity": result.similarity_score,
        }
```

- [ ] **Step 8: Create CLI command to load ai.json**

Create `backend/app/cli/load_embeddings.py`:

```python
"""CLI: python -m app.cli.load_embeddings"""
import sys
from app.db.session import SessionLocal
from app.services.vector_loader import load_ai_content

def main():
    db = SessionLocal()
    try:
        count = load_ai_content(db)
        print(f"Loaded {count} entries from data/ai.json")
    finally:
        db.close()

if __name__ == "__main__":
    main()
```

- [ ] **Step 9: Run and commit**

```bash
cd backend && .venv/bin/python -m app.cli.load_embeddings
# Should output: Loaded 24 entries from data/ai.json

git add backend/app/models/embeddings.py \
  backend/app/repositories/embeddings.py \
  backend/app/services/embeddings.py \
  backend/app/services/duplicate_checker.py \
  backend/app/services/vector_loader.py \
  backend/app/services/input_sources.py \
  backend/app/cli/load_embeddings.py \
  backend/migrations/versions/
git commit -m "feat(embeddings): add pgvector duplicate detection with rules"
```

---

## Task 6: Store approved content in vector DB (for published content)

**Goal:** After content is approved for publishing (in the approval workflow), store it in the `published_content` table for future duplicate checking.

**Files:**
- Modify: `backend/app/services/approvals.py`
- Modify: `backend/app/api/v1/approvals.py`
- Test: `backend/tests/test_approvals.py`

- [ ] **Step 1: Find where approval happens**

Read `backend/app/services/approvals.py` to find where topics are approved. The `approve` method or similar.

- [ ] **Step 2: Add vector storage to approval service**

Edit `backend/app/services/approvals.py` — in the approve method:

```python
from app.services.embeddings import EmbeddingsService
from app.services.duplicate_checker import DuplicateChecker

def approve(self, topic_id: uuid.UUID, reviewer_id: str) -> Topic:
    topic = self._approve_impl(topic_id, reviewer_id)  # existing logic

    # After approval, store in vector DB for duplicate detection
    if topic.status == TopicStatus.APPROVED:
        emb_svc = EmbeddingsService(self.db)
        # Get the topic's content text (research brief + source text)
        content_text = self._get_topic_content_text(topic)
        channel = self._topic_to_channel(topic)  # "telegram_ai", "blog", etc.

        emb_svc.store_content(
            category_slug=topic.category.slug,
            channel=channel,
            title=topic.title,
            text=content_text,
            link=f"internal://topic/{topic.id}",
            source_id=str(topic.id),
        )
```

- [ ] **Step 3: Add API endpoint to approve with vector store**

The existing approval endpoint already calls the service. No changes needed to API layer.

- [ ] **Step 4: Commit**

```bash
git commit -m "feat(approvals): store approved content in vector DB"
```

---

## Task 7: Content cycle monitoring

**Goal:** Add a monitoring dashboard to understand where workflow problems are — logs/errors per stage + progress stats for each workflow stage.

**Files:**
- Create: `backend/app/services/monitoring.py`
- Create: `backend/app/api/v1/monitoring.py`
- Create: `frontend/src/app/cycles/[cycleId]/monitoring/page.tsx`
- Modify: `frontend/src/lib/types.ts`

- [ ] **Step 1: Create monitoring service**

Create `backend/app/services/monitoring.py`:

```python
"""Cycle monitoring: progress stats and error tracking per workflow stage."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.discovery import Topic
from app.models.workflow import WorkflowRun
from app.models.enums import WorkflowType, WorkflowStatus


@dataclass
class StageStats:
    stage: str              # "discovery" | "approval" | "selection" | "research" | "content" | "qc"
    status: str
    total: int
    successful: int
    failed: int
    in_progress: int
    error_rate: float


@dataclass
class MonitoringReport:
    cycle_id: uuid.UUID
    stages: list[StageStats]
    workflow_errors: list[dict[str, Any]]
    topic_stats: dict[str, int]  # discovered, approved, rejected, pending


class MonitoringService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_report(self, cycle_id: uuid.UUID) -> MonitoringReport:
        # Topics per stage
        topic_stats = self._topic_stats(cycle_id)

        # Workflow runs with errors
        workflow_errors = self._workflow_errors(cycle_id)

        # Per-stage stats from topics
        stages = [
            self._stage_from_topics(cycle_id, "discovery", topic_stats),
            self._stage_from_topics(cycle_id, "approval", topic_stats),
            self._stage_from_topics(cycle_id, "selection", topic_stats),
            self._stage_from_topics(cycle_id, "research", topic_stats),
            self._stage_from_topics(cycle_id, "content_generation", topic_stats),
            self._stage_from_topics(cycle_id, "qc", topic_stats),
        ]

        return MonitoringReport(
            cycle_id=cycle_id,
            stages=stages,
            workflow_errors=workflow_errors,
            topic_stats=topic_stats,
        )

    def _topic_stats(self, cycle_id: uuid.UUID) -> dict[str, int]:
        result = self.db.execute(
            select(
                func.count(Topic.id).label("total"),
                func.count(Topic.id).filter(Topic.status == "approved").label("approved"),
                func.count(Topic.id).filter(Topic.status == "rejected").label("rejected"),
                func.count(Topic.id).filter(Topic.status == "pending").label("pending"),
            ).where(Topic.discovery_cycle_id == cycle_id)
        ).one()
        return {
            "total": result.total or 0,
            "approved": result.approved or 0,
            "rejected": result.rejected or 0,
            "pending": result.pending or 0,
        }

    def _workflow_errors(self, cycle_id: uuid.UUID) -> list[dict[str, Any]]:
        runs = self.db.execute(
            select(WorkflowRun).where(
                WorkflowRun.discovery_cycle_id == cycle_id,
                WorkflowRun.status == WorkflowStatus.FAILED.value,
            )
        ).scalars().all()
        return [
            {
                "workflow_id": str(r.id),
                "workflow_type": r.workflow_type,
                "status": r.status,
                "error_message": r.error_message,
                "started_at": r.started_at.isoformat() if r.started_at else None,
            }
            for r in runs
        ]
```

- [ ] **Step 2: Create monitoring API endpoint**

Create `backend/app/api/v1/monitoring.py`:

```python
"""Cycle monitoring endpoints."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.services.monitoring import MonitoringService

router = APIRouter(tags=["monitoring"])


@router.get("/cycles/{cycle_id}/monitoring")
def get_cycle_monitoring(cycle_id: uuid.UUID, db: Session = Depends(get_db)):
    svc = MonitoringService(db)
    return svc.get_report(cycle_id)
```

Add to `backend/app/api/v1/router.py`:
```python
from app.api.v1.monitoring import router as monitoring_router
router.include_router(monitoring_router)
```

- [ ] **Step 3: Create monitoring frontend page**

Create `frontend/src/app/cycles/[cycleId]/monitoring/page.tsx`:

```tsx
"use client";
// Fetches GET /api/v1/cycles/{cycleId}/monitoring
// Shows:
// - Per-stage stats table (discovery/approval/selection/research/content/qc)
// - Error list with workflow type, message, timestamp
// - Topic funnel: discovered → approved → selected → researched → generated → QC passed
// Uses existing UI components: SectionCard, StatCard, Badge, EmptyState
```

- [ ] **Step 4: Add monitoring link to cycle sidebar**

Edit `frontend/src/app/cycles/[cycleId]/layout.tsx` — add "مانیتورینگ" link in the cycle sidebar navigation.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/monitoring.py \
  backend/app/api/v1/monitoring.py \
  backend/app/api/v1/router.py \
  frontend/src/app/cycles/[cycleId]/monitoring/
git commit -m "feat(monitoring): add cycle monitoring with stage stats and error tracking"
```

---

## Task 8: Writer config — discovery/selection counts

**Goal:** Make discovery targets (30 AI, 30 Academic), approval counts (15/15), selection counts (7/7) configurable via API + UI.

**Files:**
- Modify: `backend/app/api/v1/writer_config.py`
- Modify: `backend/app/core/config.py`
- Create: `backend/app/services/writer_config.py`
- Modify: `frontend/src/app/writer-config/page.tsx`

- [ ] **Step 1: Extend config with all adjustable counts**

Edit `backend/app/core/config.py` — add:

```python
# Adjustable process counts
discovery_results_per_keyword: int = 5
discovery_target_ai: int = 30
discovery_target_academic: int = 30
approval_target_ai: int = 15
approval_target_academic: int = 15
selection_target_reels_ai: int = 7
selection_target_reels_academic: int = 7
selection_target_longform_ai: int = 7
selection_target_longform_academic: int = 7
```

- [ ] **Step 2: Create WriterConfigLimits schema and endpoint**

Edit `backend/app/api/v1/writer_config.py` — add new model and endpoint:

```python
class WriterConfigLimits(BaseModel):
    """All adjustable counts for the content cycle."""
    discovery_results_per_keyword: int
    discovery_target_ai: int
    discovery_target_academic: int
    approval_target_ai: int
    approval_target_academic: int
    selection_target_reels_ai: int
    selection_target_reels_academic: int
    selection_target_longform_ai: int
    selection_target_longform_academic: int


@router.get("/writer-config/limits", response_model=WriterConfigLimits)
def get_writer_config_limits() -> WriterConfigLimits:
    settings = get_settings()
    return WriterConfigLimits(
        discovery_results_per_keyword=settings.discovery_results_per_keyword,
        discovery_target_ai=settings.discovery_target_ai,
        discovery_target_academic=settings.discovery_target_academic,
        approval_target_ai=settings.approval_target_ai,
        approval_target_academic=settings.approval_target_academic,
        selection_target_reels_ai=settings.selection_target_reels_ai,
        selection_target_reels_academic=settings.selection_target_reels_academic,
        selection_target_longform_ai=settings.selection_target_longform_ai,
        selection_target_longform_academic=settings.selection_target_longform_academic,
    )
```

- [ ] **Step 3: Update frontend writer-config page**

Edit `frontend/src/app/writer-config/page.tsx` — add a new `SectionCard` with editable count fields that `PUT /api/v1/writer-config/limits`.

- [ ] **Step 4: Commit**

```bash
git commit -m "feat(writer-config): add adjustable discovery/selection counts"
```

---

## Task 9: End-to-end testing of the complete content cycle

**Goal:** Run the full content cycle end-to-end with a real proxy connection to verify all parts work together. Also ensure .env has the required variables filled in.

**Files:**
- Modify: `.env` (fill in required values)
- Test: Full cycle test

- [ ] **Step 1: Fill in .env with required variables**

Read `.env.example` and fill in the actual values needed for testing:

```bash
# Copy from .env.example and fill these in:
DATABASE_URL=postgresql+psycopg://cafetadris:change-me@127.0.0.1:5433/cafetadris
LLM_PROXY_URL=http://127.0.0.1:8888   # or leave empty
YOUTUBE_PROXY_URL=http://127.0.0.1:8888  # or leave empty
YOUTUBE_API_KEY=   # your key here
LLM_API_KEY=       # your API key here
```

- [ ] **Step 2: Create E2E test script**

Create `backend/tests/e2e/test_full_cycle.py`:

```python
"""End-to-end test of the content cycle with MCP tools."""
import uuid

def test_full_cycle_with_manual_source_and_discovery():
    """Test the complete cycle: manual source → discovery → approval → vector store."""
    # 1. Create cycle with custom targets (5/5 for testing)
    cycle = create_test_cycle(target_ai=5, target_academic=5)

    # 2. Add a manual source with priority=1
    source_resp = client.post(
        f"/api/v1/cycles/{cycle.id}/sources",
        json={"source_type": "web", "url_or_content": "https://example.com/ai-topic",
              "category_id": str(ai_category.id)},
    )
    assert source_resp.status_code == 201
    assert source_resp.json()["source"]["priority"] == 1

    # 3. Start discovery (uses MCP tools: YouTube + DuckDuckGo + RSS)
    start_resp = client.post(f"/api/v1/cycles/{cycle.id}/discovery/start")
    assert start_resp.status_code == 202

    # 4. Poll until discovery completes
    poll_until_complete(f"/api/v1/cycles/{cycle.id}/discovery")

    # 5. Verify topics were created (including manual source)
    topics = get_topics(cycle.id)
    assert len(topics) >= 1  # at least the manual source

    # 6. Verify vector duplicate check ran (check raw_metadata)
    # 7. Approve 2 topics
    # 8. Verify approved content was stored in vector DB
    # 9. Verify monitoring shows all stages
```

- [ ] **Step 3: Run full E2E test**

```bash
cd backend && .venv/bin/python -m pytest tests/e2e/test_full_cycle.py -v
```

Expected outcomes:
- Manual source gets priority=1 in `input_sources`
- Discovery creates topics from MCP YouTube + DuckDuckGo + RSS tools
- Approved content is stored in `published_content` with embedding
- Duplicate checker detects similar content
- Monitoring shows all 6 stages with stats

- [ ] **Step 4: Commit**

```bash
git commit -m "test(e2e): full cycle test with MCP tools and vector duplicate check"
```

---

## Final Verification Checklist

After all tasks, run this before declaring complete:

```bash
# Backend
cd backend && .venv/bin/python -m pytest -q  # must pass
.venv/bin/ruff check app tests
.venv/bin/ruff format --check app tests

# Frontend
cd frontend && npm run typecheck && npm run build

# E2E
cd backend && .venv/bin/python -m pytest tests/e2e/test_full_cycle.py -v
```

---

## Dependency Order (safe to run in parallel after plan)

```
Task 1 (proxy) → done first, all other tasks depend on network
Task 2 (YouTube bug) → independent, fix anytime
Task 3 (MCP server) → done before Task 4
Task 4 (cycle integration) → needs Task 3
Task 5 (pgvector) → done in parallel with Task 4
Task 6 (approved→vector) → needs Task 5
Task 7 (monitoring) → independent
Task 8 (writer config) → independent
Task 9 (E2E test) → done last after all above
```
