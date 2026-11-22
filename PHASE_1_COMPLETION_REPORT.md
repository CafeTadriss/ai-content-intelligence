# CaféTadris — Phase 1 Completion Report

**Date:** 2026-11-20
**Phase:** 1 of 2 (AI Content Intelligence & Production System)
**Status:** Complete — all backend tests pass, frontend builds; pending human review.

---

## 1. Executive Summary

Phase 1 turns the existing CaféTadris stack (FastAPI + Next.js + PostgreSQL/pgvector) into a governed content pipeline with human approval gates at every boundary that matters: topic approval before Deep Research, prompt approval before image generation, review before export, and explicit confirmation before publication. All LLM output is truncated-aware, all decisions are audited, and workflow execution is durable.

**Verification:** `pytest -q` → **290 passed** (222 pre-existing + 51 new Phase 1 tests + 17 post-review fixes), `ruff check app` clean, `npm run typecheck` clean, `npm run build` successful.

---

## 1b. Post-Review Fixes (2026-11-20, second pass)

Three issues found during live Docker testing were fixed:

1. **Research sources were effectively only DuckDuckGo.** `ResearchService._gather_candidates` now collects candidates from every configured tool, in priority order: the topic's own discovery sources → the category's enabled RSS feeds (scored against the topic's title/keyword tokens, only relevant entries become candidates) → YouTube Data API search (`YOUTUBE_API_KEY`; silently skipped when unset, failures isolated) → the general web search provider. All origins are deduplicated by URL and the total stays capped by `research_sources_per_topic`; each persisted source keeps `origin` + provider provenance (`research_rss`, `research_youtube`, `research_search`, `topic_discovery`). Tests: `tests/test_phase1_research_sources.py`.
2. **No way to set image API key / base URL / model.** The visual pipeline now reads its provider from the environment first: with no active DB row, `IMAGE_API_KEY` (plus optional `IMAGE_PROVIDER_BASE_URL` and `IMAGE_MODEL_NAME`) drive generation — both from the process environment and from the `.env` deployment file (injected into the backend container via `env_file`). The raw key is still never stored in the DB, echoed in responses, or logged. Additionally the پیکربندی page now has a «تنظیمات تولید تصویر» section to create/update/activate OpenAI-compatible provider rows (key referenced by env-var name only). Tests: `tests/test_phase1_runtime_targets.py`.
3. **Content packages ignored lowered writer-config numbers.** Planning and packages no longer demand the default counts: `WorkflowService.enqueue_research`, `ApprovalService.validate`, `SelectionService.validate` and `ContentGenerationService.build_plan` treat targets as goals (warnings, not blockers), generate for the actual approved batch and submitted selections, skip channels without selections, and `_expected_counts` / the packages progress view derive from real state instead of defaults. Tests: `tests/test_phase1_runtime_targets.py`.

Also: the test suite now forces an empty `YOUTUBE_API_KEY` in `tests/conftest.py` so integration tests never call the network even when the repo `.env` carries a live key.

---

## 2. What Was Implemented (per stage)

### Stage 1 — Data Foundation
- Single additive Alembic migration `e8f1a2b3c4d5_phase1_intelligence.py`: `topic_clusters`, `audit_events`, `users`, `image_provider_configs`, `image_guidelines`, `visual_briefs`, `image_assets`, `content_plans`, `content_revisions`; new columns on `topics`, `workflow_runs`, `research_briefs`, `content_items`.
- New enums: `TopicStatus.DEFERRED`, `ClusterStatus`, `UserRole`, `VisualBriefStatus`, `ImageAssetSource`, `ContentReviewDecision` (existing).
- `audit_events` records every human decision and system action (actor, entity, details).
- Verified upgrade → downgrade → re-upgrade on the isolated test DB; single head.

### Stage 2 — Durable Workflow Execution
- `workflow_execution_mode` setting: `background` (default, dev/test — keeps zero-infrastructure DX) or `worker` (production).
- Queue semantics on `workflow_runs`: atomic claim (`FOR UPDATE SKIP LOCKED`), heartbeat, graceful release, stale-lease recovery with bounded attempts (run is **failed**, never loops, after the ceiling).
- `app/worker.py`: `WorkflowWorker` + CLI (`python -m app.worker`, `--once`, `--interval`, embedded option). `GET /api/v1/workflows/queue` exposes queue stats. Lifespan skips legacy recovery in worker mode.
- All workflow start endpoints dispatch through `services/dispatch.py`; the mode is configuration, never per-request.

### Stage 3 — Topic Intelligence & Clustering
- Deterministic clustering (no network, reproducible): normalized-title equality, Jaccard overlap, containment, shared-keyword + shared-token. Persian normalization reused from `topic_processing`.
- Explainable scoring: `score_breakdown` JSON with `member_score`, `source_diversity` (distinct domains), `recency`, exact weights and formula string; `composite == opportunity_score`.
- Auto-runs after discovery (failures logged, discovery never fails because of clustering).
- Manual merge/split with audit events; source links preserved on members; idempotent rebuilds.
- API: `GET /api/v1/cycles/{id}/opportunities` (list + `min_score` filter), rebuild, merge, split.

### Stage 4 — Human Approval Gate
- `ApprovalService` enforces weekly content rules (exactly 15 AI + 15 Academic, selections per category).
- `defer` is a first-class decision (`ApprovalDecision.DEFERRED` → `TopicStatus.DEFERRED`), audited.
- **Defense in depth:** `ResearchService.research_topic` refuses non-`approved` topics regardless of how it is reached — Deep Research can never start for pending/rejected topics.

### Stage 5 — Research Truncation & Validation
- `LLMResponse.finish_reason` added; `finish_reason == "length"` → `ProviderError(code="llm_output_truncated")` (fail-fast, no retry with the same ceiling) in the OpenAI-compatible provider, and a provider-independent guard in `StructuredLLMClient`.
- Research Briefs carry `validation_status` (`validated` / `needs_review` / `unvalidated`) and `limitations`:
  - distinct source **domains** < `research_min_independent_sources` (default 3) → `needs_review`;
  - snippet-only (unverified) sources → recorded limitation.
- Exposed via `GET /cycles/{id}/research` progress and the brief schemas.

### Stage 6 — Content Planning
- Every generation run derives its plan from persisted state only; the plan is persisted at enqueue time **and** at execution start, so interrupted runs are auditable against their plan.
- `GET /api/v1/cycles/{id}/plan` builds+persists on first request (no LLM involved).
- 72-item contract (30 Telegram + 14 Reels + 14 Blog + 14 YouTube) unchanged and still enforced.

### Stage 7 — Visual Production
- Pipeline: deterministic Visual Brief + draft prompt (no LLM, only stored data + active guideline) → **Copy Prompt** (no provider call) → **Approve & Generate** (provider receives the *exact approved prompt*, byte for byte) → asset library with prompt/provider/model/checksum provenance.
- Manual upload is first-class: type allow-list, size cap (10 MiB), magic-byte sniffing, storage path traversal-safe.
- Provider abstraction (`providers/images/`): `mock` (deterministic real PNG for dev/tests) and `openai_images` (any OpenAI-compatible endpoint). Config stores `api_key_env_var` — the **name** of the environment variable, never the key. Missing env var fails cleanly and names only the variable, never a key value.
- Asset selection is exclusive per content item; editing an approved prompt revokes the approval explicitly.
- Frontend: `VisualPanel` on the content editor page (create brief, edit prompt, copy prompt, approve & generate, manual upload, asset library with preview/selection). `npm run typecheck` + `next build` pass.

### Stage 8 — Bounded Revisions
- `POST /content/items/{id}/revisions` snapshots the current version into `content_revisions` (title/body/QC status/feedback) then regenerates once with the feedback attached to the writer context.
- Bounded by `content_max_revisions` (default 2, `0` disables); beyond the bound the system requires human editing — it never loops.
- Final human decisions (approved/rejected) block automatic revision. `GET .../revisions` lists history.

### Stage 9 — Authentication, RBAC & Publishing Boundary
- Passwords: PBKDF2-HMAC-SHA256 (200k iterations default, per-user salt, constant-time verify). Tokens: stateless HMAC-SHA256 signed `v1.<payload>.<sig>` bearer tokens with `sub`/`role`/`exp`.
- `AUTH_ENABLED=false` (default) keeps development and the test suite open; `AUTH_ENABLED=true` requires `AUTH_SECRET_KEY`. The production settings validator **refuses to boot** production with auth disabled or without a signing key. No default admin password: bootstrap via `AUTH_BOOTSTRAP_ADMIN_*` env vars or `POST /auth/users`.
- RBAC guards (`require_admin/editor/reviewer`) on approvals, opportunities mutations, workflow start/cancel, content edit/review/revision/publish, visual mutations, provider/guideline administration. Tests assert 401 for missing/invalid tokens and 403 for role mismatches.
- **Publishing boundary:** approval sets `publication_status="export_ready"` only; `POST /content/items/{id}/publish` (explicit, idempotent, requires approved content) is the *only* path to `published` with `published_at` + reference, audited.

### Stage 10 — Integration Testing
- 51 new tests across 9 files (see §3). Full suite green. Frontend build verified.

---

## 3. Test Evidence

| Suite | Result |
|---|---|
| `cd backend && .venv/bin/pytest -q` | **290 passed** in ~160s (222 baseline + 51 Phase 1 + 17 post-review fixes) |
| `ruff check app` | clean |
| `npm run typecheck` (frontend) | clean |
| `npm run build` (frontend) | success |
| Alembic upgrade/downgrade/re-upgrade | verified; single head `e8f1a2b3c4d5` |

New Phase 1 test files (`backend/tests/`):
- `test_phase1_clustering.py` (6) — grouping, explainable breakdown, idempotent rebuild + link preservation, merge/split, opportunities API, pending-topic clustering.
- `test_phase1_approval_gate.py` (2) — research guard for unapproved topics, defer + audit.
- `test_phase1_truncation.py` (4) — `length` rejection, clean `stop` acceptance, missing `finish_reason` tolerated, HTTP provider maps `length` → `llm_output_truncated`.
- `test_phase1_worker.py` (7) — exclusive claim, empty queue, ownership-scoped heartbeat, release, stale-lease requeue → bounded fail, queue stats, dispatch mode.
- `test_phase1_research_validation.py` (5) — schema defaults, review state, progress exposure, **real research flow**: single-domain brief → `needs_review`, multi-domain → `validated`.
- `test_phase1_plan.py` (2) — plan endpoint builds/persists; upsert idempotent.
- `test_phase1_visual.py` (9) — prompt composition without provider, approval requirement, exact-prompt generation, clean failure without provider config, missing env var reported without leaking, no key in API responses, manual upload round-trip, type/magic rejection, exclusive selection, approval revocation on edit.
- `test_phase1_revision.py` (4) — snapshot + increment, bound enforcement, final-decision block, API round trip.
- `test_phase1_auth.py` (11) — password hash round trip, token tamper detection, open-while-disabled, 401/403/201 role matrix, wrong-password login, approval ≠ published, publish confirmation idempotency, publish requires approved content.

**Test database safety:** the suite hard-aborts unless `DATABASE_URL` names a database ending in `_test` (guard in `tests/conftest.py`); all runs used the isolated `cafetadris_test` DB on port 5433. The development database was never touched by destructive statements.

---

## 4. Key Decisions & Deviations

| Decision | Rationale |
|---|---|
| Durable execution as configuration (`background` default, `worker` for production) | Keeps the zero-infrastructure dev experience and the existing suite intact; production gets a real queue with atomic claims and recovery. No new broker dependency was added — the DB is the queue. |
| Secrets stored as env-var *references* (`api_key_env_var`) | Keys never enter the database, logs, or API responses; rotation is a deploy-level concern. |
| Clustering is deterministic-first | Reproducible offline and in tests; embeddings remain available as a complementary signal (pgvector already in the stack) but are never the sole basis. |
| `validation_status` column instead of failing briefs | A thin-source brief is still useful, but must be visibly flagged and routed to review — never silently trusted. |
| Approval ≠ publication | `export_ready` separates "human approved" from "externally published"; the explicit publish endpoint records the confirmation and reference. |
| PBKDF2 + HMAC tokens instead of JWT/session libraries | No new dependency; constant-time verification; revocation via key rotation. |
| Research run status semantics unchanged | Truncation/limitations are surfaced on the **brief** (`validation_status`, `limitations`), so the existing workflow status contract and 222 baseline tests remain valid. |
| Deferred from plan: frontend login UI, approvals `defer` action, opportunities UI | Auth is off by default so the app works unchanged; the APIs exist and are tested. Documented as remaining work, not blockers. |

---

## 5. Worker Operations

```bash
# Start (production mode): API must run with WORKFLOW_EXECUTION_MODE=worker
python -m app.worker                    # long-running loop
python -m app.worker --once            # single drain (cron/systemd timer)
python -m app.worker --poll-seconds 5  # poll interval override
python -m app.worker --worker-id worker-1

# Embedded worker (single process, small deployments)
WORKFLOW_WORKER_EMBEDDED=true          # runs a worker thread inside the API

# Monitor
curl $API/api/v1/workflows/queue       # pending/running/failed counts

# Recover after a crash
python -m app.worker --once            # claims pending runs; leases older than
                                       # WORKFLOW_WORKER_LEASE_SECONDS are requeued
                                       # automatically on recovery, then failed after
                                       # WORKFLOW_WORKER_MAX_ATTEMPTS (default 3)
```

Recovery semantics: an abandoned lease (no heartbeat within `workflow_lease_seconds`) is requeued with its `attempts` counter incremented; after `workflow_max_attempts` the run is marked `failed` with an explicit error instead of looping.

---

## 6. Remaining Risks & Limitations

1. **Publishing integrations:** there are still no external connectors (Telegram/Instagram/blog CMS). The boundary is explicit and audited; the actual hand-off is out of Phase 1 scope.
2. **Frontend auth UI** (login screen, token storage) is not built; with `AUTH_ENABLED=false` the app works as before. Backend auth is fully tested.
3. **Approvals/opportunities UI** does not yet surface `defer` or the clustered opportunities view; APIs exist and are tested.
4. **Image generation provider** is generic OpenAI-compatible; vendor-specific features (masks, edit endpoints, per-vendor size maps beyond `extra_settings.size_map`) are not implemented.
5. **Clustering** uses lexical similarity (Jaccard/containment/keywords); paraphrased Persian topics with disjoint wording may land in separate clusters until embeddings are wired in as a complementary signal.
6. **Single-node worker:** the DB-backed queue is safe for one or more workers (SKIP LOCKED), but there is no built-in scheduling/alerting for failed runs beyond the queue endpoint.
7. **Token revocation:** stateless tokens cannot be individually revoked; rotate `AUTH_SECRET_KEY` to invalidate all sessions.

---

## 7. Commands for Reviewers

```bash
# Backend tests (isolated cafetadris_test DB; guard refuses non-test DBs)
cd backend && .venv/bin/pytest -q

# Lint
cd backend && .venv/bin/ruff check app

# Frontend
cd frontend && npm run typecheck && npm run build

# Worker smoke test
cd backend && .venv/bin/python -m app.worker --once
```
