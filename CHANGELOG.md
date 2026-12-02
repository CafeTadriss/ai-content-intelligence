# Changelog

All notable changes to CaféTadris are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project uses [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`.
While the product is pre-1.0, a new input module or a breaking contract change
increments `MINOR`, and a fix or internal improvement increments `PATCH`.

## [Unreleased]

### Added (2026-12-02 — content cycle workspace redesign, phases 1–2)

- **Cycle identity**: `discovery_cycles.name` and `description` (migration
  `a3b4c5d6e7f8`) with validation, so the workspace shows a real cycle name
  instead of a date-only identifier.
- **Real cycle overview**: `CycleOverviewService` + `GET /cycles/overview` and
  `GET /cycles/{id}/overview` derive sources, processed sources, opportunities,
  topics, approvals, selections, content, pending human actions, stage and
  progress from persisted rows. No percentage is invented.
- **Cycle workspace shell**: shared `CycleWorkspaceHeader` with real status,
  stage, progress and the operations the backend supports; regrouped
  `CycleTabs`; new `/cycles/[cycleId]` overview with a real pipeline, KPIs,
  pending actions and recent workflow activity.
- **Cycle management list**: `/cycles` now has real summary counters, search,
  status and time filters, a create form (name/description + read-only writer
  settings), and rich real-data cards.
- **Cycle-bound multi-source input**: `input_submissions.cycle_id` (migration
  `b4c5d6e7f8a9`), `cycle_id` on submission create/list, and automatic
  attachment of every successful batch item to the cycle as priority-1 manual
  sources. New `/cycles/[cycleId]/inputs` page reuses `SubmissionComposer`.
- **Cycle opportunities**: new `/cycles/[cycleId]/opportunities` page with real
  cluster cards, score breakdown, member sources, and admin-only merge/split.
- **Topic cards**: `/cycles/[cycleId]/topics` rebuilt around real score
  breakdowns, long-form suitability, filters and summary counters.
- **Automation visibility**: monitoring now shows automation policies read-only
  for non-admins; toggling remains admin-only.
- **Tests**: `tests/test_cycle_overview.py` covers naming, counters, cycle-bound
  submissions and unknown-cycle rejection (531 tests total).
- **Docs**: `docs/integration/ux-redesign-audit.md` tracks phase status.

### Changed (2026-12-02 — content cycle workspace redesign, phases 1–2)

- Removed the header search bar and command palette; the header keeps
  notifications, theme and session controls.
- Toasts now appear at the physical top-left with an upward entry animation.
- Selection/approval progress only renders a target when the writer settings
  actually define one; otherwise the UI shows «تنظیم نشده» instead of a
  fabricated denominator. The category workspace (`/manage/[slug]`) follows the
  same rule, removing the last fallback denominator.
- Category names in approvals, selections, topics and opportunities always use
  the Persian labels, including target categories that have no discovered topic
  yet, so raw slugs never reach the UI.
- Long-form suitability (`high`/`medium`/`low`) is rendered with Persian labels
  in approvals, selections, topic detail and opportunity members.

### Added (2026-12-01 — unified UI/UX integration)

- **Multi-source input submissions**: `InputSubmission` +
  `InputSubmissionItem` models, additive migration
  `f2a3b4c5d6e7_input_submissions`, `InputSubmissionService`, and endpoints
  `POST/GET /inputs/submissions`, `GET /inputs/submissions/{id}`,
  `POST /inputs/submissions/{id}/retry-failed`. Web/YouTube/text/batch/PDF
  ingestion accepts an optional `submission_id`. Each source keeps its own
  status; partial failure never discards successes.
- **Public blog covers**: `cover_url` on `BlogArticlePublic` and
  `GET /public/blog/{slug}/cover`, served only while the article is PUBLISHED.
  Blog cards/article pages render covers and expose Open Graph/Twitter images.
- **Real-data UI**: re-themed design tokens (saffron/teal/charcoal), grouped
  sidebar, new header, real dashboard (KPIs, pipeline, channels, AI/academic
  comparison, attention, activity), multi-source composer, and new pages for
  opportunities, content library, research, visual studio, editorial QC, and
  user management.
- **Shared user administration** component used by both `/admin` and `/users`.
- **Docs**: `docs/integration/*` audit, feature matrix, gap analysis, ADRs, API
  contracts, migration plan, test report, security review, deployment guide,
  implementation status, user/developer guides, and versioning policy.

### Changed (2026-12-01 — unified UI/UX integration)

- Brand logo applied across the login screen, app sidebar, header breadcrumb,
  public blog shell, and favicon.
- Login screen rebuilt as a polished two-panel layout with gradient accents,
  icon-backed fields, password visibility toggle, Caps Lock hint, and clearer
  Persian copy (the `admin` placeholder was removed).
- Login screen uses the new split layout and design tokens.
- `lucide-react@^0.546.0` added for the approved icon language.
- No runtime mock data remains in the product UI.

### Fixed (2026-12-01 — unified UI/UX integration)

- Public blog cover URLs resolve against the browser-facing API origin instead
  of the frontend origin (fixes broken images and OG metadata).

### Added (2026-11-24 — Phase 7: observability)

- **OpenTelemetry module** (`app/telemetry.py`): idempotent SDK setup, off by
  default; enabled via `OTEL_ENABLED=true` or `OTEL_EXPORTER_OTLP_ENDPOINT`
  (OTLP/HTTP). Reference-counted shutdown so an app lifecycle never tears down
  a provider installed by another owner. Test injection points
  (`span_processor`/`metric_reader`) and a `reset_telemetry` test hook.
- **Spans**: one server span per HTTP request (`http.request`, `/health*`
  skipped), one span per workflow execution (`workflow.<type>` — the outcome is
  read from the persisted row because executors swallow failures), the worker
  poll (`worker.poll`), each LLM call (`llm.generate` with prompt/attempt/
  token attributes) and each Telegram publish (`publishing.execute`).
- **Metrics**: `cafetadris.workflow.duration` (histogram, by type + ok),
  `cafetadris.queue.depth` (gauge: workflows + publishing), `cafetadris.llm.tokens`
  (counter: provider/model/prompt × input/output) and `cafetadris.publishing.sends`
  (counter: channel × sent/failed).
- **Trace context in logs**: the JSON formatter injects `trace_id`/`span_id`
  into every line written inside an active span.
- **Error Center**: `GET /api/v1/admin/errors` unions failed workflow runs,
  failed publishing jobs and failure audit events (with counts); admin-only,
  category-scoped managers are refused. New `/admin/errors` page linked from
  the admin dashboard.
- **Optional observability stack**: `docker compose --profile observability up`
  brings up the OTel collector (traces → Tempo, metrics → Prometheus scrape),
  Tempo, Prometheus and a pre-provisioned Grafana.
- `OTEL_*` environment variables documented in `.env.example` and
  `docs/operations/configuration.md`.
- 14 Phase 7 tests (403 total green); `ruff`, `typecheck`, `build` clean.

### Added (2026-11-23 — Phase 6: Telegram publishing)

- **Publishing schema** (migration `d6a1b3c5e7f9`): `publishing_policies`
  (per category×channel), durable `publishing_jobs` outbox (unique per content
  item×channel + idempotency key), `publishing_attempts` log and
  `telegram_messages` capture.
- **Telegram provider** (`providers/telegram/`): `sendMessage`/`sendPhoto`
  adapter over the Bot API; HTTP 429 raises `TelegramRateLimited` with the
  exact `retry_after`; the bot token is read from the environment as a secret
  and never logged. In-memory `FakeTelegramClient` for tests.
- **Limits and splitting**: messages split at 4096 characters on paragraph
  boundaries; photo captions capped at 1024 with the remainder sent as
  follow-up messages. The API never receives an oversized payload.
- **Policy engine**: no policy row means manual publishing with mandatory final
  approval; `auto_publish=True` queues a job automatically when a reviewer
  approves (the APPROVED gate is never bypassed); `enabled=False` refuses
  queueing. Per-category target channel overrides
  `TELEGRAM_CHANNEL_USERNAME` (both env spellings accepted).
- **Durable scheduling**: pending/scheduled jobs are claimed by the worker
  (`FOR UPDATE SKIP LOCKED`) on every poll; `send_now` executes synchronously;
  failures back off exponentially (5s×2ⁿ), rate limits wait exactly as told,
  and jobs become terminally `failed` after the configured attempts.
- **Idempotency**: one job per content item×channel; re-enqueue returns the
  existing job; sent jobs can never be queued or sent again.
- **Publishing API** `/api/v1/publishing/**`: policy matrix, ready-to-send
  candidates, preview, enqueue (optionally scheduled), job list/detail with
  attempts and captured messages, cancel/retry/send-now/process-due — all
  category-scoped and role-guarded (editor queues, reviewer-or-editor sends).
- **Publishing UI** `/publishing`: policy matrix per category, candidates with
  preview, queue and schedule, job history with status, attempts, message ids
  and actions (send/cancel/retry/process-due).
- Worker integration: `WorkflowWorker` drains the publishing outbox on every
  poll in an isolated session — a publishing crash can never block workflows.
- 32 Phase 6 tests (388 total green); `ruff`, `typecheck`, `build` clean.

### Added (2026-11-23 — Phase 5: blog platform)

- **Blog articles** (migration `c5f7a9b1d3e2`): `blog_articles` with unique slug
  and one article per content item, SEO fields, cover asset and explicit
  lifecycle `draft → in_review → approved → scheduled → published`.
- **Public blog API** under `/api/v1/public/blog`: index with search and
  category filter, category counts, article by slug and related articles.
  Only `published` rows are ever returned; drafts and scheduled articles are
  indistinguishable from unknown slugs (404). These routes are excluded from
  the global bearer-token gate.
- **Blog Studio API**: create from approved blog content candidates, edit
  title/slug/excerpt/meta/body, submit, approve, reject, schedule,
  cancel-schedule, publish, unpublish and `publish-due`; editor for edits,
  reviewer for approve/publish, category-scoped reads and mutations.
- **Server-side HTML sanitization** (`services/sanitizer.py`): markdown-it with
  raw HTML disabled, then an lxml allowlist that drops `script`/`style`/`iframe`
  subtrees, strips `on*`/`style` attributes and restricts URLs to http(s),
  relative and anchor links. `body_html` is re-sanitized on every body change.
- **Public frontend** (server-rendered for SEO): `/blog` (search, category
  filter, cards), `/blog/[slug]` (`generateMetadata`, OpenGraph, related
  articles) and a public shell with no session requirement.
- **Blog Studio UI**: `/blog/studio` (filters, lifecycle actions, candidates,
  publish-due) and `/blog/studio/[id]` (editor, schedule control, sanitized
  preview of the saved version); role-aware sidebar links.
- `INTERNAL_API_URL` documented and wired for server-side fetches inside
  docker-compose.
- 16 Phase 5 tests (356 total green); `ruff`, `typecheck` and `build` clean.

### Added (2026-11-22 — Phase 2: authentication, RBAC and dashboards)

- **Category-scoped RBAC** (migration `b1c2d3e4f5a6`): `users.must_change_password`
  and `user_categories`; scoped reads filter by the caller's categories and
  scoped mutations assert entity ownership. Cycle-level operations stay
  role-gated; cluster `rebuild` stays admin-only.
- **Global API gate**: every `/api/v1` route now requires a bearer token when
  `AUTH_ENABLED=true` (only `/auth/login` is public), with a per-request
  principal cache.
- **Account governance**: login rate limiting/lockout, forced password change
  (API-enforced), admin user CRUD with role/scope changes and audited password
  resets, and env-driven seeding of the three initial roles.
- **Super Admin dashboard** (`/admin`): real overview aggregates, audit-event
  browsing, LLM usage/cost and user management.
- **Category workspace** (`/manage`, `/manage/[slug]`): ten real-data tabs
  (overview, discovery, keywords, inputs, topics, opportunities, approvals,
  content, quality, publishing status) using only scoped endpoints.
- **Auth UI**: `/login`, bearer-token attachment, 401 → `/login?next=…`,
  role-aware sidebar with user block and logout, forced-password-change screen.
- Authenticated exports/images: `apiDownload` for protected files and
  `AuthenticatedImage` for generated assets.

### Added (2026-11-22 — product-level documentation & stabilization)

- Phase 0 repository audit (`docs/audit-report.md`): verified stack, capabilities,
  gaps, risks and owner decisions (Reddit skipped; publishing default = final
  approval; Telegram env spelling kept with alias; SPEC.md authoritative).
- Structured documentation set under `docs/` (architecture, workflows, operations,
  testing, roadmap) with `docs/README.md` map and `docs/PROJECT_STATUS.md`
  feature tracker.
- `app.auth_cli` (`python -m app.auth_cli bootstrap|create-user`): idempotent,
  env-first first-admin bootstrap — closes the auth chicken-and-egg; the
  startup lifespan also auto-bootstraps from `AUTH_BOOTSTRAP_ADMIN_*` when set.
- Restored the `/discovery` management page (settings, runs, schedule, RSS feeds)
  from orphaned components and re-added the sidebar link (regression from 0055ab3).

### Fixed

- Removed a leaked YouTube API key from `README.md` (secrets are never tracked).
- Test suite hermeticity: `tests/conftest.py` now neutralizes `IMAGE_API_KEY`,
  `IMAGE_PROVIDER_BASE_URL` and `IMAGE_MODEL_NAME` (with the existing
  `YOUTUBE_API_KEY`), so the "no provider" tests never hit real HTTP.
- Untracked `backend/var/` runtime storage artifacts and gitignored them.

## [0.3.0] - 2026-11-15

### Added

- Frontend manual-input screens: `/inputs` (four tabs, result panel, filtered
  recent-sources table) and `/inputs/[sourceId]` (contract detail, extracted
  text, discovery context, retry for manual web/YouTube sources).
- Sidebar group «ورودی منابع» and dashboard input-source counters
  (manual vs automated, per type, failed).
- Automated-discovery UI (`/discovery`): per-category settings, source toggles,
  schedule, run trigger with polling, run history and RSS feed management.

### Changed

- README documents the input modules, their configuration variables and the
  full `/inputs` + `/discovery` API surface.
- `docs/IMPLEMENTATION_PLAN.md` records milestones IM1–IM5, the new tables,
  input-specific testing strategy and a 2026-11-15 verification snapshot.

### Fixed

- Added a reload of RSS feed state after a discovery run so feed status and
  failure counters are not stale.
- Added a manual refresh action to run history for runs started through
  `run-due`, which are not polled by the UI.
- Returned the recent-sources table to page 1 after a successful ingest so the
  new row is visible.

### Internal

- Legacy test files were reformatted and lint-autofixed; `ruff check app tests`
  and `ruff format --check app tests` are clean.
- Backend suite: 213 tests. Frontend: `typecheck` and production `build` pass.

## [0.2.0] - 2026-11-15

### Added

- Shared Input Contract (`app/schemas/input_contract.py`) delivered by every
  manual and automated source to downstream modules.
- Manual input for web URLs, YouTube URLs, free text (single and batch) and PDF
  uploads, with provider adapters for SSRF-safe fetching, OpenGraph/JSON-LD
  metadata, YouTube Data API v3 + oEmbed, and PDF text extraction.
- Automated discovery for YouTube Latest, YouTube Popular, web search and RSS,
  including per-category settings, keyword grouping, run orchestration,
  schedule calculation, run history and RSS feed CRUD.
- API surface: `/api/v1/inputs/*` (9 paths) and `/api/v1/discovery/*` (11 paths).
- Deduplication keys per source type and manual-over-automated promotion that
  preserves discovery history and resets the row to `pending`.
- Alembic migration `b8f2c5d9a104` (`input_sources`,
  `category_discovery_settings`, `rss_feeds`, `source_discovery_runs`).
- Opt-in in-process discovery scheduler (`DISCOVERY_SCHEDULER_ENABLED=false`)
  plus a deterministic `POST /discovery/schedule/run-due` entry point.
- Seed defaults for per-category discovery settings (idempotent).
- Offline, deterministic test coverage for the new modules (213 backend tests).

### Changed

- `SafeWebFetcher` accepts per-call extra headers and content-type allowlists
  and exposes ETag/Last-Modified/content-type metadata (backward compatible).
- YouTube provider adds `search.list` support and cumulative quota accounting.
- Keyword repository gains a scoped, SQL-filtered category query.

### Security

- All outbound fetching remains SSRF-protected (scheme, DNS/IP, redirects,
  size, timeout and content-type checks).
- The YouTube API key is never logged or returned; errors use stable codes.

## [0.1.0] - 2026-11-13

### Added

- Initial CaféTadris platform: categories, keywords, courses, discovery cycles,
  topic approval, Reels/long-form selections, research briefs, four content
  writers, deterministic quality control, export and writer configuration.
- PostgreSQL schema with Alembic, idempotent seed data, Docker Compose stack.
- Next.js App Router frontend with Persian RTL UI for all SPEC screens.
