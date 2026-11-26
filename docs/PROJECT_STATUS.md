# PROJECT_STATUS — Feature Tracker

**Last updated:** 2026-11-24
**Source of truth for what is implemented.** A feature is `IMPLEMENTED` only when backend logic, API, and (where applicable) UI exist and are exercised by tests. UI-only or file-only presence is `IN_PROGRESS`, never `IMPLEMENTED`.

Status vocabulary: `NOT_STARTED` · `IN_PROGRESS` · `IMPLEMENTED` · `TESTED` · `BLOCKED` · `DEFERRED`

Legend for evidence: **BT** = backend pytest files, **FT** = frontend verification (`typecheck`/`build`), **E2E** = end-to-end HTTP-driven test.

---

## A. Pipeline Core (Phase 1 baseline — verified 2026-11-22, 291 tests green)

| ID | Feature | Status | Priority | Files | Tests | Notes |
|---|---|---|---|---|---|---|
| CORE-01 | Discovery cycle + targets (30 AI / 30 Academic) | TESTED | P0 | `services/discovery.py`, `api/v1/discovery.py` | `test_weekly_cycle.py`, `test_discovery_*` | Shortage reported, never invented |
| CORE-02 | Topic processing & explainable scoring | TESTED | P0 | `services/topic_processing.py` | weekly-cycle tests | Weights in config (`scoring_weight_*`) |
| CORE-03 | Deterministic clustering → opportunities | TESTED | P0 | `services/clustering.py`, `api/v1/opportunities.py` | `test_phase1_clustering.py` | Merge/split audited; auto after discovery |
| CORE-04 | Human approval gate 15/15 + defer | TESTED | P0 | `services/approvals.py`, `api/v1/approvals.py` | `test_phase1_approval_gate.py` | Backend-enforced; audited |
| CORE-05 | Reels selection 7/7 + Long-form 7/7 (shared) | TESTED | P0 | `services/selections.py`, `api/v1/selections.py` | weekly-cycle tests | Blog+YouTube share long-form set |
| CORE-06 | Deep research (multi-tool) + brief validation | TESTED | P0 | `services/research.py`, `api/v1/research.py` | `test_phase1_research_sources.py`, `test_phase1_research_validation.py` | `needs_review` when <3 independent domains |
| CORE-07 | 5 channel writers + versioned prompts | TESTED | P0 | `writers/*` | `test_writers.py`, `test_content_generation.py` | Telegram split AI/Academic |
| CORE-08 | Deterministic QC (never calls LLM) | TESTED | P0 | `services/quality.py`, `api/v1/content.py` | weekly-cycle tests | 4 dimensions per SPEC §6 |
| CORE-09 | Bounded revisions with snapshots | TESTED | P1 | `services/revision.py`, `models/content.py` | `test_phase1_revision.py` | Default 2, human-blocked after final decision |
| CORE-10 | Duplicate detection (pgvector + deterministic) | TESTED | P0 | `services/duplicate_checker.py`, `embeddings.py` | `test_cycle_inputs_e2e.py` | Per-category/channel; distinctness-note gate |
| CORE-11 | Export (JSON/Markdown/CSV) | IMPLEMENTED | P1 | `api/v1/content.py` | e2e | Human copy-paste boundary |
| CORE-12 | Durable workflow queue + worker + recovery | TESTED | P0 | `services/workflows.py`, `dispatch.py`, `worker.py` | `test_phase1_worker.py` | SKIP LOCKED, lease, bounded attempts |
| CORE-13 | Manual input (web/YT/text/PDF) | TESTED | P0 | `services/manual_input.py`, `api/v1/inputs.py` | `test_manual_input_*.py` | Shared Input Contract |
| CORE-14 | Automated discovery (YT/web/RSS) + settings + scheduler | TESTED | P0 | `services/source_discovery.py`, `discovery_scheduler.py` | `test_discovery_runs.py`, `test_discovery_rss.py` | Quota guards; opt-in scheduler |
| CORE-15 | Visual production (brief→prompt→approve→generate→assets) | TESTED | P1 | `services/visual.py`, `api/v1/visual.py` | `test_phase1_visual.py` | Exact-prompt contract; env fallback |
| CORE-16 | Audit events for human/system decisions | TESTED | P0 | `repositories/intelligence.py` (`audit_events`) | multiple | Actor, entity, details |
| CORE-17 | LLM usage tracking + cost estimate | TESTED | P1 | `models/workflow.py` (llm_usage) | weekly-cycle tests | Per-workflow tokens |
| CORE-18 | MCP tools endpoint (`/mcp`) | IMPLEMENTED | P2 | `app/mcp/` | manual | Streamable HTTP, stateless |
| CORE-19 | Cancellation + pipeline trace + tool health | TESTED | P1 | `services/cancellation.py`, `pipeline_trace.py`, `tool_health.py` | `test_cancellation_trace_health.py` | |

