# Content Pipeline Unification & Automation — Refactor Plan

| Property | Value |
|---|---|
| Document | `docs/content-pipeline-refactor-plan.md` |
| Status | **Living document** — update the progress table in §16 after every phase |
| Baseline commit | `61658a0` (branch `feature/product-platform`) |
| Migration head at baseline | `a7b8c9d0e1f2` (`dynamic_categories`) |
| Backend | FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL/pgvector |
| Frontend | Next.js 16 + React 19, hand-rolled design system, RTL Persian |
| Owner | Platform engineering |

> This is **not** a greenfield rewrite. Every phase must keep the existing
> working pipeline, persisted runtime settings, and human approval gates intact.
> New behaviour is added behind explicit, reversible seams.

---

## 0. How to use this document

1. Read §2 (mandate → current state) to see what already exists.
2. Implement phases **in order** (§12). Each phase is independently shippable.
3. After a phase: run its acceptance checks, record tests actually executed in
   §16, and flip its status.
4. If reality diverges from the plan, change the plan in the same commit as the
   code — never leave the document describing a system that no longer exists.

---

## 1. Executive summary

The platform already has a strong, tested core: discovery cycles, explainable
topic scoring, a human approval gate, selections, deep research with brief
validation, five channel writers, deterministic QC, bounded revisions, a durable
workflow queue, manual input, automated discovery, visual production, Telegram
publishing, RBAC and telemetry.

What it lacks is **coherence and observability across the three content entry
paths**:

* Manual input, automated discovery and cycle management are three separate
  sidebar destinations with separate tables (`input_sources` vs. `TopicSource`
  vs. `SourceDiscoveryRun`).
* Search is DuckDuckGo-only; the mandated Tavily primary provider with a
  recorded fallback chain does not exist.
* Research has no shared source cache, no gap-analysis loop, and no explicit
  "cached vs. fresh" reporting.
* Tools are a loose collection of functions/MCP decorators with no unified
  registry, no capability metadata and no per-call execution log.
* The image workflow supports manual upload + provider generation, but provider
  configuration is partly env-only rather than fully Super-Admin managed.
* Navigation still says "انتشار تلگرام" and does not present one pipeline.

The refactor therefore has two goals:

1. **One pipeline, one UX** — a single Source Registry feeding one Cycle, with
   manual and automated sources indistinguishable downstream.
2. **Observable automation** — every external tool call is registered, logged
   and attributable to cycle/topic/agent/tool, and low-risk orchestration steps
   advance automatically while every human gate stays human.

---

## 2. Mandate → current state map

Legend: ✅ present & tested · 🟡 partial · ❌ missing · 🔒 intentionally out of scope

| # | Mandate requirement | Current state | Where | Phase |
|---|---|---|---|---|
| 1 | Inspect before changing; preserve working functionality | ✅ | this document | 0 |
| 2 | Detailed phased plan, updated as work proceeds | ✅ | this file | 0 |
| 3 | Unify cycle / discovery / manual entry into one UX | ✅ sidebar consolidated to `/cycles` + `/sources` (phase 1) | `sidebar.tsx` | 1 ✅ |
| 4 | Manual + discovery feed the same Source Registry/Cycle | ✅ registry FKs + find-or-create convergence | `cycle_sources.py`, `discovery.py` | 2 ✅ |
| 5 | Preserve human checkpoints (topic, selection, review, image, publish) | ✅ | `approvals.py`, `selections.py`, `content.py`, `visual.py`, `publishing.py` | all |
| 6 | Automate only low-risk orchestration | ✅ two opt-in transitions + audit, parallel generation | `services/automation.py`, `services/workflows.py`, `services/content.py` | 6 ✅ |
| 7 | Preserve persisted runtime settings exactly | ✅ 19 keys in `runtime_settings`, schema generated from `LIMIT_BOUNDS` | `runtime_settings.py` | 9 ✅ |
| 8 | No hard-coded counts; admin-editable | ✅ all 19 runtime keys via `PUT /writer-config/limits` (schema generated from `LIMIT_BOUNDS`, unknown keys 422) | `api/v1/writer_config.py`, `services/runtime_settings.py` | 9 |
| 9 | Tavily primary search (native API), DuckDuckGo fallback | ✅ | `providers/search/tavily.py`, `service.py` | 3 ✅ |
| 10 | Never call all providers automatically; record fallback reason | ✅ ordered chain, reason on each result | `providers/search/service.py` | 3 ✅ |
| 11 | Smart progressive research (shallow → cache → deep after approval → gap → supplementary → brief) | ✅ planner + gap loop + cache-first | `services/research_planner.py`, `services/research.py` | 5 ✅ |
| 12 | Unified tool registry/MCP with metadata | ✅ 9 ToolSpecs, MCP logged | `app/tools/registry.py`, `app/mcp/` | 4 ✅ |
| 13 | Structured tool-execution logging (no secrets) | ✅ `tool_executions` + redaction | `app/tools/executions.py` | 4 ✅ |
| 14 | Image workflow A: prompt + manual upload | ✅ + admin provenance UI | `services/visual.py`, `providers/images/` | 7 ✅ |
| 15 | Image workflow B: in-site AI generation, Super-Admin config | ✅ full provider CRUD + default + test + models in-site | `models/intelligence.py` (`ImageProviderConfig`), `/settings/image-providers/*`, `/admin` | 7 ✅ |
| 16 | Content types: Telegram post, Blog article, Reels script, YouTube script only | ✅ | `models/enums.py` (`ContentChannel`) | 8 |
| 17 | Rename "Telegram Publishing" → **Telegram & Blog Publishing Management** | ✅ «مدیریت انتشار تلگرام و بلاگ» | `sidebar.tsx`, `publishing/page.tsx` | 8 ✅ |
| 18 | Do not process screenshots/images as input | ✅ (not implemented) | — | 🔒 |
| 19 | Do not reintroduce Reddit | ✅ (absent) | — | 🔒 |
| 20 | Secrets server-side only | ✅ env-var-name pattern; phase-10 leak scan over every phase-6..9 read endpoint | `config.py`, `SecretStr`, `tests/test_phase10_hardening.py` | 10 ✅ |
| 21 | SSRF-safe fetching, upload/URL validation, RBAC | ✅ incl. the admin image-provider probe (SafeWebFetcher) + SVG/HTML upload rejections | `providers/fetch/safe_http.py`, `services/visual.py`, `tests/test_phase10_hardening.py` | 10 ✅ |
| 22 | External content is untrusted data, not instructions | ✅ system prompts from fixed files only; injected source text confined to delimited data sections; regression-tested | `writers/base/writer.py`, `prompts/`, `tests/test_phase10_hardening.py` | 10 ✅ |
| 23 | Run existing tests, add new ones, mock paid providers | ✅ **521** backend tests incl. a security regression suite; frontend verified by typecheck+build each phase (component tests deferred — UI patterns exercised via typed builds and route smoke checks) | `backend/tests/` | all |
| 24 | Never claim tests pass without running them | ✅ policy | — | all |

---

## 3. Current-state audit

### 3.1 Runtime & infrastructure

* Docker Compose: frontend `:3000`, backend `:8000`, PostgreSQL `:5433`.
* `AUTH_ENABLED=true`; RBAC roles: `super_admin`/`admin`/`editor`/`reviewer`
  (see `app/services/auth.py`, `api/deps.py`, `tests/test_phase2_rbac.py`).
* LLM: `openai_compatible` via `iranrouter.net`, model `openai/gpt-4o-mini`.
* Images: `openrouter_images` provider, `recraft/recraft-v4.1-flash-v2:free`.
* Embeddings: `local`.
* No Celery/Redis. Durable queue = `workflow_runs` + `app/worker.py`
  (`FOR UPDATE SKIP LOCKED`, heartbeat lease, bounded attempts).
* No CI pipeline. Verification is manual: `pytest`, `npm run typecheck`,
  `npm run build`.

### 3.2 Data model (relevant tables)

| Area | Tables |
|---|---|
| Catalog | `categories`, `keywords`, `courses` |
| Cycle | `discovery_cycles`, `topics`, `topic_sources`, `topic_clusters` |
| Sources | `input_sources`, `category_discovery_settings`, `rss_feeds`, `source_discovery_runs` |
| Research | `research_runs`, `research_sources`, `research_briefs` |
| Content | `prompt_templates`, `content_packages`, `content_items`, `quality_checks` |
| Editorial | selections, approvals, revisions, audit events (`models/editorial.py`, `models/intelligence.py`) |
| Visual | image briefs, prompts, assets, provider configs (`models/settings.py`) |
| Publishing | `publishing_policies`, `publishing_jobs`, `publishing_attempts`, `telegram_messages`, blog tables |
| Ops | `workflow_runs`, `llm_usage`, `runtime_settings`, users/permissions |

Key observations:

* `input_sources` is already the closest thing to a canonical source record:
  it has `source_type`, `input_method`, `priority`, `category_id`, canonical
  URL, dedupe key and normalized metadata. **It should become the registry.**
* `topic_sources` is a per-topic search-result snapshot (title/snippet/provider)
  with no FK to `input_sources`.
* `research_sources` is a per-run snapshot with extracted text; no reuse across
  runs and no link to `input_sources`.
* `workflow_runs` has `extra_metadata`, attempts and heartbeat — a good home for
  orchestration metadata, but **not** a tool-call log.

