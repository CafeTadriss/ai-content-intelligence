# CaféTadris — Phase 0 Repository Audit Report

**Date:** 2026-11-22
**Scope:** Full repository audit preceding the "AI Content Intelligence & Production System — Product-Level Implementation" mandate.
**Baseline verified by execution:** backend `pytest -q` → **289 passed / 2 failed** (failures are test-isolation leaks, see §5.1), `ruff check app` → clean.

---

## 1. Current Stack and Architecture

| Layer | Technology | Notes |
|---|---|---|
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy 2.x, Alembic | Modular monolith, `/api/v1` REST |
| Database | PostgreSQL + **pgvector** (1536-d) | 30+ tables, 6 linear migrations, head `e8f1a2b3c4d5` |
| Frontend | Next.js 16.4.6 (App Router), React 19.3.1, TypeScript 5.9 strict (`noUncheckedIndexedAccess`) | 100% custom CSS (~2,500-line `globals.css`), Persian RTL, no UI library |
| LLM | Provider-independent `StructuredLLMClient` (`mock` | any OpenAI-compatible endpoint), JSON-schema structured output, truncation detection (`finish_reason=="length"` never accepted) |
| Workflows | Durable DB-backed queue (`workflow_runs` claim/heartbeat/lease/SKIP LOCKED) + `app/worker.py`; `background` (default) vs `worker` mode via config | No Celery/Redis by design |
| Images | Provider abstraction: `mock` + `openai_images`; keys stored as env-var *references*, never values |
| Containers | Docker Compose (backend, frontend, postgres), healthchecks, entrypoint runs migrations + idempotent seed |

**Architectural style:** API → Services → Repositories → Models, with provider adapters isolating all external systems (search, fetch, YouTube, RSS, PDF, LLM, images, storage). Prompt templates are versioned Markdown files mirrored into `prompt_templates` with SHA-256 checksums.

---

## 2. Project Structure (verified)

```text
backend/app/
  api/v1/            21 routers (auth, approvals, categories, content, courses, cycle_sources,
                     discovery, inputs, keywords, monitoring, opportunities, research, selections,
                     source_discovery, tools, visual, workflows, writer_config)
  core/              config.py (≈90 settings), errors.py (typed error taxonomy), logging.py
  models/            catalog, content, discovery, editorial, embeddings, enums, intelligence, research, settings, sources, workflow
  repositories/      persistence queries
  services/          34 services (discovery, clustering, approvals, selections, research, content,
                     quality, revision, publishing-gate, workflows, worker dispatch, auth, audit,
                     dashboard, monitoring, tool_health, pipeline_trace, embeddings, duplicate_checker,
                     vector_loader, rss_feeds, discovery_settings, discovery_scheduler, input_sources,
                     manual_input, cycle_sources, topic_processing, runtime_settings, recovery,
                     cancellation, dispatch, catalog, research_factory, discovery_progress)
  writers/           base + telegram (AI/academic) + blog + youtube + reels, versioned prompts
  providers/         llm, search, fetch (SSRF-safe), youtube, rss, pdf, storage, images, web, extraction
  seed/              idempotent catalog + prompt seeding; data/ai.json = 23 historical Telegram posts (vector archive)
frontend/src/
  app/               18 routes (dashboard, cycles×9 sub-tabs, inputs×2, categories, keywords, courses, writer-config)
  components/        shared UI primitives, sidebar, cycle tabs, visual panel, trace panel, 5 orphaned discovery components
  lib/               api.ts (fetch wrapper, NO auth), types.ts (~55 contracts), use-api.ts, format.ts (Persian i18n), discovery.ts
docs/                SPEC.md (1836 lines, authoritative), AGENTS.md, INPUT_MODULES_SPEC.md, IMPLEMENTATION_PLAN.md, plans/
```

---

## 3. Implemented Capabilities (verified by tests, not by claim)