## B. Authentication & Access (mandate §4)

| ID | Feature | Status | Priority | Files | Tests | Gaps |
|---|---|---|---|---|---|---|
| AUTH-01 | Password hashing (PBKDF2) + verify | TESTED | P0 | `services/auth.py` | `test_phase1_auth.py` | — |
| AUTH-02 | Bearer tokens (HMAC) + expiry | TESTED | P0 | `services/auth.py` | `test_phase1_auth.py` | Stateless: revocation = key rotation |
| AUTH-03 | Login/logout API | TESTED | P0 | `api/v1/auth.py` | `test_phase1_auth.py` | Logout = client-side discard (stateless) |
| AUTH-04 | RBAC roles (admin/editor/reviewer/viewer) | TESTED | P0 | `api/deps.py` | `test_phase1_auth.py` | Role guards on sensitive endpoints |
| AUTH-05 | **Category-scoped roles** (user↔category) | **TESTED** | P0 | `models/intelligence.py` (`user_categories`), `api/deps.py`, migration `b1c2d3e4f5a6` | `test_phase2_rbac.py` | 31-test scope matrix: reads filtered, mutations asserted; cluster `rebuild` is admin-only |
| AUTH-06 | **Login UI + token attach + 401 redirect** | **IMPLEMENTED** | P0 | `app/login/`, `components/auth-provider.tsx`, `lib/api.ts`, `lib/auth.ts` | FT | Bearer stored client-side; 401 clears session and returns to `/login?next=…` |
| AUTH-07 | **Bootstrap admin (env + CLI)** | **TESTED** | P0 | `app/auth_cli.py`, `main.py` | `test_auth_cli.py` | Both env-at-startup and CLI paths |
| AUTH-08 | **Seed 3 initial accounts** (AI mgr / Academic mgr / Super admin) | **TESTED** | P0 | `app/seed/__init__.py`, `services/auth.py` | `test_phase2_rbac.py` | Env-driven, no default passwords; all forced to change password |
| AUTH-09 | Login rate limiting + lockout | **TESTED** | P1 | `services/auth.py` | `test_phase2_rbac.py` | 5 failures / 15 min window, 15 min lockout (in-process) |
| AUTH-10 | Forced initial password change | **TESTED** | P2 | `services/auth.py`, `api/deps.py`, `components/auth-provider.tsx` | `test_phase2_rbac.py` | API-level gate: only `/auth/me` + `/auth/change-password` allowed until changed |
| AUTH-11 | User deactivate + audit | **TESTED** | P1 | `services/auth.py`, `app/admin/page.tsx` | `test_phase2_rbac.py` | Admin UI toggles `is_active`; every change audited |
| AUTH-12 | Global `/api/v1` authentication gate | **TESTED** | P0 | `api/v1/router.py`, `api/deps.py` | `test_phase2_rbac.py` | Login is the only public path; per-request principal cache |

## C. Dashboards (mandate §5)

| ID | Feature | Status | Priority | Files | Gaps |
|---|---|---|---|---|---|
| UI-01 | Global weekly dashboard | IMPLEMENTED | P0 | `frontend/src/app/page.tsx` | Not category-scoped |
| UI-02 | Cycle workspace (9 tabs) | IMPLEMENTED | P0 | `frontend/src/app/cycles/**` | — |
| UI-03 | Manual inputs screens | IMPLEMENTED | P0 | `frontend/src/app/inputs/**` | — |
| UI-04 | **Discovery management page (restored)** | **IMPLEMENTED** | P0 | `frontend/src/app/discovery/page.tsx` | Restored 2026-11-22 from orphaned components; FT pass |
| UI-05 | **Category-scoped dashboards (AI / Academic)** | **IMPLEMENTED** | P0 | `frontend/src/app/manage/**` | `/manage` + `/manage/[slug]` (10 tabs); real scoped endpoints only; blog/Telegram publishing marked upcoming, no fake buttons |
| UI-06 | **Super Admin dashboard** (system-wide) | **IMPLEMENTED** | P1 | `frontend/src/app/admin/page.tsx` | `/admin` (overview, audit, LLM usage, user CRUD) from real `/admin/*` and `/auth/users` data |
| UI-07 | Visual panel (briefs/assets) | IMPLEMENTED | P1 | `components/visual-panel.tsx` | — |
| UI-08 | Monitoring + trace + tool health views | IMPLEMENTED | P1 | `app/cycles/[cycleId]/monitoring` | — |