### 3.3 Runtime settings inventory (must be preserved)

`DEFAULT_LIMITS` in `app/services/runtime_settings.py` (16 keys):

```
discovery_target_ai, discovery_target_academic,
discovery_results_per_keyword, discovery_max_queries_per_category,
approval_target_ai, approval_target_academic,
reels_target_ai, reels_target_academic,
long_form_target_ai, long_form_target_academic,
discovery_target_default, approval_target_default,
reels_target_default, long_form_target_default,
discovery_processes, content_processes
```

* Stored in `runtime_settings(key, value JSONB)`, overlaid on code defaults.
* `PUT /api/v1/writer-config/limits` validates against `LIMIT_BOUNDS` but only
  exposes 12 keys. The four `*_target_default` keys are not API-updatable.
* `discovery_processes` / `content_processes` are currently **dead keys** —
  generation is sequential.

Rule: never delete, rename or reset these rows. New settings are additive.

### 3.4 API surface

21 routers under `/api/v1` (`api/v1/router.py`): categories, keywords, courses,
discovery, cycle_sources, monitoring, tools, workflows, inputs, source_discovery,
approvals, opportunities, visual, auth, admin, selections, research, content,
blog, publishing, writer_config. Plus `/mcp` (Streamable HTTP).

Relevant seams:

* `POST /cycles/{id}/sources` — attach manual/automated source to a cycle.
* `POST /cycles/{id}/workflows/{type}` — start a workflow.
* `GET /cycles/{id}/trace`, `GET /tools/health`.
* `POST /visual/briefs`, `/visual/prompts`, `/visual/generate`, asset upload.
* `POST /publishing/jobs`, `/publishing/jobs/{id}/retry`, blog studio routes.

### 3.5 Services & workflow execution

* `services/workflows.py` — `execute_{discovery,research,content_generation,quality_check}_workflow`;
  `auto_advance_after_approval` currently only starts research.
* `services/dispatch.py` — `background` vs `worker` execution mode.
* `worker.py` — durable claim/heartbeat/recover loop, publishing tick.
* `services/pipeline_trace.py` — **derived, read-only** 4-stage trace from
  persisted rows (no event store, no external calls).
* `services/tool_health.py` — 7 tools (youtube, duckduckgo, rss, mcp,
  embeddings, llm, telegram/image variants depending on config).
* `services/cancellation.py` — cooperative cancel via workflow row.
* `mcp/server.py` + `mcp/tools/inputs.py` — 6 MCP tools: `search_web`,
  `search_youtube`, `lookup_youtube`, `fetch_rss`, `add_input_source`,
  plus `resolve_category` helper. No Tavily, no registry, no per-call log.

### 3.6 Frontend

* Sidebar groups: نمای کلی / چرخه محتوا (`/cycles`, `/inputs`, `/discovery`) /
  میز کار دسته‌ها / مدیریت داده / تنظیمات / بلاگ / انتشار (`/publishing`).
* Cycle tabs (`cycle-tabs.tsx`): discovery, monitoring, topics, approvals,
  selections/reels, selections/long-form, research, content, quality.
* Client is a generic path-string wrapper (`lib/api.ts`); endpoints are
  scattered across pages.
* Zero frontend tests; verification = `npm run typecheck` + `npm run build`.

### 3.7 Search

* `providers/search/base.py`: `SearchResult(title, url, snippet, provider, metadata)`.
* Factory returns a `SearchService` chain: **Tavily primary, DuckDuckGo
  fallback** (Phase 3). With no `TAVILY_API_KEY` the chain degrades to
  DuckDuckGo-only, exactly as before.
* The key lives in the gitignored root `.env` (`TAVILY_API_KEY`); it is a
  `SecretStr`, never logged, never returned by an endpoint (only
  `tavily_configured` is exposed).

### 3.8 Research

* `services/research.py` builds candidates from: topic discovery sources →
  category RSS → YouTube search → web search.
* Fetches/extracts per run (`SafeWebFetcher` + `TrafilaturaExtractor`).
* Brief validation: `< research_min_independent_sources` (default 3) ⇒
  `validation_status = needs_review`.
* Reuse is only "skip if a brief already exists". No cross-run source cache,
  no gap analysis, no supplementary query loop, no cached-vs-fresh metric.

### 3.9 Discovery

* `services/discovery.py`: query variants → search → normalize/dedupe → persist
  `Topic` + `TopicSource` (title/snippet only) → deterministic scoring
  (`services/topic_processing.py`) → clustering after the run.
* Enrichment is optional and bounded (`web_discovery_enrich_limit`).
* No source-cache reuse across cycles.

### 3.10 Content & quality

* `services/content.py` derives tasks **only** from persisted editorial state:
  approved topic → 1 Telegram item; submitted Reels selection → 1 Reels script;
  submitted long-form selection → Blog + YouTube items.
* Generation is sequential; `content_processes` is unused.
* `services/quality.py` is deterministic (no LLM), 4 dimensions, human keeps
  final authority. `services/revision.py` is bounded by `content_max_revisions`.

### 3.11 Images

* Workflow A (manual upload) is implemented with size/type validation.
* Workflow B (AI generation) exists via provider adapters; there is an
  `image_provider_configs` table and an env fallback. Super-Admin UI for
  providers/models/credentials is partial.
* Prompt approval is an explicit human gate.

### 3.12 Publishing

* Telegram: policies per category×channel, durable outbox, idempotent jobs,
  attempts, message records, final-approval gate, auto-publish opt-in.
* Blog: public blog + studio (`/blog`, `/blog/studio`).
* No unified "Telegram & Blog Publishing Management" surface.

### 3.13 Security

* Secrets via `SecretStr`/env; never returned by API.
* `SafeWebFetcher` blocks private IPs, enforces ports/content types/redirects
  (`tests/test_ssrf.py`, `tests/test_safe_fetch_headers.py`).
* Upload validation for PDFs/images; RBAC on mutations.
* Prompts wrap external text as data, but there is no explicit
  "ignore instructions in sources" regression test.

### 3.14 Tests

* 40 backend test modules, ~11k lines, fake search/fetch/extractor + mock LLM
  fixtures (`tests/conftest.py`), `rbac_client`.
* No frontend test runner.
* Baseline test command (Phase 0 records the real result):

```bash
cd backend && DATABASE_URL=postgresql+psycopg://cafetadris:change-me@127.0.0.1:5433/cafetadris_test \
  .venv/bin/pytest -q
```

---

## 4. Gap analysis

### G1 — Three entry paths, three truths

Manual input writes `input_sources`; discovery writes `TopicSource`; automated
runs write `SourceDiscoveryRun`. A source found manually and the same URL found
by Tavily are not the same row, so caching, dedupe and provenance are weak.

**Fix:** one `source_registry` concept (implemented by extending
`input_sources`, not replacing it), with link tables from `topic_sources` and
`research_sources` to the registry row.

### G2 — No provider strategy

One search provider, no fallback, no recorded reason, no budget awareness.

**Fix:** `SearchService` with an ordered chain (`tavily` → `duckduckgo`),
per-call `provider`, `fallback_reason`, `latency_ms`, `credits` metadata.

### G3 — Research restarts from zero every time

Every run re-searches and re-fetches even when the same URL was extracted a day
ago for another topic.

**Fix:** source cache keyed by canonical URL with TTL + extraction reuse; a
`ResearchPlan` that decides shallow vs. deep, and a gap-analysis step that
issues **bounded** supplementary queries only when the brief is short of the
configured evidence targets.

### G4 — Tools are not a system

No registry means no capability discovery, no consistent metadata, no
attribution, no per-call cost/latency view, and MCP/UI drift risk.

**Fix:** `ToolRegistry` + `tool_executions` log + MCP exposure generated from the
registry.

### G5 — Orchestration stops at research

After topic approval only research auto-starts; selections/content/QC are
manual triggers. Low-risk transitions (e.g. "selection submitted → generate",
"generation done → QC") should be automated when policy allows, while every
human gate remains.

**Fix:** explicit `AutomationPolicy` evaluated by the worker, defaulting to the
current safe behaviour, admin-editable.

### G6 — Settings and UI drift

16 settings, 12 editable; cycle tabs expose internal stages rather than the
user's mental model; publishing label is stale.

**Fix:** expose all settings (additive, no resets), regroup tabs into
Input → Discover → Curate → Research → Produce → Review → Publish, rename the
publishing surface.

### G7 — Image provider administration incomplete

Credentials/models should be manageable by Super-Admin in-site without code
changes, with server-side-only secrets.

**Fix:** complete provider CRUD + model list + "test connection" + per-project
default, storing only env-var *names* for keys.

---

## 5. Target architecture

### 5.1 One pipeline, explicit gates

