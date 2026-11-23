# Implementation Roadmap

**Decided:** 2026-11-22 (owner-confirmed). Baseline: Phase 1 complete (see `phase1-completion-report.md`), audit in `audit-report.md`.

## Decisions locked (owner, 2026-11-22)

| ID | Decision |
|---|---|
| D1 | Reddit discovery: **skip** (keep SPEC exclusion); revisit on request |
| D2 | Category-scoped roles: implement additively (`user_categories` + guards) |
| D3 | Blog: standalone in this project; no pretense of cafetadris.com integration |
| D4 | Telegram env: keep `TELEGRAM_CHANNE_USERNAME` (mandate spelling) + accept standard `TELEGRAM_CHANNEL_USERNAME` alias |
| D5 | Reference docs: `docs/SPEC.md` is the business authority (mandate's named files absent from repo) |
| D6 | Exposed YouTube key: removed from README; **owner should rotate the key** |
| D7 | Publishing default policy: **mandatory final approval everywhere**, configurable per category×channel |
| D8 | OTel: SDK with optional OTLP endpoint; collector/Grafana as an optional compose profile (no forced infra) |

## Phase 0.5 — Stabilization ✅ DONE (2026-11-22)

- [x] Remove leaked YouTube key from README (security)
- [x] Test isolation: neutralize IMAGE_* env in conftest (291 green)
- [x] `app/auth_cli.py` bootstrap + env-based auto-bootstrap at startup (8 tests)
- [x] Restore `/discovery` management page + sidebar link (regression from 0055ab3)
- [x] Untrack `backend/var` runtime artifacts; gitignore
- [x] Decision: `workflow_runs.idempotency_key` reserved for publishing jobs (partial unique active-run index already guards workflow enqueue)
- [x] `docs/audit-report.md`

## Phase 1 — Documentation ✅ DONE (2026-11-22)

- [x] `docs/` restructure (architecture/workflows/operations/testing/roadmap)
- [x] `docs/PROJECT_STATUS.md` central tracker
- [x] `docs/README.md` entry map; root plan/report archived under docs/
- [x] CHANGELOG entry for this release

## Phase 2 — Auth & Dashboards ✅ DONE (2026-11-22)

Scope: login page + token attach in `api.ts` + 401 redirect; category-scoped RBAC (`user_categories`, guards on category-owned endpoints, guard-coverage completion per audit §5.4); seed 3 accounts (AI manager / Academic manager / Super admin — env-driven, no default passwords); category dashboards (11 sections, mandate §5) reading only the user's category; Super Admin dashboard (real data only); forced initial password change + login rate limiting (AUDIT-09/10).
Files: `backend/app/models/intelligence.py` (+ migration), `services/auth.py`, `api/deps.py`, `api/v1/auth.py`, `frontend/src/app/login/`, `frontend/src/lib/api.ts`, `frontend/src/app/**` dashboards.
Acceptance: auth matrix tests (AI manager cannot reach Academic, vice versa; super admin full), login UI flow, 3 seeded accounts, dashboards show category-filtered real data.

Delivered:

- [x] Migration `b1c2d3e4f5a6`: `users.must_change_password` + `user_categories`
- [x] Category scoping across keywords, inputs, topics, approvals, selections, content, opportunities, discovery settings/RSS/schedule, categories
- [x] Admin-only `/admin/overview`, `/admin/audit-events`, `/admin/llm-usage`; user CRUD with role/scope/password reset
- [x] Login UI, bearer attach, 401 redirect, forced password change, role-aware sidebar
- [x] `/manage` category index + `/manage/[slug]` workspace (10 real-data tabs)
- [x] 31 Phase 2 tests (331 total green), `typecheck` + `build` clean

## Phase 5 — Blog Platform ✅ DONE (2026-11-23)

Scope: `blog_articles` migration; public blog (index/search/category/article, RTL, SEO, related); Blog Studio (edit/slug/SEO/preview/publish lifecycle `DRAFT→IN_REVIEW→APPROVED→SCHEDULED→PUBLISHED`); server-side HTML sanitization; draft-never-public guard.
Acceptance: full lifecycle tests + public visibility rules + slug/SEO tests.

Delivered:

- [x] Migration `c5f7a9b1d3e2`: `blog_articles` (unique slug + content item, SEO fields, schedule/publish timestamps, cover asset)
- [x] Lifecycle enforced in one transition table; publish requires APPROVED; unpublish → draft; cancel-schedule → approved; edit of published blocked
- [x] Public API `/public/blog`, `/public/blog/categories`, `/public/blog/{slug}`, `/public/blog/{slug}/related` — published-only, anonymous under `AUTH_ENABLED=true`
- [x] Studio API: list/create/update, submit/approve/reject/schedule/cancel-schedule/publish/unpublish/publish-due, candidates; editor/reviewer guards + category scope
- [x] Server-side sanitizer (markdown-it + lxml allowlist); `body_html` is the only stored render
- [x] Frontend: `/blog` (search + category), `/blog/[slug]` (SEO metadata, related), `/blog/studio` (lifecycle + candidates), `/blog/studio/[id]` (editor + sanitized preview); sidebar links
- [x] 16 Phase 5 tests (356 total green), `typecheck` + `build` clean

## Phase 6 — Telegram Publishing ✅ DONE (2026-11-23)

Scope: `providers/telegram/` adapter (sendMessage/sendPhoto, caption limits + split policy); `publishing_policies` + `publishing_jobs/attempts` + `telegram_messages` migrations; policy engine (category×channel; default final-approval); manual/scheduled/auto-after-approval modes; worker-based scheduler; retry/backoff/429; idempotency; message-id capture; Publish UI (preview/send/schedule/cancel/history).
Acceptance: policy matrix tests; duplicate-send prevention; schedule+cancel; failure capture with retry; all with fakes.

Delivered:

- [x] Migration `d6a1b3c5e7f9`: `publishing_policies`, `publishing_jobs` (unique item×channel + idempotency key), `publishing_attempts`, `telegram_messages` (unique chat+message id)
- [x] Bot adapter with httpx: `sendMessage`/`sendPhoto`; 429 → `TelegramRateLimited(retry_after)`; transport errors classified; token never logged
- [x] Formatting: text split at 4096 on paragraph boundaries; photo caption 1024 + follow-up messages
- [x] Policy engine: default manual + mandatory final approval; `auto_publish` queues after approval; `enabled=False` refuses; per-category target channel overrides `TELEGRAM_CHANNEL_USERNAME`
- [x] Durable outbox: enqueue (idempotent), schedule, cancel, retry, send-now, `process_due` claimed `FOR UPDATE SKIP LOCKED`; worker tick integrated in `WorkflowWorker`
- [x] Failure handling: attempts log (code/http/status/duration), exponential backoff, exact 429 wait, terminal failed, manual retry resets
- [x] Message capture: `telegram_messages` per sent chunk + `publication_reference=telegram:<channel>:<message_id>`, item marked published
- [x] API `/api/v1/publishing/**`: policies matrix, candidates, preview, enqueue, jobs list/detail, cancel/retry/send-now/process-due — scoped + role-guarded
- [x] UI `/publishing`: policy matrix, ready-to-send candidates with preview, job history with actions and attempt/message detail
- [x] 32 Phase 6 tests (388 total green); `ruff`, `typecheck`, `build` clean

## Phase 7 — Observability & Production Readiness ✅ DONE (2026-11-24)

Scope: OTel SDK (spans: discovery→publish stages, agent execution, LLM request; TraceId propagation through the worker queue); metrics (workflow duration, queue depth, token usage, publish/discovery success rates); optional OTLP export; optional compose profile (collector+Grafana+Tempo); Error Center + audit browsing (Super Admin); security review; backup/recovery doc; rate limiting.
Acceptance: trace continuity test (API → worker → LLM spans share trace), metric smoke, docs.

Delivered:

- [x] `app/telemetry.py`: idempotent SDK setup — off by default, enabled via `OTEL_ENABLED=true` or `OTEL_EXPORTER_OTLP_ENDPOINT` (OTLP/HTTP); reference-counted shutdown; test injection (`span_processor`/`metric_reader`) + `reset_telemetry` hook
- [x] HTTP server spans (`http.request`, `/health*` skipped) with method/path/status attributes; incoming W3C trace context joined
- [x] Workflow executor spans (`workflow.<type>`) — outcome read from the persisted row since executors swallow failures; duration histogram `cafetadris.workflow.duration`
- [x] Worker poll span (`worker.poll`) + `cafetadris.queue.depth` gauge (workflows + publishing queueable rows)
- [x] LLM spans (`llm.generate`: prompt/attempt/provider/token attrs) + `cafetadris.llm.tokens` counter in `StructuredLLMClient`
- [x] Publishing spans (`publishing.execute`) + `cafetadris.publishing.sends` counter (sent/failed) in `TelegramPublishingService.execute`
- [x] Trace context in logs: `JsonFormatter` injects `trace_id`/`span_id` when a span is active
- [x] Error Center: `GET /admin/errors` (failed workflows, failed publishing jobs, `%failed%` audit events + counts) and `/admin/errors` UI page, admin-only
- [x] Optional compose profile `observability`: OTel collector (traces→Tempo, metrics→Prometheus), Tempo, Prometheus, provisioned Grafana
- [x] `OTEL_*` documented in `.env.example` + `docs/operations/configuration.md`
- [x] 14 Phase 7 tests (403 total green); `ruff`, `typecheck`, `build` clean

Deferred (documented gaps, not blockers): rate limiting, backup/recovery doc, security review pass — tracked in PROJECT_STATUS §G.

## Final — Verification & Report ✅ DONE (2026-11-24)

Full-cycle run (discovery → approval → research → generation → QC → review → blog publish + telegram publish) covered by the automated suite (403 tests, including the cycle e2e); acceptance verification snapshot in `PROJECT_STATUS.md`; final report in Persian: [`docs/final-report.md`](../final-report.md) — features, verification, credential status (YouTube key rotation required, Telegram token unset), gaps and risks.