## D. Publishing — Blog (mandate §11) — Phase 5 DONE

| ID | Feature | Status | Priority | Files | Tests | Notes |
|---|---|---|---|---|---|---|
| BLOG-01 | **Public blog: list/search/category** | **TESTED** | P0 | `services/blog.py`, `api/v1/blog.py`, `app/blog/page.tsx` | `test_phase5_blog.py` | `/api/v1/public/blog` + `/public/blog/categories`; published-only; `q`/`category` filters; anonymous when `AUTH_ENABLED=true` |
| BLOG-02 | **Public blog: article page (RTL, SEO, related)** | **TESTED** | P0 | `app/blog/[slug]/page.tsx`, `components/blog-shell.tsx` | `test_phase5_blog.py` | Server-rendered; `generateMetadata` (title/description/OpenGraph); related by category; 404 for non-published |
| BLOG-03 | **Blog Studio (edit title/slug/SEO, preview, publish lifecycle)** | **TESTED** | P0 | `app/blog/studio/**`, `api/v1/blog.py` | `test_phase5_blog.py` | DRAFT→IN_REVIEW→APPROVED→SCHEDULED→PUBLISHED; reject→draft; unpublish→draft; cancel-schedule→approved; publish requires APPROVED; edit of published blocked; category-scoped; editor/reviewer guards |
| BLOG-04 | **blog_articles schema (slug/SEO/cover/status)** | **TESTED** | P0 | `models/blog.py`, migration `c5f7a9b1d3e2` | `test_phase5_blog.py` | Unique slug + unique `content_item_id`; article only from APPROVED blog channel; index on (status,published_at) and (category_id,status) |
| BLOG-05 | **Server-side HTML sanitization** | **TESTED** | P0 | `services/sanitizer.py` | `test_phase5_blog.py` | markdown-it (`html: False`) + lxml allowlist; drops script/style/iframe subtree; strips `on*`/`style`; http(s)/relative links only; `rel="noopener noreferrer nofollow"` |
| BLOG-06 | **Scheduled publishing (worker-independent tick)** | **TESTED** | P0 | `services/blog.py` (`publish_due`), `api/v1/blog.py` | `test_phase5_blog.py` | `POST /blog/studio/articles/publish-due`; only `scheduled` rows with due time; audit event per publish; publishing also archives content for duplicate detection (best-effort, never fails the publish) |
| BLOG-07 | **Create from approved content candidates** | **TESTED** | P0 | `services/blog.py` (`candidates`), `app/blog/studio/page.tsx` | `test_phase5_blog.py` | `GET /blog/studio/candidates`: approved blog items without an article; scoped by category |

## E. Publishing — Telegram (mandate §12) — Phase 6 DONE