```
┌──────────────────────────── Source Registry (input_sources) ────────────────────────────┐
│  manual (URL / YouTube / text / PDF)      automated (Tavily / DDG / RSS / YouTube)      │
│  priority 1                               priority 2, provenance + provider metadata    │
└───────────────────────────────────────────┬─────────────────────────────────────────────┘
                                            │ attach to cycle
                                   ┌────────▼────────┐
                                   │  Discovery      │  shallow, cached, cheap
                                   │  (topics)       │
                                   └────────┬────────┘
                                            │  scoring + clustering
                                   ┌────────▼────────┐
                                   │  Human gate 1   │  topic approval (unchanged)
                                   └────────┬────────┘
                                            │
                                   ┌────────▼────────┐
                                   │  Deep research  │  cache → gaps → supplementary
                                   │  + Brief        │  validation (needs_review)
                                   └────────┬────────┘
                                            │
                                   ┌────────▼────────┐
                                   │  Human gate 2   │  selections (reels / long-form)
                                   └────────┬────────┘
                                            │
                                   ┌────────▼────────┐
                                   │  Generation     │  Telegram / Blog / Reels / YouTube
                                   │  + QC + revise  │
                                   └────────┬────────┘
                                            │
                                   ┌────────▼────────┐
                                   │  Human gate 3   │  content review + image review
                                   └────────┬────────┘
                                            │
                                   ┌────────▼────────┐
                                   │  Publishing     │  Telegram & Blog, final approval
                                   └─────────────────┘
```

Automation is allowed **inside** a stage (search, fetch, extract, draft, QC) and
**between** stages only when an admin policy says so; the gates above are never
auto-approved.

### 5.2 Unified source registry

Keep `input_sources` as the physical table to avoid a risky migration. Add:

* `source_registry_links` (or nullable `input_source_id` FKs on
  `topic_sources` / `research_sources`) so every derived source points back.
* `source_cache_entries` for extraction reuse:
  `canonical_url` (unique), `content_hash`, `extracted_text`, `title`,
  `fetched_at`, `expires_at`, `http_status`, `provider`, `error`.
* Canonicalization helper shared by manual input, discovery, research and the
  registry (currently duplicated logic).

### 5.3 Tool registry & execution log

* `ToolRegistry` in `app/tools/registry.py`: one descriptor per tool with
  `name`, `label`, `category`, `provider`, `capabilities`, `input_schema`,
  `output_schema`, `cost_model`, `requires_config`, `mcp_exposed`.
* Existing tools are wrapped, not rewritten. MCP decorators read the registry.
* `tool_executions` table: `id`, `workflow_run_id`, `discovery_cycle_id`,
  `topic_id`, `agent`, `tool_name`, `provider`, `status`, `started_at`,
  `duration_ms`, `retry_count`, `input_summary` (redacted), `output_summary`,
  `error_code`, `usage` JSONB (credits/tokens/bytes).
* A single `execute_tool()` wrapper writes the row; secrets and raw payloads
  are never stored — only bounded summaries.

### 5.4 Search strategy

* `TavilySearchProvider` (native REST: `POST /search`, optionally `/extract`
  and `/research` where justified).
* `SearchService` resolves an ordered chain from settings:
  `search_primary_provider=tavily`, `search_fallback_provider=duckduckgo`,
  `search_provider_strategy=primary_then_fallback|primary_only`.
* Never fan out to all providers. One provider per attempt; fallback only on
  classified failures (timeout, 429/432/433/434, auth/config, empty results).
* Every result carries `provider` + `metadata.fallback_reason`.
* Budget guards: `search_max_credits_per_run` (runtime setting, additive),
  request delay, per-run query caps already present.

### 5.5 Progressive research

New `ResearchPlanner` with four explicit steps:

1. **Shallow discovery** — reuse topic sources + registry cache; no fetch unless
   a cache miss and the candidate is high-value.
2. **Cache hit pass** — assemble evidence from `source_cache_entries`; report
   `cached_sources` vs `fresh_sources`.
3. **Gap analysis** — compare evidence against brief requirements
   (independent domains, key facts, statistics, audience questions).
4. **Targeted supplementary search** — bounded queries derived from gaps only,
   with a hard cap and a recorded reason per query.

The brief gains `research_metadata`: `mode` (shallow/deep), `cached_sources`,
`fresh_sources`, `gap_queries`, `supplementary_rounds`, `validation_status`.

### 5.6 Content generation & publishing

* Content types remain exactly four channels: Telegram post, Blog article,
  Reels script, YouTube script.
* `content_processes` becomes real: bounded parallelism in the worker
  (thread pool sized by the setting), preserving per-item isolation and LLM
  usage attribution.
* Publishing surface renamed and unified: one page listing Telegram and Blog
  jobs, policies, attempts and final-approval state.

### 5.7 Images

* Workflow A: prompt + manual upload (already present) — keep, add a single
  review queue.
* Workflow B: in-site generation with Super-Admin-managed provider/model/
  credential references; key stored as env-var name, resolved at call time.
* Both workflows converge on the same asset review gate and provenance record.

---

## 6. Data model changes & migrations

All migrations are additive; no destructive column drops in the refactor.

| Migration | Tables / columns | Phase |
|---|---|---|
| `…_source_registry_links` | `topic_sources.input_source_id` (nullable FK), `research_sources.input_source_id` (nullable FK), indexes | 2 |
| `…_source_cache` | `source_cache_entries` (canonical_url unique, extracted_text, fetched_at, expires_at, metadata) | 2 |
| `…_tool_executions` | `tool_executions` + indexes on `(discovery_cycle_id, created_at)`, `(workflow_run_id)`, `(tool_name, status)` | 4 |
| `…_research_metadata` | `research_briefs`/`research_runs` metadata is JSONB already → no DDL; document schema | 5 |
| `…_automation_policies` | `automation_policies` (scope, from_stage, to_stage, enabled, conditions JSONB) | 6 |
| `…_image_provider_admin` | extend `image_provider_configs` if fields are missing (model list, is_default, last_tested_at) | 7 |
| `…_search_settings` | optional `runtime_settings` seed rows only (no schema change) | 3 |

Guidelines:

* `down_revision` chains from the current head `a7b8c9d0e1f2`; one migration per
  phase so a failed phase can be reverted independently.
* Use `JSONB` for provider metadata and summaries to avoid churn.
* Never store secrets, raw HTML or full extracted text in `tool_executions`.

---

## 7. API changes

Additive endpoints (existing ones keep working):

| Method | Path | Purpose | Phase |
|---|---|---|---|
| GET | `/api/v1/sources` | Unified registry listing with filters (method, provider, category, status) | 2 |
| POST | `/api/v1/sources` | Create manual source (delegates to existing input contract) | 2 |
| POST | `/api/v1/cycles/{id}/sources/attach` | Attach existing registry rows to a cycle | 2 |
| GET | `/api/v1/cycles/{id}/sources` | Cycle view over the registry (manual + automated) | 2 |
| GET | `/api/v1/tools` | Registry descriptors + capabilities | 4 |
| GET | `/api/v1/tools/executions` | Filterable execution log | 4 |
| GET | `/api/v1/cycles/{id}/research/plan` | Shallow plan + cache stats | 5 |
| POST | `/api/v1/cycles/{id}/research/gaps` | Run gap analysis and supplementary search | 5 |
| GET/PUT | `/api/v1/automation-policies` | Admin automation policy | 6 |
| GET/POST/PUT/DELETE | `/api/v1/admin/image-providers` | Super-Admin provider CRUD | 7 |
| POST | `/api/v1/admin/image-providers/{id}/test` | Connection test (no secret echoed) | 7 |
| GET | `/api/v1/publishing/overview` | Telegram + Blog unified view | 8 |

Contract rules:

* All new mutation endpoints use the existing RBAC dependencies.
* Errors use the existing `BusinessRuleError`/`ConflictError`/`NotFoundError`
  mapping.
* Secrets are write-only: responses return `configured: true/false` and the
  env-var *name*, never the value.
* Pagination follows the existing repository conventions.

---

## 8. Workflow / job changes

* Extend `WorkflowType` only if a stage cannot be expressed by the existing
  four types. Prefer reusing `research` and `content_generation`.
* `dispatch.py` keeps `background` and `worker`; new stages must work in both.
* `auto_advance_after_approval` becomes policy-driven:
  * default (no policy row) = today's behaviour (research only);
  * optional: after selections submitted → enqueue content generation;
  * optional: after generation → enqueue QC.
  * Never auto-approve topics, content, images or publishing.
* Parallel generation: bounded executor inside `execute_content_generation_workflow`,
  size = `content_processes`, with per-item failure isolation and aggregated
  `WorkflowRun` status (`completed` / `partial` / `failed`).
* Cancellation checks stay between iterations (`ensure_not_cancelled`).
* Every stage writes a `tool_executions` row for each external call, linked to
  the workflow run.

---

## 9. Frontend / UX plan

### 9.1 Navigation

* Replace the three separate "چرخه محتوا" links with one entry:
  **چرخه محتوا** → `/cycles`, plus a **منابع** entry → `/sources`.
* `/inputs` and `/discovery` remain reachable as filtered views of the unified
  sources page (redirect or deep-link, do not delete routes in one step).
* Rename publishing: **مدیریت انتشار تلگرام و بلاگ** → `/publishing`.
* Keep the existing design system (`globals.css`), RTL, Vazirmatn, accessible
  focus states; no new UI dependency.

### 9.2 Cycle tabs (grouped, not flattened)

| Group | Tabs |
|---|---|
| ورودی و کشف | منابع، کشف، پایش |
| گزینش | موضوعات، تأیید موضوعات، انتخاب ریلز، انتخاب بلندمدت |
| تولید | پژوهش، بسته‌های محتوا، کنترل کیفیت |
| انتشار | وضعیت انتشار (link to `/publishing?cycle=…`) |

Implementation: `cycle-tabs.tsx` renders grouped labels with the same routes, so
bookmarks and tests keep working.

### 9.3 Sources page

* One table with source type, method (manual/automated), provider, category,
  priority, status, linked cycles.