1. **Weekly pipeline end-to-end:** cycle → discovery (web/YouTube/RSS) → topic processing & scoring (explainable, weighted) → deterministic clustering into opportunities (Jaccard/containment/keyword overlap + score breakdown) → human approval (15/15 enforced, defer first-class, audited) → Reels selection 7/7 → Long-form selection 7/7 (shared Blog+YouTube) → deep research (multi-tool candidates: topic sources → RSS → YouTube → web search, provenance-tracked) → Research Brief (claims↔source traceability, `validation_status`, `limitations`) → 5 writers → deterministic QC → bounded revisions (default 2) → human review → duplicate gate → `export_ready` → explicit publish confirmation → export (JSON/Markdown/CSV).
2. **Manual input:** web URL, YouTube URL, free text (single+batch), PDF upload — all through one Input Contract, deduplicated, with manual-over-automated promotion.
3. **Automated discovery:** per-category settings (sources, languages, domains, frequency, limits), RSS feed CRUD, schedule calculation, run history, quota guards, opt-in in-process scheduler + deterministic `run-due` endpoint.
4. **Durable workflows:** persisted runs, atomic claims, heartbeats, stale-lease recovery with bounded attempts, cancel support, queue stats endpoint.
5. **Auth backend:** PBKDF2-HMAC-SHA256 (200k iters, per-user salt, constant-time verify), HMAC-signed bearer tokens (`v1.<payload>.<sig>`), roles admin/editor/reviewer/viewer, `require_admin/editor/reviewer` guards on sensitive endpoints, `AUTH_ENABLED=false` keeps dev/tests open, production refuses to boot with auth off.
6. **Duplicate detection:** pgvector semantic + deterministic title/angle overlap, per-category/channel, archive of published content, distinctness-note escape hatch, `data/ai.json` historical corpus loader.
7. **Visual production:** Visual Brief → editable prompt → copy prompt (no provider call) → approve & generate (exact approved prompt) → asset library with provenance → exclusive per-item selection; manual upload with magic-byte sniffing.
8. **Observability (partial):** structured JSON logs, `pipeline_trace` per-workflow agent tracing, `monitoring` endpoint (stages/errors/workflows), `tool_health` probes, `audit_events` for every human/system decision, LLM usage tracking with token counts and estimated cost.
9. **Tests:** ~233 test functions / 35 files covering all mandatory business rules (60/30/15/7/7/72 invariants, truncation, worker recovery, SSRF, auth matrix, visual pipeline, revisions, full HTTP-driven e2e cycle).

---

## 4. Missing / Incomplete Capabilities (mandate vs. repo)

| # | Mandate requirement | Current state | Gap size |
|---|---|---|---|
| 1 | Login page + token attach + route guards in frontend | **Nothing** — no login UI, no Authorization header in `api.ts`, no middleware, identity is free-text `reviewer_id="editor"` | Medium (backend ready) |
| 2 | Three seeded accounts (AI manager / Academic manager / Super Admin) + **category-scoped roles** | Roles exist but are **not category-scoped**; no users seeded; `AUTH_BOOTSTRAP_ADMIN_*` env vars declared but **never consumed**; documented `python -m app.auth_cli bootstrap` **does not exist** → fresh production deploy cannot create the first admin (chicken-and-egg: `POST /auth/users` requires admin) | **Critical** (small fix) |
| 3 | Role-scoped category dashboards + Super Admin dashboard | Single global dashboard; `dashboard.py` service exists but not category-filtered or role-filtered | Medium |
| 4 | Telegram publishing (sendMessage/sendPhoto, scheduling, policies, retry, idempotency, message-id capture) | **Nothing** — `publishing.py` is only a duplicate gate + vector archive; export is copy-paste | **Large** |
| 5 | Publishing policy engine (per category × channel approval/mode/schedule/timezone) | Does not exist; only workflow config exists | Medium |
| 6 | Independent blog platform (public pages + Blog Studio + draft/publish lifecycle) | Blog *content* is generated and reviewed, but there is no public blog UI, no slug/SEO fields, no blog publishing | **Large** |
| 7 | OpenTelemetry (traces/metrics/logs) | Structured logs + custom pipeline tracing exist; **no OTel SDK**, no TraceId propagation standard, no metrics exporter | Medium |
| 8 | Reddit discovery source | Explicitly excluded ("Reddit ingestion" out of scope; "never, per prompt") | Small adapter — needs decision |
| 9 | Content Package UI completeness (images, versions, per-channel publish) | Package view exists; image assets + revisions exist; publishing actions don't | Part of #4–#6 |
| 10 | YouTube transcripts in research | YouTube provider is metadata-only (search/oEmbed); no transcript endpoint (explicitly deferred in SPEC; mandate §8 wants best-effort transcript) | Medium — needs decision |
| 11 | Scheduled publishing independent of browser | Only discovery scheduler exists; nothing for publishing | Part of #4 |