| ID | Feature | Status | Priority | Files | Tests | Notes |
|---|---|---|---|---|---|---|
| TG-01 | **Bot provider (sendMessage/sendPhoto + caption limits)** | **TESTED** | P0 | `providers/telegram/` | `test_phase6_telegram.py` | Token only via env (`SecretStr`, never logged); 429 → `TelegramRateLimited` with exact `retry_after`; text 4096 / caption 1024 limits enforced by splitting, never oversized sends |
| TG-02 | **Publishing jobs/attempts + idempotency + retry** | **TESTED** | P0 | `models/publishing.py`, `services/telegram_publishing.py` | `test_phase6_telegram.py` | Unique `(content_item_id, channel)` + `idempotency_key`; every attempt recorded with error code/status/duration; exponential backoff (5s×2ⁿ), exact retry_after for 429; terminal `failed` after max attempts |
| TG-03 | **Scheduling (worker-based, browser-independent)** | **TESTED** | P0 | `services/telegram_publishing.py` (`process_due`), `worker.py` | `test_phase6_telegram.py` | Worker tick claims due jobs `FOR UPDATE SKIP LOCKED`; scheduled jobs publish at their time; no-token state leaves jobs queued instead of burning attempts |
| TG-04 | **Publishing policy engine (category×channel)** | **TESTED** | P0 | `models/publishing.py`, `api/v1/publishing.py` | `test_phase6_telegram.py` | Default (no row) = manual + mandatory final approval; `auto_publish=True` queues on approval (never bypasses APPROVED); `enabled=False` refuses queueing |
| TG-05 | **Publish UI (preview, send, schedule, cancel, history)** | **TESTED** | P0 | `app/publishing/page.tsx`, `api/v1/publishing.py` | `test_phase6_telegram.py` | `/publishing`: policy matrix per category, candidates with preview + enqueue + schedule, job list with send-now/cancel/retry, attempts + captured message ids |
| TG-06 | Env names: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNE_USERNAME` (+ standard alias) | **TESTED** | P1 | `core/config.py` | `test_phase6_telegram.py` | `AliasChoices` accepts both; policy `target_channel` overrides the global default |

## F. Observability (mandate §15)

| ID | Feature | Status | Priority | Files | Gaps |
|---|---|---|---|---|---|
| OBS-01 | Structured JSON logs (secret-free) | TESTED | P0 | `core/logging.py` | — |
| OBS-02 | Pipeline trace per workflow + monitoring API | TESTED | P1 | `services/pipeline_trace.py` | — |
| OBS-03 | **OpenTelemetry tracing (spans per request/workflow/LLM/publish, TraceId in logs)** | **TESTED** | P1 | `telemetry.py`, `main.py`, `services/workflows.py`, `worker.py`, `providers/llm/client.py` | Off by default; OTLP/HTTP export optional; no secrets in attributes |
| OBS-04 | **Metrics (workflow duration, queue depth, token usage, publish success)** | **TESTED** | P1 | `telemetry.py` | `cafetadris.workflow.duration`, `.queue.depth`, `.llm.tokens`, `.publishing.sends`; optional Grafana stack (`--profile observability`) |
| OBS-05 | **Error Center + audit browsing UI** | **TESTED** | P1 | `api/v1/admin.py` (`/admin/errors`), `app/admin/errors/page.tsx` | Failed workflows + failed publishing jobs + failure audit events in one admin view; audit browsing in `/admin` since Phase 2 |

## G. Security & Ops

| ID | Feature | Status | Priority | Files | Notes |
|---|---|---|---|---|---|
| SEC-01 | SSRF-safe fetching (scheme/DNS/IP/redirect/size/type/timeout) | TESTED | P0 | `providers/fetch/safe_http.py` | `test_ssrf.py`; phase 10 routes the image-provider probe through the same validator (`test_phase10_hardening.py`) |
| SEC-02 | Upload validation (type allow-list, size, magic bytes, path traversal) | TESTED | P0 | `services/visual.py`, `providers/storage/local.py` | Phase 10: SVG + HTML-disguised-as-PNG rejections regression-tested |
| SEC-03 | Secrets: env-only, never logged/returned | TESTED | P0 | providers + services | `api_key_env_var` pattern; phase 10 adds leak scans over all phase-6..9 read endpoints |
| SEC-04 | **API input validation/sanitization for new surfaces** | **TESTED** (blog) | P0 | `services/sanitizer.py`, `api/v1/blog.py` | Blog HTML sanitized server-side with an allowlist before storage; tests assert no script/iframe/`on*`/`javascript:` |
| SEC-05 | **Global rate limiting** | NOT_STARTED | P2 | Phase 7 | SlowAPI-style, in-process |
| SEC-06 | Prompt-injection boundary (source text is data, never instructions) | TESTED | P0 | `writers/base/writer.py`, `prompts/` | Fixed-file system prompts; injection confined to delimited data sections; `test_phase10_hardening.py` |
| SEC-07 | WCAG 2.2 AA contrast + a11y basics (labels, live regions, table scope) | TESTED | P1 | `globals.css`, `components/ui.tsx`, phase-6..9 pages | 4.5:1 verified for text tokens in both themes; self-referential light-theme vars fixed |
| OPS-01 | Docker Compose (3 services + healthchecks) | IMPLEMENTED | P0 | `docker-compose.yml` | — |
| OPS-02 | Migrations tested up/down | TESTED | P0 | `migrations/versions/` | Single head `e0f1a2b3c4d5` (Phase 7 image-provider admin) |
| OPS-03 | **Backup & recovery doc** | NOT_STARTED | P2 | Phase 7 | pg_dump cron guidance |

## H. Explicitly skipped (with reasons)

| Item | Reason |
|---|---|
| Reddit discovery adapter | Owner decision 2026-11-22: keep SPEC exclusion ("never, per prompt"); revisit on request |
| Multi-agent frameworks (LangGraph/CrewAI) | SPEC/AGENTS: writers are specialized components, not autonomous agents |
| Celery/Redis | Durable DB queue suffices at current scale; interface replaceable |
| Image auto-generation inside content workflow | Human-in-the-loop by design (prompt approval gate) |

---

## Verification snapshot (2026-11-26, after Phase 10 — refactor complete)

- Backend: `pytest -q` → **521 passed in 223.61s** (isolated `cafetadris_test` DB; +20 phase-10 security tests in `test_phase10_hardening.py`)
- Lint: `ruff check app/ tests/` → clean
- Frontend: `npx tsc --noEmit` → clean; `npm run build` → success (routes incl. `/cycles`, `/sources`, `/writer-config`, `/publishing`, `/admin`)
- Migrations: single head `e0f1a2b3c4d5`; runtime settings carry 19 admin-editable keys (schema generated from `LIMIT_BOUNDS`, unknown keys → 422)
- Security guarantees: see `docs/SPEC.md` §15.6 — fixed-file system prompts (injection-proof), SSRF-validated fetch paths incl. the image-provider probe, magic-byte upload checks, secret-leak scans over all admin/observability endpoints
- Accessibility: WCAG-AA text contrast verified programmatically in light + dark themes; `--muted`, badge greens/ambers and the self-referential light-theme alert/border vars fixed
- `.env.example` documents `SEARCH_MAX_CREDITS_PER_RUN` (per-run paid-search budget; 0 disables paid search) and `SOURCE_CACHE_TTL_DAYS` (source cache validity); no secrets in the repo

## Verification snapshot (2026-11-24, after Phase 7)

- Backend: `pytest -q` → **403 passed** (isolated `cafetadris_test` DB; 33 Phase 6 + 14 Phase 7 tests)
- Lint: `ruff check app` + Phase 2/5/6/7 test files → clean
- Frontend: `npm run typecheck` → clean; `npm run build` → success (routes incl. `/login`, `/admin`, `/admin/errors`, `/manage`, `/blog/**`, `/publishing`)
- Migrations: single head `d6a1b3c5e7f9`; Phase 6 migration applied to the dev database
- Auth matrix: admin unrestricted; AI/Academic managers see and mutate only their category; forced password change blocks the API until completed
- Blog guarantees: only `published` articles are public (draft/scheduled 404); publish requires APPROVED; bodies sanitized server-side; public reads need no token while `/blog/studio` stays authenticated and scoped
- Telegram guarantees: only APPROVED telegram items are queued; one job per item (`sent` can never re-queue); policy can automate queueing but never bypasses the approval gate; all sends go through the durable outbox with recorded attempts and captured message ids
- Telemetry guarantees: disabled by default (no SDK, no network); enabled only via `OTEL_ENABLED=true`/OTLP endpoint; spans carry ids/outcomes/token counts — never prompts, bodies, tokens or connection strings; shutdown is reference-counted so an app restart cannot kill another owner's providers

## Phase 10 implementation notes (2026-11-26)

- `tests/test_phase10_hardening.py` (20 tests) is the security regression
  suite: 4 prompt-injection tests, 9 SSRF probe tests (6 parametrized
  rejections + DNS-private + public success + no-network guards), 7 upload
  and secret-leak tests. Paid providers stay mocked; the probe's `httpx.get`
  is replaced so blocked URLs provably never touch the network.
- `_probe_models_endpoint` (phase 7's connectivity test) previously only
  checked the URL scheme — an admin could point a provider at
  `127.0.0.1:8000` or `169.254.169.254`. It now validates through
  `SafeWebFetcher.validate_url` like every other fetch path.
- Light-theme `:root` had self-referential custom properties
  (`--badge-green-border: var(--badge-green-border)` and the three
  `--alert-*-text` twins) which resolve to nothing — the declarations using
  them silently fell back to `currentcolor`/inherited ink. Real light-theme
  literals are now defined; dark theme was already correct.

## Phase 6 implementation notes (2026-11-23)

- **The outbox is the scheduler.** Telegram sends are durable `publishing_jobs` rows; the worker tick (`WorkflowWorker._process_publishing`) and the manual `POST /publishing/process-due` both call `process_due`, so browser tabs are never responsible for sending.
- **Idempotency is structural.** `uq_publishing_jobs_item_channel` plus the "already published" guard make a double-post impossible through the API; `send_now` on a sent job is a no-op returning the same job.
- **Failures are explainable.** Every execution writes a `publishing_attempts` row (error code, HTTP status, duration); 429 keeps the exact `retry_after`, other errors back off exponentially, and a `BusinessRuleError` (permanent) fails immediately without burning retries.
- **Captured messages.** `telegram_messages` stores every message id actually produced (including follow-up chunks of long posts) with a text preview, linked to the content item — the publication reference is `telegram:<channel>:<message_id>`.
- **Never fail the approval.** The auto-enqueue hook in `review_content_item` is best-effort: an outbox error is logged and rolled back, and the human approval decision stands.

## Phase 7 implementation notes (2026-11-24)

- **Off by default, zero overhead.** Without `OTEL_ENABLED`/OTLP endpoint the SDK is never installed — the app runs against the no-op API providers; instrumentation calls degrade to no-ops.
- **Executors swallow failures, spans don't.** Workflow executors persist the FAILED status and return (never raise), so the span wrapper reads the outcome from the workflow row and marks the span ERROR itself — a failed workflow is always visible in the trace.
- **Shutdown is reference-counted.** Each `setup_telemetry` activation holds one shutdown reference; the app lifespan releases only its own, so embedded SDKs (tests, embeddings of the app) are never torn down by an unrelated lifecycle.
- **Trace ⇄ log join.** `JsonFormatter` injects `trace_id`/`span_id` into every log line written inside an active span — grep a log line, open the trace.
- **Error Center is a read model.** `/admin/errors` unions three real sources (failed `workflow_runs`, failed `publishing_jobs`, `%failed%` audit events) with counts; no new tables, no demo data.

## Phase 5 implementation notes (2026-11-23)

- **Lifecycle is explicit.** Transitions live in one table in `BlogService`; every illegal jump is a 422 `BusinessRuleError` with the allowed next states in `details`. `publish_due` is the only automated transition and it only touches `scheduled` rows.
- **Sanitization is the only path to `body_html`.** Both create and update re-render markdown → HTML → allowlist-clean before persistence; the public page renders the stored HTML directly.
- **Public vs studio split.** `/api/v1/public/*` is excluded from the global auth gate (`_PUBLIC_PREFIXES`); studio routes are role-guarded (editor for edits, reviewer for approve/publish) and category-scoped.
- **Publishing archives for duplicate detection.** A successful publish feeds the approved item into the existing vector archive best-effort; an archive failure is rolled back and never blocks publication.
- **Public frontend is server-rendered** for SEO (`generateMetadata`), using `INTERNAL_API_URL` inside containers and `NEXT_PUBLIC_API_URL` for the browser.

## Phase 2 implementation notes (2026-11-22)

- **Scoping policy:** cycle-level operations (create/start cycle, content/quality start, exports) are role-gated only; category-owned reads are filtered by `user_categories`; category-owned mutations assert the entity's category is inside the caller's scope. Cluster `rebuild` stays admin-only because it recomputes the whole platform; `merge`/`split` remain scoped.
- **Global gate:** every `/api/v1` route requires a bearer token when `AUTH_ENABLED=true`, except `/api/v1/auth/login`. The principal is verified once per request and cached on `request.state`.
- **Account lifecycle:** admin-created accounts and seeded accounts carry `must_change_password=true`; until they change it, the API only exposes `/auth/me` and `/auth/change-password`.
- **Admin UI:** `/admin` reads `/admin/overview`, `/admin/audit-events`, `/admin/llm-usage` and `/auth/users`; no demo numbers.
- **Category workspace:** `/manage/[slug]` composes real scoped endpoints for discovery, keywords, inputs, topics, opportunities, approvals, content, quality and publication status.