* Manual add form (URL / YouTube / text / PDF) reuses the existing input API.
* Discovery runs shown as a filter, not a separate universe.
* Clear "used in N cycles / N topics" provenance.

### 9.4 Admin settings

* Expose all 16 runtime settings (including `*_target_default`), grouped by
  stage, with bounds from `LIMIT_BOUNDS`.
* Additive search settings exposed read-only (primary/fallback/strategy/
  credit cap + key status) — done in Phase 3 via `GET /writer-config`.
* Admin dashboard tab «ابزارها» (Phase 4): tool registry table with
  configured-status, plus the filterable/paged execution log.
* Image providers section for Super-Admin (CRUD + test + default).

### 9.5 Verification

* `npm run typecheck` and `npm run build` after each frontend phase.
* Add a minimal component test harness only if a later phase needs it; do not
  block the refactor on introducing a test framework.

---

## 10. Security & privacy

* **Secrets:** all provider keys via `SecretStr`/env. New `TAVILY_API_KEY` goes
  in `.env` (gitignored) and `.env.example` (empty placeholder). Never log,
  never return, never store in DB (store env-var name only).
* **SSRF:** every new fetch path (Tavily extract, cache refresh, supplementary
  research) must go through `SafeWebFetcher`; add regression tests for
  redirect-to-private-IP and DNS rebinding cases.
* **Uploads:** keep size/type/page validation; add explicit rejection tests for
  SVG/HTML disguised as images.
* **RBAC:** registry attach, automation policy, image provider and publishing
  endpoints require admin/super-admin; editors get read + scoped writes.
* **Prompt injection:** external content stays inside delimited data blocks;
  add a test asserting source text containing instructions does not change the
  writer's system instructions. Treat all fetched text as data.
* **Audit:** human decisions already write audit events; new automation
  decisions write an audit event with `actor="system"` and the policy id.
* **No screenshots/images as pipeline input**, no Reddit integration.

---

## 11. Testing strategy

* Backend: pytest with existing fixtures; mock Tavily/DDG/LLM/images — **no
  real paid API calls** in ordinary tests.
* New test modules per phase (names indicative):
  * `test_source_registry.py` — dedupe, manual+auto convergence, provenance.
  * `test_source_cache.py` — TTL, reuse, cache-hit reporting.
  * `test_tavily_provider.py` — request shape, normalization, error codes,
    fallback reason, no secret leakage.
  * `test_search_fallback.py` — chain order, no fan-out, recorded reason.
  * `test_tool_registry.py` — descriptors, MCP parity, execution log fields.
  * `test_progressive_research.py` — shallow/deep, gap loop bounds, metadata.
  * `test_automation_policies.py` — gates never auto-approved.
  * `test_parallel_content.py` — bounded parallelism, partial failure status.
  * `test_image_provider_admin.py` — CRUD, secret never returned, RBAC.
  * `test_publishing_overview.py` — unified Telegram+Blog listing.
* Regression: run the full backend suite before and after each phase.
* Frontend: `typecheck` + `build` every phase; add route-level smoke checks
  where cheap.
* Record exact commands and results in §16. Never claim green without output.

---

## 12. Phased implementation plan

Each phase is small enough to review and revert independently. Order is
mandatory because later phases depend on earlier seams.

---

### Phase 0 — Baseline & safety net

**Goal:** prove the current system is green and create the seams (env, docs,
test baseline) without changing behaviour.

**Backend**
* No production code changes.
* Record the baseline test result.
* Add `TAVILY_API_KEY` to `.env.example` as an empty placeholder (no value).
  Do **not** activate Tavily yet.

**Frontend**
* No changes.

**DB/migrations**
* None.

**Acceptance**
* Full backend suite result recorded in §16.
* `git status` clean apart from this document and `.env.example`.

**Tests**
* Full backend suite (command in §3.14).

**Dependencies:** none.
**Risks:** Docker DB not running; document the exact failure instead of guessing.

---

### Phase 1 — Unified navigation & cycle UX shell

**Goal:** one visible pipeline; no backend behaviour change.

**Backend**
* None (optional: add `GET /sources` stub only if Phase 2 slips).

**Frontend**
* `components/sidebar.tsx`: replace the three cycle links with
  **چرخه محتوا** (`/cycles`) and **منابع** (`/sources`); rename publishing to
  **مدیریت انتشار تلگرام و بلاگ**.
* `components/cycle-tabs.tsx`: render grouped stage labels over the existing
  routes (ورودی و کشف / گزینش / تولید / انتشار).
* Add `/sources` page shell that links to `/inputs` and `/discovery` until
  Phase 2 replaces them with the unified table.
* Keep all existing routes reachable; no redirects that break bookmarks.

**DB/migrations**
* None.

**Acceptance**
* Sidebar has a single content-cycle entry and the renamed publishing entry.
* Every previous cycle route still renders.
* `npm run typecheck` passes.

**Tests**
* `npm run typecheck`; manual route smoke via build.
* Backend suite unchanged (run once).

**Dependencies:** Phase 0.
**Risks:** deep links to `/inputs` and `/discovery` must keep working — verify.

---

### Phase 2 — Unified Source Registry

**Goal:** manual and automated sources become one record with provenance.

**Backend**
* Reuse the existing dependency-free identity helpers in `app/shared/urls.py`
  (`normalize_url`, `canonical_dedupe_key`, `priority_for`) across manual input,
  discovery, cycle tools and research. No duplicate module is created.
* Add `input_source_id` nullable FKs on `topic_sources` and `research_sources`.
* Add `source_cache_entries` model + repository.
* `CycleSourceService` and discovery write/attach registry rows instead of
  creating parallel truths; keep backwards-compatible responses.
* New `GET /sources`, `POST /sources`, `POST /cycles/{id}/sources/attach`,
  `GET /cycles/{id}/sources`.
* Dedupe on canonical URL + content hash; manual priority 1 stays.

**Frontend**
* `/sources` registry table with filters (type, method, status, category,
  cycle, search), quick URL/YouTube add (reusing `/inputs/*`), and detail links.
* `/inputs` keeps the full manual forms (text/PDF/batch) and `/discovery`
  keeps run/schedule/RSS management; both stay reachable from `/sources`
  instead of being redirected, so no existing workflow is lost.

**DB/migrations**
* `…_source_registry_links` + `…_source_cache`.

**Acceptance**
* A URL added manually and the same URL found by discovery resolve to one
  registry row linked to both.
* Existing cycle discovery tests still pass.
* Registry provenance visible in the API response.

**Tests**
* New `test_source_registry.py`, `test_source_cache.py`.
* Existing `test_input_contract.py`, `test_cycle_inputs_e2e.py`,
  `test_discovery_*.py` green.

**Dependencies:** Phase 1 (UI target), Phase 0.
**Risks:** dedupe regressions; mitigate with dual-write and backfill migration
that links existing rows without deleting anything.

---

### Phase 3 — Tavily primary + DuckDuckGo fallback

**Goal:** mandated search strategy with recorded reasons and budget guards.

**Backend**
* `providers/search/tavily.py` (native REST, bearer auth, timeouts, error
  classification, normalization to `SearchResult`).
* `providers/search/service.py`: ordered chain, `primary_then_fallback`
  strategy, no fan-out, `fallback_reason`, latency/credits metadata.
* Config: `tavily_api_key: SecretStr | None`, `tavily_base_url`,
  `tavily_timeout_seconds`, `search_primary_provider`, `search_fallback_provider`,
  `search_provider_strategy`, `search_max_credits_per_run`.
* Extend `discovery_provider` typing without breaking existing values.
* Record provider/fallback on `TopicSource.metadata` and workflow metadata.
* `tool_health.py`: add Tavily, keep DuckDuckGo.

**Frontend**
* Settings page: search provider section (primary/fallback/strategy/credit cap),
  read-only key status (`configured`).
* Monitoring: show provider used + fallback count per run.

**DB/migrations**
* Optional seed rows in `runtime_settings` only.

**Acceptance**
* With Tavily configured, a discovery run uses Tavily; on a simulated 429 it
  falls back to DuckDuckGo exactly once and records the reason.
* With Tavily unconfigured, behaviour is unchanged (DuckDuckGo).
* No key appears in logs, API responses or traces.

**Tests**
* New `test_tavily_provider.py`, `test_search_fallback.py` (mocked HTTP).
* Existing discovery tests green.

**Dependencies:** Phase 2 (provenance), Phase 0.
**Risks:** paid credits. Mock in tests; cap credits per run; document cost.

---

### Phase 4 — Unified tool registry + execution logging

**Goal:** every external call is discoverable and attributable.

**Backend**
* `app/tools/registry.py` descriptors + `execute_tool()` wrapper.
* Wrap existing tools (search, youtube, rss, fetch, extract, llm, images,
  telegram) without changing their internals.
* `tool_executions` model/repository/service; bounded redacted summaries.
* MCP server generates tools from the registry; keep existing tool names stable.
* `GET /tools` (descriptors) and `GET /tools/executions` (filters).

**Frontend**
* Monitoring: per-workflow tool timeline (tool, provider, duration, retries,
  status, credits).
* Admin: registry view with capability/config status.

**DB/migrations**
* `…_tool_executions`.

**Acceptance**
* A discovery + research run produces one execution row per external call with
  cycle/topic/workflow attribution.
