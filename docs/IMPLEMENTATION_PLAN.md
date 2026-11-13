# CaféTadris — Implementation Plan

Status: living document, updated after every milestone.
Source of truth: `docs/SPEC.md` and `docs/AGENTS.md`.

## 1. Current repository state

The repository contained only `docs/SPEC.md` and `docs/AGENTS.md` before implementation.
There was no existing application code to preserve. The implementation follows the
suggested repository layout in SPEC.md section 17.

## 2. Architecture decisions

| Decision | Rationale |
|---|---|
| Modular monolith, domain-oriented packages | Required by SPEC/AGENTS; one deployable backend. |
| UUID primary keys | Stable public identifiers, safe for external links/exports. |
| PostgreSQL + SQLAlchemy 2.x + Alembic | Required stack; JSONB used only for provider metadata and structured LLM output. |
| Explicit workflow status columns | Required; no boolean flags for workflow progression. |
| Repository + service layers | Keeps API handlers thin and business rules testable without HTTP. |
| Provider protocols for search, extraction, LLM | Keeps vendor code out of business services. |
| File-based, versioned prompt templates | Satisfies prompt versioning without embedding prompts in Python functions; `PromptTemplate` rows mirror registered versions for traceability and the writer-config UI. |
| Persisted in-process background runner | SPEC 9.8 explicitly allows a simple persisted mechanism; no Celery/Redis. Workflow rows survive restarts, and the runner is replaceable by a queue. |
| Mock LLM provider for local/dev/test | Allows deterministic full-cycle verification without a paid API key. Production selects an OpenAI-compatible provider through environment config. |
| No authentication in MVP | Not in SPEC; the platform is internal. All review actions require a reviewer identifier for auditability. |
| Docker Compose for backend, frontend, PostgreSQL | Required, with health checks and a persistent volume. |

### Business invariants

- Discovery targets 30 AI + 30 Academic candidates; shortages are reported, never fabricated.
- Approval requires exactly 15 AI + 15 Academic approved topics.
- Reels selection requires exactly 7 AI + 7 Academic.
- Long-form selection requires exactly 7 AI + 7 Academic and is the only source of Blog/YouTube topics.
- Every approved topic gets exactly one Telegram content item.
- Expected final output: 30 Telegram + 14 Reels + 14 Blog + 14 YouTube = 72.
- Generation tasks are derived from selection state; callers cannot request "30 blogs".
- All generation is idempotent via uniqueness constraints and workflow guards.

## 3. Milestones

### M1 — Foundation
- Backend package, settings, structured logging, error envelope.
- SQLAlchemy engine/session, base model mixins.
- Alembic environment and initial migration.
- `/health`, `/health/live`, `/health/ready`.
- Next.js App Router shell with strict TypeScript, layout and dashboard shell.
- Docker Compose, Dockerfiles, `.env.example`, README, Makefile.
- Pytest bootstrap and health tests.
- Acceptance: migrations run; backend starts and connects to PostgreSQL; frontend builds and starts; health endpoints return success; tests pass; Compose config validates.

### M2 — Initial data
- Category, Keyword, Course models and migration.
- Category/keyword/course management services and `/api/v1` endpoints.
- Idempotent seed command: 2 categories, 31 AI keywords, 27 Academic keywords, 17 courses.
- Management UI for keywords, categories, courses.
- Acceptance: seed re-run leaves row counts unchanged; API CRUD works; tests pass.

### M3 — Discovery
- Search provider interface + DuckDuckGo adapter (with HTML fallback).
- Discovery cycle model/API; persisted workflow runner.
- Keyword-driven search, normalization, dedupe, candidate persistence, shortage reporting.
- Scoring service with configurable weights, recommendation reasons, angle, long-form suitability.
- Discovery and cycle UI.
- Acceptance: mocked discovery yields 30/30 candidates; re-run does not duplicate; shortage is reported; scoring is deterministic and tested.

### M4 — Approval
- Topic approval service/API with persisted decisions.
- Strict 15/15 category validation, dry-run validation endpoint, approval status.
- Approval UI with scoring details and source links.
- Acceptance: invalid distributions rejected; exactly 15/15 accepted; only approved topics proceed.

### M5 — Selections
- Draft save / validate / submit for Reels and Long-form.
- Independent selection records, 7/7 validation, submitted-state enforcement.
- Reels and Long-form UIs, explicitly explaining shared Blog/YouTube selection.
- Acceptance: independent selections; cannot cross-contaminate; exactly 14 each; tests cover shared selection.

### M6 — Research
- SSRF guard: scheme, DNS/IP validation, redirect revalidation, timeout, size and content-type limits.
- Trafilatura extractor + BeautifulSoup fallback.
- Research orchestration, source persistence, partial failure handling.
- Structured Research Brief builder and versioning; reusable per topic.
- Research UI and brief rendering.
- Acceptance: brief validates; sources traceable; failed sources do not lose collected data; re-run is idempotent.