---

## 5. Technical Problems Found

### 5.1 Test isolation leak (2 failing tests — verified by execution)
`tests/conftest.py` forces `YOUTUBE_API_KEY=""` but does **not** neutralize `IMAGE_API_KEY` / `IMAGE_PROVIDER_BASE_URL` / `IMAGE_MODEL_NAME`. The local `.env` sets all three, so `test_image_provider_env_fallback_requires_the_key` and `test_generate_without_provider_config_fails_cleanly` attempt a **real HTTP call** to OpenRouter and fail with HTTP 404. The suite is designed to be hermetic; the fix is to clear these env vars in `conftest.py` exactly like the YouTube key. (The Phase 1 report's "290 passed" was measured without the `.env` image vars present.)

### 5.2 Secret leaked into a tracked file (uncommitted, caught before commit)
The working tree appends a real `YOUTUBE_API_KEY` to `README.md` (last line, uncommitted). `.env` is ignored, but `README.md` is tracked. **Action required:** remove the key from `README.md`; treat the key as exposed-if-committed and recommend rotation. The same `.env` legitimately holds a real `IMAGE_API_KEY` (ignored file — acceptable, never logged by code).

### 5.3 Auth bootstrap chicken-and-egg (critical for Phase 2)
`AUTH_BOOTSTRAP_ADMIN_EMAIL/PASSWORD` settings exist but nothing reads them; the documented `app.auth_cli bootstrap` module does not exist. With `AUTH_ENABLED=true` on a fresh DB, no one can create the first admin.

### 5.4 Uneven auth-guard coverage
With auth enabled, catalog (categories/keywords/courses), inputs, discovery settings/runs/RSS, selections, writer-config (incl. limits PUT), export, and monitoring endpoints have **no role guards** — any authenticated viewer could mutate them.

### 5.5 Orphaned frontend code (~1,580 LOC)
`src/components/discovery/{run-panel,run-history,rss-feeds,schedule-panel,settings-cards}.tsx` are imported **nowhere** — the `/discovery` page that hosted them was deleted in commit `0055ab3`. The entire automated-discovery management API (`/discovery/runs`, `/discovery/settings/{id}`, `/discovery/rss-feeds`, `/discovery/schedule/run-due`) has **no UI**. This is functional regression, not dead weight: these components are the surviving UI for working backend features and should be re-mounted (restoring a Discovery management page) rather than deleted.

### 5.6 Smaller issues
- `workflow_runs.idempotency_key` column exists but nothing writes it.
- `PublicationStatus.PUBLISH_FAILED` enum value never set (no publishing flow yet).
- `discovery_active_run_timeout_hours` declared but no elapsed-time reaper for stuck non-terminal source runs.
- Frontend: no `loading.tsx`/`error.tsx`/`not-found.tsx`, no ESLint/tests, `Dockerfile.save` backup file committed, `tsconfig.tsbuildinfo` tracked, dead types (`ContentPlan`, `Opportunity`), duplicated CSS blocks, `limit=500` unpaginated lists, `NEXT_PUBLIC_API_URL` frozen at build time (build-ARG), fake sidebar "live" dot, hardcoded seed counts in copy.
- Manual-source duplicate verdicts are buried in `raw_metadata.duplicate_check` with no UI surface.

---

## 6. Manual & Automatic Input Status

Both paths are **implemented and share one Input Contract** (`app/schemas/input_contract.py`):
- Manual: `/inputs/web`, `/inputs/youtube`, `/inputs/text`, `/inputs/text/batch`, `/inputs/pdf` (multipart), list/stats/detail/retry.
- Automatic: per-category settings → YouTube (search/list, quota-guarded, oEmbed fallback) → web search (DuckDuckGo, Persian-aware) → RSS (ETag-aware, SSRF-safe fetch).
- Dedup keys per source type; manual submission of a discovered URL **promotes** the row to priority 1 and preserves `discovery_history` (mandate §6.1 satisfied).
- Fairness/starvation: priority is honored in processing order; scheduler is opt-in + deterministic `run-due` for cron. (No weighted round-robin, but single-queue with priority 1 promotion is adequate at current scale.)
- Gaps: duplicate verdicts not surfaced in UI (5.6); Reddit adapter absent; discovery-settings UI orphaned (5.5).

## 7. Agents & Workflows Status

- **Agents:** implemented as 5 specialized writers (Telegram-AI, Telegram-Academic, Blog, YouTube, Reels) + research-brief builder + clustering + QC — matching SPEC.md/AGENTS.md (explicitly NOT a multi-agent framework). Each writer: own Pydantic schema, versioned prompts, validators, bounded attempts. The mandate's 17-agent catalog maps onto these services; no new runtime units are required.
- **Workflows:** discovery, research, content generation, quality — all durable with persisted plans, idempotent re-runs, cancellation, tracing, and queue recovery. Approval and selection gates are backend-enforced.

## 8. Database Status

- 6 migrations, single head `e8f1a2b3c4d5`, additive only, tested upgrade/downgrade/re-upgrade.
- Verified live: 2 categories, 58 keywords, 17 courses seeded idempotently; `published_content` vector archive loaded from `data/ai.json` (23 posts).
- Mandate entity list largely satisfied by existing models; missing: blog article table (slugs/SEO), telegram messages, publishing jobs/attempts, publishing policies, category-scoped user-role link, per-channel duplicate status on topics (currently computed at publish gate only), notification table. All additive.

## 9. Tests Status

- Backend: **289 passed / 2 failed** (5.1) out of 291; suite is hermetic except the image-env leak; DB guard refuses non-`_test` databases.
- Frontend: typecheck + production build pass; **zero tests** (no Playwright despite SPEC §9.9/AGENTS §14 asking for it).
- Lint: `ruff check app` clean.

## 10. Markdown Documentation Status

| File | Assessment |
|---|---|
| `docs/SPEC.md` (v2.0, 1836 lines) | Authoritative product spec; current; keep at root of docs/ |
| `docs/AGENTS.md` (931 lines) | Engineering rules; current; keep |
| `docs/INPUT_MODULES_SPEC.md` | Current for input modules (v0.3.0); keep, cross-link |
| `docs/IMPLEMENTATION_PLAN.md` (217 lines) | **Stale duplicate** of root `IMPLEMENTATION_PLAN.md` (482 lines, marked DONE) — consolidate; root copy should move to `docs/` or be superseded |
| `IMPLEMENTATION_PLAN.md` (root) | Completed Phase 1 plan; keep as historical record under docs/ |
| `PHASE_1_COMPLETION_REPORT.md` (root) | Accurate completion report; move under `docs/` |
| `CHANGELOG.md` | Current through 0.3.0; missing the Phase 1 work (unreleased section empty) |
| `docs/plans/2026-11-16-input-modules-integration.md` | Historical planning doc (1,623 lines); archive in place |
| `frontend/AGENTS.md` (9 lines) | Pointer doc; keep |

**Reference documents:** the mandate names `Pasted text.txt` and `اسلاید-های-تکمیلی-پروژه-کافه-تدریس.txt` as in-repo references — **neither exists in the repository**. `docs/SPEC.md` explicitly states it distills the supplementary reference slides ("The supplementary reference slides are the authoritative source for initial content guidelines"), and the content rules it contains (Telegram voices/lengths/signatures, چراغ مطالعه template, blog structure, SEO rules, QC dimensions, seed catalogs) match every business rule quoted in the mandate. Related design documents exist *outside* the repo (`~/Desktop/Architecture/*.md`, Persian design drafts). **Treat `docs/SPEC.md` as the authoritative business source** unless the owner supplies the original files.

## 11. Gap Analysis vs. the Mandate (summary)

The mandate's Phases 0–4 are largely **already implemented** in this repo (audit, docs exist, core pipeline, two-stage discovery with clustering + human gates, deep research with traceability, writer orchestration with QC and revisions, content packages). The genuinely new engineering is:

1. **Phase 2 remainder:** login UI, category-scoped RBAC (user↔category assignment), 3 seeded accounts, bootstrap-admin fix, category dashboards, Super Admin dashboard, guard coverage completion.
2. **Phase 5 (new):** independent public blog + Blog Studio + article lifecycle (`DRAFT→…→PUBLISHED`) + SEO/slugs + safe rendering.
3. **Phase 6 (new):** Telegram Bot API publisher (sendMessage/sendPhoto, caption limits), publishing policies (category×channel), scheduling + queue + retries + idempotency + message-id capture, cancellation, history.
4. **Phase 7 (new):** OpenTelemetry SDK integration (traces with TraceId propagation into worker execution, metrics, secure logs) + documented collector setup; Error Center surface.
5. Cross-cutting: restore orphaned discovery UI, fix test isolation, remove secret, wire `idempotency_key`, reaper for stale runs.

## 12. Execution Plan (dependency-ordered, mandate-compliant)

| Order | Phase | Content | Depends on |
|---|---|---|---|
| 1 | **0.5 — Stabilization hotfixes** | Remove leaked key from README; fix conftest image-env isolation (→ 291 green); wire `idempotency_key` writes; restore Discovery management page from orphaned components; add `auth_cli bootstrap` + consume env vars | — |
| 2 | **1 — Documentation** | Restructure `docs/` per mandate §2.2; create `docs/PROJECT_STATUS.md`; consolidate stale plans; update CHANGELOG | 0.5 |
| 3 | **2 — Auth & Dashboards** | Login page + token storage + 401 handling in `api.ts`; category-scoped roles (user_categories link + guards + seed 3 accounts); guard-coverage completion; category dashboard filtering; Super Admin dashboard (real data from monitoring/audit/usage tables) | 1 |
| 4 | **5 — Blog platform** | `blog_articles` migration (slug, seo, status, cover); public blog pages (RTL, list/search/category/article + related); Blog Studio in panel; sanitization; publish lifecycle wired to existing review gates | 2 |
| 5 | **6 — Telegram publishing** | `publishing_jobs/attempts/policies/telegram_messages` migrations; Telegram provider adapter (sendMessage/sendPhoto, caption splitting); policy engine; scheduler (worker-based, browser-independent); manual/scheduled/auto modes; retries + idempotency + cancellation + history UI | 2 |
| 6 | **7 — Observability** | OTel SDK (tracing spans per workflow/agent/LLM call, TraceId propagation through queue), metrics (workflow duration, queue depth, token usage, publish success), secure logging, collector/Grafana compose profile, docs | 2–6 |
| 7 | Final | Full-cycle verification (discovery → … → blog + Telegram), acceptance checklist, final report | all |

Phases are checkpointed: each phase ends with tests, docs, and a status update before the next begins.

## 13. Risks and Decisions Requiring Owner Confirmation

| # | Decision | Options | Recommendation |
|---|---|---|---|
| D1 | **Reddit source**: mandate §6.2 lists Reddit; repo SPEC/AGENTS say "never, per prompt" | (a) implement optional Reddit adapter (public JSON, off without config), (b) skip | Implement as optional, disabled-by-default adapter — mandate overrides older doc, but flag for owner |
| D2 | **Role model**: mandate wants category-scoped managers; existing roles are flat | Add `user_categories` link table + category guards on category-owned resources | Yes — additive, no breaking change |
| D3 | **Blog independence**: mandate says do NOT pretend to connect to cafetadris.com; build standalone blog in this project | Build `/blog` public routes in the Next app with own article table | Yes — with explicit "standalone" labeling in docs |
| D4 | **`TELEGRAM_CHANNE_USERNAME`** (typo env name mandated) | Accept exactly this name, and also accept standard `TELEGRAM_CHANNEL_USERNAME` (precedence documented) | Support both; mandate name takes precedence when both set |
| D5 | **Reference files missing** | Treat SPEC.md as authority | Confirmed unless owner supplies originals |
| D6 | **Exposed YouTube key**: key was pasted into README (uncommitted) | Remove + recommend rotation | Remove now; owner should rotate |
| D7 | **Publishing auto-flow**: mandate's example policy "AI/Telegram: scheduled after approval" conflicts with 3-gate human rule in Architecture doc (تأیید نهایی) | Policy engine supports both modes; default = mandatory final approval | Default conservative; per-category/channel config |
| D8 | **OpenTelemetry stack**: Collector+Grafana+Jaeger adds ops weight to a zero-infra project | Ship OTel SDK with `OTEL_EXPORTER_OTLP_ENDPOINT` optional; provide compose *profile* for observability stack | SDK always-on-if-configured; stack optional profile |

---

## 14. Verification Commands (reproduce this audit)

```bash
cd backend && DATABASE_URL=postgresql+psycopg://cafetadris:change-me@127.0.0.1:5433/cafetadris_test .venv/bin/pytest -q
cd backend && .venv/bin/ruff check app
cd frontend && npm run typecheck && npm run build
```