* MCP and UI call the same implementation; names unchanged.
* No secret or raw payload stored.

**Tests**
* New `test_tool_registry.py`.
* Existing `test_cancellation_trace_health.py`, MCP smoke tests green.

**Dependencies:** Phase 3 (search tool), Phase 2.
**Risks:** write amplification. Keep summaries bounded and writes batched per
call, not per token.

---

### Phase 5 — Smart progressive research

**Goal:** shallow → cache → deep-after-approval → gap → supplementary → brief.

**Backend**
* `ResearchPlanner`: shallow plan from topic sources + registry cache.
* Cache-first evidence assembly; report `cached_sources` / `fresh_sources`.
* Gap analysis against brief requirements; bounded supplementary queries with
  recorded reasons and hard caps.
* Persist `research_metadata` on run/brief; keep `validation_status` semantics.
* `GET /cycles/{id}/research/plan`, `POST /cycles/{id}/research/gaps`.
* Ensure deep research only runs for approved topics (existing gate) and never
  auto-approves a brief that fails validation.

**Frontend**
* Research tab: plan preview, cache-hit badge, gap queries, supplementary rounds,
  validation status.
* Clear "why this query" explanation per supplementary search.

**DB/migrations**
* None required (JSONB metadata); document the schema.

**Acceptance**
* Second research run for a similar topic reuses cached extractions and reports
  them.
* A deliberately thin brief triggers at most the configured supplementary
  rounds, then `needs_review`.
* No unbounded loop.

**Tests**
* New `test_progressive_research.py`.
* Existing `test_phase1_research_*.py` green.

**Dependencies:** Phases 2, 3, 4.
**Risks:** cache staleness. TTL + content hash + explicit `fetched_at` in brief.

---

### Phase 6 — Policy-driven orchestration & parallel generation

**Goal:** automate low-risk transitions; make `*_processes` real; keep gates.

**Backend**
* `automation_policies` model + `GET/PUT /automation-policies`.
* Default = current behaviour; optional transitions: selections→generation,
  generation→QC. Gates never auto-approved.
* Bounded parallel content generation sized by `content_processes`, with
  per-item isolation and aggregated status.
* Audit event per automatic transition (`actor="system"`).

**Frontend**
* Admin automation policy editor with explicit "human gates are never
  automated" copy.
* Content tab: parallel progress and per-item status.

**DB/migrations**
* `…_automation_policies`.

**Acceptance**
* With no policy rows, behaviour is identical to baseline.
* Enabling selections→generation enqueues one workflow and still requires human
  content review.
* Parallel generation respects the configured bound and reports partial
  failures.

**Tests**
* New `test_automation_policies.py`, `test_parallel_content.py`.
* Existing `test_content_generation.py`, `test_phase1_worker.py` green.

**Dependencies:** Phase 4 (attribution), Phase 5.
**Risks:** concurrency bugs. Start with a small bound, deterministic tests with
fake LLM, and per-item transactions.

---

### Phase 7 — Image workflow A + B administration

**Goal:** both image paths converge on one review gate; Super-Admin manages
providers in-site.

**Backend**
* Complete `image_provider_configs` admin CRUD + model list + test connection.
* Keys stored as env-var names only; resolve at call time.
* Per-project default provider/model; fallback to env.
* Unified asset provenance (workflow A manual upload vs workflow B generated).

**Frontend**
* Admin → image providers (list/create/edit/test/default), secret status only.
* Visual review queue covering uploaded and generated assets.
* Prompt approval remains a human gate.

**DB/migrations**
* Extend `image_provider_configs` if needed (`is_default`, `models`, `last_tested_at`).

**Acceptance**
* Super-Admin can add a provider, set a default and generate an image without a
  code change.
* API never returns the key; uploads still validated.
* Manual upload and generation both appear in one review queue.

**Tests**
* New `test_image_provider_admin.py`.
* Existing `test_phase1_visual.py` green.

**Dependencies:** Phase 4 (tool logging).
**Risks:** provider drift; keep adapters thin and test with mocked HTTP.

---

### Phase 8 — Content types & publishing consolidation

**Goal:** four content types, one publishing surface, correct naming.

**Backend**
* Verify/limit channels to Telegram, Blog, Reels, YouTube (no new channels).
* `GET /publishing/overview` aggregating Telegram + Blog jobs, policies,
  attempts, final-approval state.
* No change to the final-approval gate or idempotency.

**Frontend**
* Rename nav to **مدیریت انتشار تلگرام و بلاگ**.
* `/publishing` shows both channels with filters and per-job detail.
* Blog studio links stay intact.

**DB/migrations**
* None (read model over existing tables).

**Acceptance**
* Only four content types are producible.
* Publishing page lists Telegram and Blog jobs in one place.
* Existing Telegram/blog tests green.

**Tests**
* New `test_publishing_overview.py`.
* Existing `test_phase6_telegram.py`, `test_phase5_blog.py` green.

**Dependencies:** Phases 6, 7.
**Risks:** label-only changes can hide permission gaps — verify RBAC on the
overview endpoint.

---

### Phase 9 — Settings completeness & observability polish

**Goal:** every runtime setting is admin-editable; traces show tool-level detail.

**Backend**
* Expose all 16 settings via `PUT /writer-config/limits` (add the four
  `*_target_default` keys; do not reset existing rows).
* Additive search/automation/cache settings with bounds.
* Extend `pipeline_trace.py` with tool-execution entries (read-only, derived).
* Dashboard metrics: cache hit rate, fallback rate, tool error rate, cost.

**Frontend**
* Settings page grouped by stage; all settings editable.
* Monitoring: tool timeline + cost/credits summary.
* Dashboard: pipeline health cards.

**DB/migrations**
* None (reads existing tables/settings).

**Acceptance**
* All 16 original keys round-trip through the API and persist.
* Trace shows tool calls with durations and providers.
* No setting is reset by the change.

**Tests**
* Extend `test_phase1_runtime_targets.py`, `test_cancellation_trace_health.py`.
* Full suite green.

**Dependencies:** Phases 3–8.
**Risks:** settings contract drift; add a test enumerating `DEFAULT_LIMITS`.

---

### Phase 10 — Hardening, docs, full verification

**Goal:** security regression coverage, documentation, and a clean full run.

**Backend**
* Prompt-injection regression test (source text cannot alter instructions).
* SSRF tests for new fetch paths.
* Upload rejection tests (SVG/HTML disguised as image).
* Secret-leak tests for every new provider/admin endpoint.

**Frontend**
* Accessibility pass on new pages (labels, focus, keyboard, contrast).
* `typecheck` + `build`.

**Docs**
* Update `docs/SPEC.md`, `docs/PROJECT_STATUS.md`, this plan's §16.
* Document new env vars, migrations, runbook steps.

**Acceptance**
* Full backend suite green with output recorded.
* Frontend typecheck/build green.
* No secret in repo; `.env.example` complete.
* All mandate items in §2 either ✅ or explicitly deferred with a reason.

**Tests**
* Full backend suite + new security tests.

**Dependencies:** all prior phases.
**Risks:** scope creep; freeze features and only fix defects in this phase.

---

## 13. Risks & mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Registry dual-write diverges | Data inconsistency | Additive FKs + backfill; keep old reads until parity tests pass |
| Tavily credits burned by tests | Cost | Mock HTTP; cap `search_max_credits_per_run`; no live calls in CI |
| Fallback masks systemic failure | Silent degradation | Record `fallback_reason`; surface fallback rate in monitoring |
| Research cache serves stale facts | Quality | TTL + content hash + `fetched_at` in brief; reviewer sees cache age |
| Parallel generation races | Corrupt items | Per-item transactions, bounded pool, aggregated status |
| Automation over-reaches | Bypassed human gate | Policy defaults to today's behaviour; explicit gate tests |
| Migration ordering mistakes | Deploy failure | One migration per phase, chained from `a7b8c9d0e1f2` |
| Frontend regressions without tests | Broken UX | Typecheck/build every phase; route smoke checks |
| Secret leakage in logs | Security | Redacted summaries; secret-leak tests; `SecretStr` everywhere |

---

## 14. Non-goals / explicit exclusions

* No screenshot/image ingestion into discovery or research.
* No Reddit integration.
* No new content channels beyond Telegram, Blog, Reels, YouTube.
* No replacement of the durable DB queue with Celery/Redis.
* No destructive schema rewrite of `input_sources`/`topics`.
* No auto-approval of topics, selections, content, images or publishing.
* No frontend framework or UI dependency added.

---

## 15. Open decisions (resolve only if they block a phase)

1. **Search credit cap default** — proposed `search_max_credits_per_run = 20`
   (runtime setting, admin-editable). Confirm before Phase 3 if cost matters.
2. **Cache TTL default** — resolved in Phase 2: `SOURCE_CACHE_TTL_DAYS=30`
   (env, additive) for extracted text; snippets are not cached separately.
3. **Automation default** — proposed "off" (identical to baseline) with an
   admin opt-in. Confirm before Phase 6.
4. **Parallel generation default** — keep `content_processes = 2` (existing
   persisted value) and honour it. No change unless requested.

---

## 16. Progress log

> Update this table after every phase. Record the exact commands run and the
> real result. Do not mark `DONE` without evidence.