### M7 — Content production
- Provider-independent LLM layer (OpenAI-compatible + mock), retries, usage tracking.
- Four writers with separate prompts, schemas, validators and guidelines.
- Generation task derivation: 30 Telegram, 14 Reels, 14 Blog, 14 YouTube.
- Content package/item persistence and pipeline UI.
- Acceptance: full mocked cycle produces exactly 72 items; separate channel schemas validated; invalid output rejected.

### M8 — QC and review
- Deterministic QC: guideline/template/research fidelity/duplicate/URL checks.
- Persian language and channel-specific checks; academic safety checks.
- Human review transitions, editing, export (JSON/Markdown/CSV).
- Quality review UI and content editor.
- Acceptance: QC detects missing sources/unsupported URLs/duplicates; review transitions validate; exports work.

### M9 — Final verification
- End-to-end test: 60 discovered → 30 approved → 14+14 selected → research → 72 content items.
- Migration verification, seed verification, Docker config validation, frontend build/typecheck.
- Update README and this plan; production-readiness report.
- Acceptance: all automated tests green; Compose stack documented; every SPEC Definition-of-Done item represented.

## 4. Database sequence

1. `categories`, `keywords`, `courses` (M2).
2. `discovery_cycles`, `topics`, `topic_sources` (M3).
3. `topic_approvals` (M4).
4. `content_selections` (M5).
5. `research_runs`, `research_sources`, `research_briefs` (M6).
6. `prompt_templates`, `content_packages`, `content_items` (M7).
7. `quality_checks` (M8).
8. `workflow_runs` (M3, used from M3 onward).

A single initial migration is acceptable because the schema is introduced as one coherent baseline; subsequent changes use new migrations.

## 5. Testing strategy

- Unit: normalization, scoring, approval/selection invariants, SSRF guard, brief validation, writer schemas/validators, QC, state transitions.
- Integration: PostgreSQL persistence, Alembic upgrade/downgrade, mocked search/extraction/LLM, API contracts, idempotent re-runs.
- End-to-end (backend): complete weekly cycle → exactly 72 content items, 30 Telegram, 14 per other channel.
- Frontend: strict TypeScript + production build; critical flows share one typed API client.

## 6. Acceptance criteria (MVP)

1. Compose configuration includes backend, frontend, PostgreSQL with health checks.
2. Alembic migration creates the complete schema.
3. Seed is idempotent and matches SPEC counts (2/31/27/17).
4. Discovery targets 60 (30/30) and reports shortages.
5. Approval enforces 15/15.
6. Reels and Long-form each enforce 7/7 independently.
7. Blog and YouTube always receive identical topic IDs.
8. All 30 approved topics receive Telegram items.
9. Four writers produce structured Persian outputs from the Research Brief.
10. QC results persist and human review/editing/export work.
11. Full cycle produces exactly 72 content items.
12. All automated tests pass; frontend typechecks and builds.

## 7. Verification snapshot (2026-11-11)

- **Backend tests:** `30 passed` (rules, API, SSRF, writers, content generation, weekly E2E, migrations/seed).
- **Lint/format:** `ruff check app` and `ruff format --check app` pass on 109 files.
- **Frontend:** `npm run typecheck` and `npm run build` pass; all 16 routes compile (15 SPEC screens plus a separate topic list route).
- **Compose:** `docker compose config` validates; services `db`, `backend`, `frontend` resolve with health checks.
- **Runtime smoke test:** backend on a local PostgreSQL instance plus `next dev`; dashboard, discovery, topics, topic detail, approvals, both selections, research, content packages/editor, quality, categories, keywords, courses and writer configuration render without client errors.
- **Docker runtime:** not executed in this environment because the Docker socket is not accessible to the user session; native PostgreSQL, backend tests, frontend production build and Compose config are the verification path.

### Frontend screen map

| SPEC screen | Route |
|---|---|
| Dashboard | `/` |
| Keyword Management | `/keywords` |
| Category Management | `/categories` |
| Discovery Cycles | `/cycles` |
| Topic Discovery | `/cycles/[cycleId]/discovery` and `/cycles/[cycleId]/topics` |
| Topic Details | `/cycles/[cycleId]/topics/[topicId]` |
| Topic Approval | `/cycles/[cycleId]/approvals` |
| Reels Selection | `/cycles/[cycleId]/selections/reels` |
| Long-form Selection | `/cycles/[cycleId]/selections/long-form` |
| Research Brief | `/cycles/[cycleId]/research` |
| Content Packages | `/cycles/[cycleId]/content` |
| Content Editor | `/cycles/[cycleId]/content/[itemId]` |
| Quality Review | `/cycles/[cycleId]/quality` |
| Course Catalog | `/courses` |
| Writer Configuration | `/writer-config` |
