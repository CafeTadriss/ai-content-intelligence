# System Architecture

**Status:** current as of 2026-11-22 (Phase 1 baseline + stabilization).

## 1. Style: Modular Monolith

One deployable FastAPI application + one Next.js frontend + PostgreSQL. No microservices, no external broker. The mandate's orchestrator/team model is realized as **services within one process**, with a durable DB-backed queue for long-running work (see [workflow-orchestration.md](workflow-orchestration.md)).

```text
Next.js (RTL, client-fetch)  ──HTTP──▶  FastAPI /api/v1  ──▶  Services  ──▶  Repositories  ──▶  PostgreSQL (+pgvector)
                                              │                    │
                                              │                    ├─▶ Providers (LLM, search, fetch, YT, RSS, PDF, images, storage)
                                              │                    └─▶ Writers (5) + QC + duplicate checker
                                              └─▶ /mcp (MCP tools over Streamable HTTP)
```

## 2. Layers and dependency direction

`API (api/v1) → Application Services → Domain/Repositories → Models`

- **API routers** (`app/api/v1/`): thin — validate, call a service, map errors. Auth guards (`require_admin/editor/reviewer`) declared as dependencies.
- **Services** (`app/services/`): own business rules and workflow orchestration. One service per business capability (approvals, selections, research, content, quality, publishing-gate, …).
- **Repositories** (`app/repositories/`): explicit persistence queries; no business decisions.
- **Models** (`app/models/`): SQLAlchemy 2.x typed mappings; enums in `models/enums.py` are the single source of state vocabulary.
- **Providers** (`app/providers/`): every external system sits behind an interface + factory (`build_llm_provider`, `build_search_provider`, `build_image_provider`, …). Services never import vendor SDKs.

Hard rules (from `AGENTS.md` §3): domain logic does not import FastAPI/SQLAlchemy sessions in signatures that tests exercise; business data is never hardcoded in services (catalog lives in DB + seed).

## 3. Module map

| Module | Key services | Key API router |
|---|---|---|
| Catalog | `catalog.py` | `categories.py`, `keywords.py`, `courses.py` |
| Inputs | `manual_input.py`, `input_sources.py`, `cycle_sources.py` | `inputs.py`, `cycle_sources.py` |
| Discovery | `discovery.py`, `source_discovery.py`, `discovery_settings.py`, `discovery_scheduler.py`, `rss_feeds.py` | `discovery.py`, `source_discovery.py` |
| Topics/Clustering | `topic_processing.py`, `clustering.py` | `opportunities.py` |
| Approvals | `approvals.py` | `approvals.py` |
| Selections | `selections.py` | `selections.py` |
| Research | `research.py`, `research_factory.py` | `research.py` |
| Content | `content.py`, `revision.py` | `content.py` |
| Quality | `quality.py` | (part of content router) |
| Publishing gate | `publishing.py` (duplicate gate + vector archive) | (review/publish endpoints in content router) |
| Workflows | `workflows.py`, `dispatch.py`, `worker.py`, `recovery.py`, `cancellation.py` | `workflows.py` |
| Visual | `visual.py` | `visual.py` |
| Governance | `auth.py`, `runtime_settings.py` | `auth.py`, `writer_config.py` |
| Observability | `monitoring.py`, `pipeline_trace.py`, `tool_health.py`, `dashboard.py` | `monitoring.py`, `tools.py` |

## 4. Provider isolation (adapters)

| Concern | Provider(s) | Config hooks (env) |
|---|---|---|
| LLM | `mock` (deterministic offline), `openai_compatible` (any OpenAI-compatible endpoint, strict JSON schema) | `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_PROXY_URL` |
| Search | `duckduckgo` (ddgs lib + HTML fallback, Persian-aware) | `SEARCH_*`, `SEARCH_PROXY_URL` |
| Fetch | `SafeWebFetcher` — SSRF-safe | `FETCH_*` |
| YouTube | Data API v3 + oEmbed fallback | `YOUTUBE_API_KEY`, `YOUTUBE_PROXY_URL`, quota guards |
| RSS | `HttpFeedReader` on SafeWebFetcher (ETag-aware) | `RSS_USER_AGENT` |
| PDF | `pypdf` extractor (never raises) | size/page limits |
| Images | `mock`, `openai_images` | `IMAGE_API_KEY`/`IMAGE_PROVIDER_BASE_URL`/`IMAGE_MODEL_NAME` or DB row (key = env-var *name*) |
| Storage | `LocalFileStorage` (traversal-safe, atomic) | `STORAGE_ROOT` |
| Extraction | trafilatura + BeautifulSoup fallback | — |

Proxy support exists for LLM/search/YouTube outbound calls (opt-in, empty default).

## 5. Cross-cutting

- **Errors:** typed taxonomy in `core/errors.py` → consistent JSON `{error:{code,message,details}}`; no stack traces to clients.
- **Logging:** structured JSON (`core/logging.py`), request-id middleware, secret redaction by construction (providers never log keys).
- **Audit:** `audit_events` table records every human decision and consequential system action (actor, entity, details JSON).
- **Config:** single pydantic-settings class (`core/config.py`); production validator refuses unsafe boot (auth off, missing keys).
- **MCP:** agent-facing tools at `/mcp` (YouTube/DuckDuckGo/RSS/manual sources) — the same Input Contract as the UI.

## 6. Extension points (where new features attach)

- **New channel writer:** `app/writers/<channel>/` with prompts + schema + validators; register in content planning (`services/content.py`).
- **New discovery source:** new adapter under `app/providers/` + wiring in `services/source_discovery.py`; per-category settings already carry a source list.
- **New publishing target (blog/Telegram):** publishing policy + job tables (Phase 5/6), provider adapter, dispatch via the durable queue — see [publishing-workflow.md](../workflows/publishing-workflow.md).
- **Category-scoped RBAC:** `users` + `user_categories` link (Phase 2), guards extended in `api/deps.py`.