| Phase | Status | Date | Evidence / notes |
|---|---|---|---|
| 0 — Baseline & safety net | DONE | 2026-11-25 | Plan created; `TAVILY_API_KEY` placeholder added to `.env.example`; full suite **413 passed** (201s) |
| 1 — Unified navigation & cycle UX shell | DONE | 2026-11-25 | Sidebar consolidated (`/cycles`, `/sources`), publishing renamed, grouped cycle tabs, `/sources` shell; `typecheck` + `build` green |
| 2 — Unified Source Registry | DONE | 2026-11-25 | Registry FKs + extraction cache, find-or-create convergence, `/sources` API/page; **419 passed**; `typecheck`+`build` green |
| 3 — Tavily primary + DDG fallback | DONE | 2026-11-25 | `SearchService` chain (no fan-out), Tavily provider + budget, fallback metadata, tool health, settings UI; **446 passed**; live stack verified |
| 4 — Tool registry + execution logging | DONE | 2026-11-25 | `app/tools/*` registry+logger, `tool_executions` migration `c8d9e0f1a2b3`, `GET /tools` + `/tools/executions`, monitoring `tools` block, admin "ابزارها" tab, ToolTimeline; **455 passed**; ruff clean; `typecheck`+`build` green |
| 5 — Smart progressive research | DONE | 2026-11-25 | `ResearchPlanner` + gap analysis + bounded supplementary round (runtime-capped, reason-recorded), cache/fresh counters, plan & gaps endpoints, research-tab plan/gaps UI; **468 passed**; typecheck+build green |
| 6 — Policy orchestration + parallel generation | DONE | 2026-11-26 | `automation_policies` (migration `d9e0f1a2b3c4`), `GET/PUT /automation-policies`, auto-advance selections→generation (readiness-gated), auto-QC after generation, parallel generation sized by `content_processes` with per-item isolation; **484 passed** in 231s; ruff clean; typecheck+build green; live stack verified (GET/PUT 200, plan/gaps 200, migration applied) |
| 7 — Image workflow A + B admin | DONE | 2026-11-26 | `image_provider_configs` + `is_default`/`models`/`last_tested_at` (migration `e0f1a2b3c4d5`), admin CRUD + DELETE + set-default + connection test + model list (keys stay env-var names, `key_configured` boolean only), default→active→env resolution order, admin «تصاویر» tab; **492 passed** in 381s; ruff clean; typecheck+build green |
| 8 — Content types & publishing consolidation | DONE | 2026-11-26 | Channels verified (only 4 in `ContentChannel`), `GET /publishing/overview` (read model over existing tables: Telegram jobs + blog articles + policies + attempt totals, category-scoped), publishing page retitled «مدیریت انتشار تلگرام و بلاگ» with overview strip + blog-articles table; **495 passed** in 213s; ruff clean; typecheck+build green |
| 9 — Settings completeness & observability | DONE | 2026-11-26 | `RuntimeLimitsUpdate` generated from `LIMIT_BOUNDS` (17→19 keys incl. `search_max_credits_per_run` + `source_cache_ttl_days`), unknown keys 422 + service-level ValueError; search budget & cache TTL consumed at runtime by discovery/research/planner/writer-config; `PipelineTraceService` gained per-stage `tool_executions` (per tool+provider calls/errors/avg-max durations/retries) and cycle-wide `tool_summary`; `/cycles/{id}/monitoring` gained `metrics` (tool error rate, cache hit rate, fallback rate + credits, LLM token cost by model); writer-config page grouped by stage with all keys; monitoring page got health cards + trace table; **501 passed** in 218s; ruff clean; typecheck+build green |
| 10 — Hardening, docs, full verification | DONE | 2026-11-26 | Prompt-injection regression suite (fixed system prompts, injection confined to delimited data sections), SSRF validation of the image-provider probe, SVG/HTML upload rejections, secret-leak scans over all phase-6..9 endpoints, WCAG-AA contrast fixes in both themes; **521 passed** in 224s; ruff clean; typecheck+build green |

### Baseline record

* Commit: `61658a0`
* Migration head: `a7b8c9d0e1f2`
* Backend tests: **413 passed in 201.48s** (2026-11-25)
  `DATABASE_URL=postgresql+psycopg://cafetadris:change-me@127.0.0.1:5433/cafetadris_test .venv/bin/pytest -q`
* Latest full run (after Phase 5): **468 passed in 210.21s** (2026-11-25)
* Frontend: `npm run typecheck` and `npm run build` **green** (2026-11-25), `/sources` included in the route list

### Phase 3 record (2026-11-25)

* Backend: `providers/search/tavily.py` (native REST, bearer auth, classified
  errors), `providers/search/service.py` (`SearchService`: ordered chain, no
  fan-out, per-run credit budget, `fallback_reason` on every result),
  factory now returns `SearchService` and degrades to DuckDuckGo-only when
  `TAVILY_API_KEY` is absent.
* Settings: `TAVILY_API_KEY` (SecretStr), `TAVILY_BASE_URL`,
  `TAVILY_TIMEOUT_SECONDS`, `TAVILY_SEARCH_DEPTH`,
  `SEARCH_PRIMARY_PROVIDER`, `SEARCH_FALLBACK_PROVIDER`,
  `SEARCH_PROVIDER_STRATEGY`, `SEARCH_MAX_CREDITS_PER_RUN`.
* Provenance: `TopicSource.source_metadata` and `InputSource` rows carry
  `search_provider` / `search_fallback` / `search_fallback_reason`; discovery
  and research workflow metadata gained a `search` summary (credits used,
  fallback count, last reason).
* Tool health: new `tavily` entry (configuration-only by default, one probe
  with `live=true`); `duckduckgo` now probes DuckDuckGo directly.
* API/UI: `GET /writer-config` includes a read-only `search` block (no key
  material — only `tavily_configured`); settings page shows the effective
  chain.
* Activation: `TAVILY_API_KEY` moved from gitignored `api_key.txt` into the
  gitignored root `.env`; Docker stack rebuilt; live check showed
  `tavily_configured: true`, effective chain `tavily → duckduckgo`, and
  `GET /api/v1/writer-config` returns no key field.
* Tests: `test_tavily_provider.py` (7 tests, `httpx.MockTransport` only — no
  real network), `test_search_fallback.py` (12 tests, fake providers),
  updated `test_tool_health_reports_every_tool` (8 tools) and conftest
  (`TAVILY_API_KEY` forced empty for the suite).

### Phase 4 record (2026-11-25)

* Registry: `app/tools/registry.py` declares 9 `ToolSpec`s with stable keys —
  `web_search`, `youtube_search`, `youtube_lookup`, `rss_fetch`, `web_fetch`,
  `content_extract`, `llm_generate`, `image_generate`, `telegram_publish` —
  each with area, provider, `requires_config`, capabilities; `as_dict()` is the
  API contract for `GET /tools` (plus a derived `configured` flag).
* Execution log: `app/tools/executions.py` — `ToolContext` (workflow/cycle/
  topic/agent attribution) and `ToolExecutionLogger.execute()` which times the
  call, redacts secret-shaped keys, bounds input/output summaries (200 chars /
  10 items), and writes via its own short-lived `SessionLocal` session so
  caller rollbacks cannot erase audit rows; logger never raises (defensive
  except + `logger.exception` → `tool_execution_log_failed`).
* Model/migration: `app/models/tools.py` (`ToolExecution`, UUID PK via
  `UUIDPrimaryKeyMixin` — a missing mixin initially produced a String PK);
  migration `c8d9e0f1a2b3` is the new head. Repository
  `app/repositories/tool_executions.py` provides filtered paging.
* API: `GET /api/v1/tools` (descriptors + `configured`) and
  `GET /api/v1/tools/executions` (`require_editor`; filters: tool, status,
  workflow, cycle, limit/offset).
* Instrumentation (one row per external call): discovery web search;
  research web search, page fetch, content extract, RSS fetch, YouTube search
  (including a fixed latent `NameError` — `_candidates_from_youtube` now
  really receives `workflow=`), and LLM brief generation (`_build_brief` now
  threads `workflow` through). MCP handlers log as `agent="mcp"` with tool
  names unchanged (`search_web`, `search_youtube`, `lookup_youtube`,
  `fetch_rss`, `add_input_source`). `image_generate` / `telegram_publish` are
  registered but intentionally not instrumented yet — they light up in
  Phases 6/7 where they are implemented.
* Monitoring: response gained a `tools` block (total, per-tool summary, recent
  50); cycle monitoring page renders a `ToolTimeline` section; admin dashboard
  gained a fifth tab «ابزارها» (`tool-registry-panel.tsx`: registry table +
  filterable/paged executions log).
* Tests: `tests/test_tool_registry.py` — 9 tests (registry contract, redaction
  bounds, success/failure attribution with real FK rows, re-raise semantics,
  discovery per-query rows, research RSS attribution, stable MCP names via
  in-memory FastMCP `Client`, MCP failure logging without network, tools API).
  Lesson learned: fabricated UUIDs are rejected by FK constraints —
  attribution tests must create real workflow/cycle rows.
* Verification: `ruff check app/ tests/` clean (also fixed 3 pre-existing
  Phase-2 lint leftovers); targeted tests 37 passed; full suite **455 passed
  in 234.50s**; `npm run typecheck` + `npm run build` green.
* Live stack (Docker rebuild, commit `b6e28d7`): alembic head `c8d9e0f1a2b3`,
  `tool_executions` table present; `GET /api/v1/tools` lists 9 tools
  (`web_search` provider `tavily`, all configured); `GET /api/v1/tools/
executions` 200 with paging shape; `/tools/health` 8/8 `ok`; monitoring
  response carries the `tools` block (zeros for a cycle without runs).

### Phase 5 record (2026-11-25)

* Planner: `app/services/research_planner.py` — read-only `ResearchPlanner`
  with `build_cycle_plan` / `build_topic_plan` (planned stages, per-topic
  primary sources, enabled feeds, YouTube availability, cache availability
  probed via the Phase 2 cache, effective caps) and `analyze_run_gaps` which
  evaluates a persisted run's sources against the brief requirements with no
  network access. Stage list (`RESEARCH_STAGES`) is the single source for the
  pipeline order shown in the UI.
* Progressive loop in `ResearchService`: `_collect_sources` now returns a
  third value — the `research` metadata dict — and orchestrates
  gather → cache-first processing → gap analysis → one bounded supplementary
  round → reprocessing of supplementary candidates (evidence indexes continue
  so citations stay stable). The per-candidate fetch/extract/cache logic was
  extracted into `_process_candidates` and is shared by both rounds.
* Gap kinds: `insufficient_extracted` (vs `research_min_extracted_sources`),
  `insufficient_domains` (vs `research_min_independent_sources`),
  `insufficient_evidence` (vs `research_sources_per_topic`). Supplementary
  queries are deterministic category-narrowed variants of the title/keyword;
  every attempted query is logged with its targeted gap kinds, results count
  and any error (bounded to 200 chars).
* Hard caps: runtime setting `research_max_supplementary_queries` (default 4,
  bounds 0–20, `0` disables the round; admin-editable via
  `PUT /writer-config/limits` and the settings UI) plus the existing
  `search_max_credits_per_run` budget — when the credit budget is exhausted
  the round is skipped with a recorded reason instead of failing the run.
* Persistence: `run.extra_metadata["research"]` carries cache counters
  (`cached`/`fresh`), gaps, gaps-after and the supplementary log;
  `brief.structured_data["research"]` mirrors the same for reviewer-facing
  provenance. `validation_status` semantics untouched (briefs are never
  auto-approved).
* API: `GET /cycles/{id}/research/plan` (read-only preview; 404 on unknown
  cycle) and `POST /cycles/{id}/research/gaps` (persisted-evidence analysis
  per approved topic; `has_run: false` for topics without a run). Both honor
  category scoping.
* Frontend: research tab gained «برنامه پژوهش تدریجی» (caps pills + ordered
  stages + cache availability), «تحلیل شکاف‌ها» (per-topic evidence stats and
  gap rows with Persian labels, on-demand analysis button), and brief cards
  now show a validation badge, cache/fresh counters, supplementary count and
  limitations. `.health-pill.tone-sky` added to globals.css.
* Mock-LLM fix exposed by richer evidence: with >8 sources the mock echoed
  every source URL into writer drafts whose schemas cap URL lists (telegram
  8, blog/youtube 10) and the telegram body then breached the 1200-character
  quality gate (10 items failed in the weekly-cycle test). The mock now
  behaves like a schema-compliant model via `_bounded_urls` — telegram cites
  at most 2 URLs, blog/youtube at most 10.
* Tests: `tests/test_phase5_progressive_research.py` — 13 tests (planner
  shape, approved-only cycle plan, persisted-run gap analysis, supplementary
  round with recorded reasons, runtime cap, cap=0 disable, no-gaps skip,
  credit-budget skip, brief provenance, plan/gaps endpoints incl. 404 and
  no-run cases). Full suite **468 passed in 210.21s**; `ruff check app/ tests/`
  clean; `npm run typecheck` + `npm run build` green.

### Phase 6 record (2026-11-26)

* Policies: `app/models/automation.py` (`AutomationPolicy`, transition unique,
  enabled persisted only) + migration `d9e0f1a2b3c4_automation_policies.py`
  (head, revises `c8d9e0f1a2b3`). The catalog is fixed in code
  (`TRANSITION_CATALOG` in `app/services/automation.py`): an empty table is the
  shipped default and every stage stays human-started. Human gates are
  deliberately absent from the catalog; the static `HUMAN_GATES_NOTE`
  (Persian) is surfaced through the API and admin UI.
* API: `GET /automation-policies` (editor) returns the full catalog with the
  human-gates note; `PUT /automation-policies` (admin) persists
  `{"policies":[{transition,enabled}]}` with `updated_by` from the principal;
  unknown transitions → 422. Every change and every automatic transition is
  auditable.
* Transitions: `auto_advance_after_selections` (selections→generation) fires
  only when the policy is enabled **and** `_selections_ready` passes — for
  each of reels/long_form, if the configured target sum > 0 or rows exist, all
  rows must exist and be submitted, so an early submit can never start a
  partial plan whose missing channels could never auto-generate
  (`latest_for` guard also blocks re-runs). `enqueue` conflicts roll back and
  simply leave the transition un-fired. `_auto_quality_after_generation`
  (generation→QC) fires only on COMPLETED/PARTIAL results; in worker mode it
  leaves the PENDING QC row for the worker, in background mode it chains
  `execute_quality_check_workflow` inline (no request-scoped
  BackgroundTasks there). Both transitions write
  `audit_events(actor="system", event_type="automation.transition")` with
  from/to workflow ids.
* Parallel generation: `ensure_cycle_content` now runs three phases —
  A) planning session prepares packages/items and records skips (no LLM
  calls), B) generation on a `ThreadPoolExecutor` sized by the runtime
  `content_processes` setting (clamped to unit count, 1 = the exact
  pre-Phase-6 sequential path), each unit reloaded by id in its own
  `SessionLocal` session with per-item failure isolation, results collected
  in submission order, `cancelled` sentinel re-raised as `WorkflowCancelled`,
  C) aggregation/finalize. `generate_task` remains as the sequential
  single-task wrapper used by tests and fixtures.
* Frontend: admin dashboard gained a «خودکارسازی» tab
  (`automation-policy-panel.tsx`) with one toggle per transition, who/when
  metadata and the human-gates note from the API; the content tab header shows
  a parallel-workers pill from `content_processes`
  (`تولید موازی · N پردازش` / `تولید ترتیبی`).
* Tests: `tests/test_automation_policies.py` (11 — policy API + RBAC 403,
  unknown transition, disabled-by-default, enqueue+audit, no-restart rule,
  submit endpoint e2e with readiness gating, auto-QC on, auto-QC off,
  failed-generation never advances, admin visibility) and
  `tests/test_parallel_content.py` (5 — bound respected via a rendezvous
  provider that asserts real concurrency, clamp to unit count, sequential
  baseline, per-item isolation → PARTIAL, independent sessions/lost-write
  check). Full suite **484 passed in 231.02s**; `ruff check app/ tests/`
  clean; frontend typecheck + build green.
* Debug note: the full-file automation test run used to hang at the 8th test —
  root cause was a test helper leaking an unclosed `SessionLocal()` whose
  idle-in-transaction SELECT on `audit_events` blocked the next test's
  TRUNCATE (caught live via `pg_stat_activity`). Fixed by closing the session
  and hardening `_truncate_database` with `SET lock_timeout = '10s'` so future
  leaks fail fast instead of hanging.
* Live verification (Docker stack, 2026-11-26): migration applied at startup
  (`alembic_version = d9e0f1a2b3c4`); `GET/PUT /automation-policies` 200 with
  `updated_by=admin`; `GET /cycles/{id}/research/plan` returned caps
  (`max_supplementary_queries: 4`) and 14 planned topics; `POST
  /cycles/{id}/research/gaps` returned per-topic gap kinds with details;
  `GET /writer-config/limits` exposes `content_processes` (bound 1–8) and
  `research_max_supplementary_queries` (bound 0–20); `/health/ready` ready and
  frontend `/admin` 200.

### Phase 7 record (2026-11-26)

* Data model: `ImageProviderConfig` gained `is_default` (exactly one
  deployment default), `models` (JSONB list for the admin dropdown) and
  `last_tested_at` — migration `e0f1a2b3c4d5_image_provider_admin.py` (head,
  revises `d9e0f1a2b3c4`). The key remains an env-var **name**; nothing
  secret is stored or returned.
* Provider resolution (`services/visual.py::_active_provider_config`): the
  default row (must be active) wins, then any active row, then the transient
  `env` fallback — so a Super-Admin choice changes generation without a code
  change, and the env-var fallback from earlier phases still works.
* Service: `create/update_provider_config` accept `models`/`is_default`
  (setting a default also activates the row and clears the others);
  `set_default_provider_config`; `delete_provider_config`;
  `test_provider_config` (mock → local ok; real providers → authenticated
  `GET {base_url}/models` with an 8s timeout via `httpx`, scheme-checked;
  records `last_tested_at` on success *and* failure, outcome returned not
  persisted); `list_provider_models` (live list, else the saved `models`
  list with `source: configured`). `resolve_api_key` is now public in
  `providers/images/factory.py`.
* API (`/settings/image-providers`): `POST …/{id}/test`,
  `GET …/{id}/models`, `POST …/{id}/default`, `DELETE …/{id}` (all admin),
  plus `key_configured` on every read — a boolean, never the value. Writes
  are admin-only (403 otherwise); the list stays editor-visible.
* Frontend: admin «تصاویر» tab (`image-providers-panel.tsx`) — provider table
  with key status («کلید تنظیم شده/تنظیم نشده»), default/active badges,
  per-row test (latency or error preview), live model listing, set-default,
  edit (name fixed while editing) and delete; create/edit form explains that
  only the env-var *name* belongs here. The per-item visual panel already
  renders workflow A (upload) and B (generated) in one review list with
  source badges — the unified review gate from the plan.
* Tests: `tests/test_image_provider_admin.py` (8) — CRUD lifecycle with
  key never echoed, RBAC (editor 403 on all writes, list visible), single
  default + default-implies-active, connection probe (mock ok +
  missing-key failure naming the env var without leaking), model-list
  fallback to the configured list, generation uses the default row (spy on
  `_active_provider_config`), upload+generate in one asset list with
  provenance. `test_phase1_visual.py` key-set assertion extended with the
  four new safe fields. Full suite **492 passed in 381.00s**; ruff clean;
  frontend typecheck + build green.

### Phase 8 record (2026-11-26)

* Channel types: `ContentChannel` already contains exactly the four mandated
  content types (telegram, instagram_reels, blog, youtube) and nothing else —
  verified, no change needed.
* Overview: `app/services/publishing_overview.py::PublishingOverviewService`
  — a read model over existing tables (no migration): Telegram job status
  counts + latest jobs, blog article status counts (`draft`/`in_review`/
  `approved`/`scheduled`/`published`) + latest articles, attempt totals,
  `telegram_open`/`blog_open` roll-ups. Category scoping honored everywhere
  (jobs via ContentItem→Topic→category, articles via category_id).
* API: `GET /publishing/overview` returns totals + both status maps + the
  per-category policies + `telegram_jobs` + `blog_articles` in one response
  so the publishing page renders from a single request. Read-only: the
  final-approval gate (item review → enqueue; article review → publish) and
  job idempotency are untouched.
* Frontend: the publishing page is retitled «مدیریت انتشار تلگرام و بلاگ»
  with a 5-card overview strip (Telegram queue/sent/attempts, blog
  in-flight/published) and a «مقالات بلاگ» table (status badges in Persian,
  published date, links to the public post and the blog studio). The blog
  studio links stay intact.
* Tests: `tests/test_publishing_overview.py` (3) — aggregation with a sent
  job and two articles (1:1 article↔item enforced in the fixture design),
  academic-scoped manager sees only their category while the admin sees all,
  overview is read-only and the enqueue gate still 404s unreviewed items.
  Existing `test_phase6_telegram.py`, `test_phase5_blog.py` green. Full
  suite **495 passed in 213.58s**; ruff clean; typecheck + build green.

### Phase 9 record (2026-11-26)

* Settings completeness: the flat 12-key `RuntimeLimitsUpdate` was replaced by
  a schema **generated from `LIMIT_BOUNDS`** (`pydantic.create_model` with
  `extra="forbid"` and `ge/le` from the bounds) in
  `app/api/v1/writer_config.py`, so the payload can never drift from the
  bounds again: all 19 keys are accepted, unknown keys → 422 (previously they
  were silently skipped — one RBAC test relied on that and was fixed to use a
  real key, now also asserting 422), out-of-bounds → 422 early.
  `RuntimeSettingsService.update_limits` raises `ValueError("Unknown runtime
  limit: …")` for unknown keys as the second line of defense; nothing resets
  existing rows (the update only touches provided keys).
* Additive settings: `search_max_credits_per_run` (bounds 0–500; 0 = paid
  search off) and `source_cache_ttl_days` (1–365) joined
  `DEFAULT_LIMITS`/`LIMIT_BOUNDS`, seeded at import from the deployment's
  env-derived settings (`_deployment_default`) so a deployment with env
  overrides keeps its values until an admin overrides at runtime. Consumers
  now read the runtime value: `build_search_provider(settings, max_credits=…)`
  (callers: discovery + research workflows in `services/workflows.py`,
  `services/source_discovery.py`), the research cache expiry
  (`services/research.py::_cache_ttl_days`), planner caps and cache TTL
  (`services/research_planner.py`) and the writer-config page's
  `search.max_credits_per_run`.
* Trace: `PipelineTraceService` entries gained a `tool_executions` block —
  per (tool, provider) call counts, error counts, avg/max `duration_ms` and
  retries — aggregated read-only from `tool_executions` per stage's workflow
  ids, plus a cycle-wide `tool_summary` (per tool: calls, errors, avg/max
  duration, distinct providers; total calls/errors/error_rate). The existing
  metadata-derived `tool_calls` chips stay untouched (additive).
* Monitoring metrics: `CycleMonitoringService.build` now returns a `metrics`
  block — tool error rate (from `tool_executions`), cache hit rate (from
  `research_sources.source_metadata.cache_hit` over the cycle's sources),
  search fallback rate + credits used/max (from the persisted `search` stats
  in workflow metadata) and LLM token cost (from `llm_usage`: calls,
  input/output tokens, per provider+model rows). All derived, no writes, no
  migration.
* Frontend: writer-config limits are grouped by stage (کشف موضوع / تأیید
  موضوع / انتخاب کانال‌ها / پژوهش و جست‌وجو / اجرای موازی) with all 19 keys
  editable, hints showing the live bounds; keys unknown to the UI still render
  in a «سایر» group so future backend keys can never disappear. The cycle
  monitoring page gained a 5-card health strip (tool success rate, cache hit
  rate, search fallback rate, LLM token cost, output tokens) and the agent
  trace rows render a «ثبت فراخوانی‌ها» table with per-tool durations/errors.
* Tests: `test_phase1_runtime_targets.py` +4 (all 19 keys round-trip via PUT
  and persist, unknown/out-of-bounds 422, service ValueError preserves values,
  new keys consumed by the writer-config page) and
  `test_cancellation_trace_health.py` +2 (trace carries per-tool execution
  records with durations + cycle summary; monitoring metrics derive error
  rates, fallbacks, cache and token totals). Two workflow tests monkeypatching
  `build_search_provider` with single-arg lambdas were updated for the new
  keyword. Full suite **501 passed in 218.60s**; `ruff check app/ tests/`
  clean; frontend typecheck + build green.

### Phase 10 record (2026-11-26)

* Prompt injection (`tests/test_phase10_hardening.py`): the writer's system
  prompt is assembled from fixed prompt files only and never interpolates
  brief content — a poisoned `BriefContext` (injection payload in `summary`)
  produces a **byte-identical** system prompt. Through the real call path
  (spy on the LLM client) the payload reaches the model verbatim **exactly
  once**, confined to the delimited `SUMMARY:` block of the user prompt, with
  every fixed data-section header intact and ordered after it; multi-line
  poisoned summaries stay inside their own block; `$`-placeholders inside
  source values are never re-expanded (`string.Template.safe_substitute`
  inserts values literally); swapping the injected summary for the clean one
  reproduces the clean prompt exactly.
* SSRF: `_probe_models_endpoint` in `services/visual.py` now routes the
  admin-provided base URL through `SafeWebFetcher.validate_url` (scheme,
  credentials, allowed ports, private/reserved/link-local literals, DNS
  resolution) and raises `BusinessRuleError` for loopback, cloud-metadata,
  private-range, `::1`, credential-bearing and odd-port URLs **without any
  network call** (asserted by guarding `httpx.get`); a hostname resolving to
  a private address is rejected via the resolver; a public IP-literal probe
  still works and returns the model list with the bearer key. The probe never
  follows redirects (httpx default), so a validated host cannot be redirected
  into the internal network.
* Uploads: SVG (honest `image/svg+xml` and disguised as `image/png`) and
  HTML/other non-image bytes disguised as PNG are rejected 422 by the
  content-type allowlist + magic-byte checks; a real 1×1 PNG still uploads —
  proving the rules are not a blanket ban.
* Secret leaks: every image-provider admin endpoint (list, PUT, test, models,
  DELETE) is scanned for the key value — only the env-var *name* and the
  `key_configured` boolean ever appear; a failed connection test names the
  HTTP status, never the value. A cross-endpoint scan covers the other
  phase-6..9 read surfaces (automation-policies, writer-config limits, cycle
  trace, cycle monitoring) for both a provider secret and a search secret.
* Frontend accessibility pass: WCAG-AA contrast in **both themes** — light
  `--muted` darkened to `#5f6e67` (4.87:1 on paper, 5.37:1 on surface), new
  `--green-text`/`--amber-text` tokens (#146346/#8f5c10) used by badges,
  `.tone-*` utilities, approval counters and check chips (5.0–6.4:1), and the
  self-referential `--badge-green/amber/red-border` + `--alert-success/
  warning/error-text` variables in `:root` (which resolved to nothing and
  silently fell back to currentcolor/ink in light mode) replaced with real
  light-theme literals. `scope="col"` added to the phase-7/9 tables
  (image providers, monitoring tool timeline, trace tool summary). Forms
  already use implicit `<label>` wrapping, `role="status"`/`role="alert"`
  live regions and `role="progressbar"` with value attributes.
* Docs: `docs/SPEC.md` §15.6 records the hardening guarantees;
  `docs/PROJECT_STATUS.md` §G gained SEC-06/SEC-07 and a phase-10 snapshot.
* Verification: full suite **521 passed in 223.61s** (+20 security tests);
  `ruff check app/ tests/` clean; `npx tsc --noEmit` + `npm run build` green;
  live stack re-verified after a full Docker rebuild (see snapshot below).
