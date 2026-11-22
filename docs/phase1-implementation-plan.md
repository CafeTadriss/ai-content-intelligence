# CaféTadris — Phase 1 Implementation Plan

**Status:** DONE (Phase 1 complete, pending human review)
**Phase:** 1 of 2
**Last Updated:** 2026-11-20

---

## 1. Project Objective and Scope

### 1.1 Objective
Evolve the existing CafeTadris application into a reliable, production-oriented AI Content Intelligence & Production System. Phase 1 implements the core infrastructure, human approval gates, durable workflows, research, content production, visual production, quality control, and authentication.

### 1.2 Phase 1 Scope

**Included in Phase 1:**
- Durable workflow orchestration (not in-process BackgroundTasks)
- Discovery & Trend Intelligence (Web search, RSS, YouTube metadata)
- YouTube Transcript extraction
- Topic Intelligence & Clustering with explainable scoring
- Human Topic Approval with backend-enforced approval gate
- Deep Research with truncation handling and source traceability
- Research Validation & Brief generation
- Content Strategy & Planning
- Channel-specific Content Production (Telegram, Reels, Blog, YouTube)
- Visual Production & Asset Management (image prompt generation, provider abstraction, manual upload)
- Deterministic Quality & Optimization with bounded revisions
- Duplicate Detection (semantic and deterministic)
- Human Review and publishing boundary
- Authentication and RBAC
- Database migrations and schema improvements
- Frontend dashboard completion

**Explicitly Excluded from Phase 1 (Phase 2):**
- Self-Improvement Engine
- Autonomous cycle reflection and optimization
- Multi-layer learning memory
- Episodic, procedural, and performance learning
- Autonomous Agent Tool Calling
- Prompt/strategy optimization based on historical performance
- Versioned learning policies
- Social media performance integrations
- Reddit integration (never, per prompt)

---

## 2. Existing Architecture Assessment

### 2.1 Current State (Baseline 2026-11-19)

**Database:** PostgreSQL at 127.0.0.1:5433
- 2 categories (AI, Academic)
- 58 keywords (31 AI + 27 Academic per SPEC)
- 17 courses (12 Computer + 3 MBA + 2 AI per SPEC)
- 24 tables covering full schema

**Backend:** FastAPI + SQLAlchemy 2.x + Alembic
- Implemented: Categories, Keywords, Courses, Discovery, Topics, Approvals, Selections, Research, Content, Quality
- Writers: Telegram (AI + Academic), Blog, YouTube, Instagram Reels
- Providers: LLM (mock + OpenAI-compatible), Search (DuckDuckGo), Fetch, Extraction (Trafilatura), YouTube, RSS
- Workflows: Discovery, Research, Content Generation, Quality Check

**Frontend:** Next.js App Router + TypeScript
- All SPEC screens implemented: Dashboard, Keywords, Categories, Discovery Cycles, Topics, Approvals, Selections (Reels + Long-form), Research Brief, Content Packages, Content Editor, Quality Review, Courses, Writer Config
- Input screens (manual + automated discovery)

**Known Issues to Address:**
1. **Research truncation:** `finish_reason == "length"` detection missing; truncated output treated as successful
2. **Background job durability:** In-process BackgroundTasks unsuitable for production workflows
3. **Authentication:** No authentication implemented; reviewer identifiers stored for auditability only
4. **Topic Clustering:** Not implemented; related topics not grouped into opportunities
5. **Publishing:** Boundary exists but incomplete; no actual publishing integrations
6. **Test database safety:** Tests reset a real database on port 5433

### 2.2 Architecture Decisions

| Decision | Rationale |
|---|---|
| Preserve FastAPI + Next.js monolith | Working stack; no reason to change |
| Keep SQLAlchemy 2.x + Alembic | Production-ready, well-tested |
| Add durable job queue | Replace BackgroundTasks for production reliability |
| Implement authentication first | Security requirement; protects all endpoints |
| Add topic clustering | Required by business rules for opportunity generation |
| Configurable image provider | Decouples visual production from specific vendors |
| YouTube transcript extraction | Required for research depth |

---

## 3. Stage Checklist

### Stage 0 — Repository Audit and Baseline ✅ DONE
- [x] Repository structure inspected
- [x] README, CHANGELOG, SPEC.md, AGENTS.md, IMPLEMENTATION_PLAN.md reviewed
- [x] Backend architecture understood (FastAPI, models, services, writers, providers)
- [x] Frontend structure understood (Next.js App Router, screens)
- [x] Database verified (2 categories, 58 keywords, 17 courses)
- [x] Known issues identified: truncation handling, background job durability, auth, clustering, publishing
- [x] Test infrastructure reviewed

### Stage 1 — Architecture and Data Foundation
- [x] Database schema audit and migration plan
- [x] Add topic_clusters table and models
- [x] Add visual_briefs and image_assets tables
- [x] Add audit_log table for approval decisions
- [x] Add user and role tables for authentication
- [x] Add image_provider_config table for configurable API settings
- [x] Add image_guidelines table for editable visual rules
- [x] Update workflow_runs for better durability tracking
- [x] Document workflow state transitions

### Stage 2 — Durable Workflow and Orchestrator
- [x] Implement durable job infrastructure (background task queue)
- [x] Move workflow execution out of FastAPI BackgroundTasks
- [x] Add worker lifecycle management (start, stop, monitor, recover)
- [x] Implement job persistence and recovery after restart
- [x] Add idempotency guards for all workflow steps
- [x] Add structured logging with correlation IDs
- [x] Document how to run workers

### Stage 3 — Discovery and Topic Intelligence
- [x] Verify YouTube transcript extraction (Phase 1 requirement)
- [x] Improve topic normalization (Persian text variants)
- [x] Implement topic clustering engine
- [x] Add explainable opportunity scoring
- [x] Link clusters to source records
- [x] Support manual merge/split operations
- [x] Verify discovery targets 60 candidates

### Stage 4 — Human Topic Approval
- [x] Ensure backend enforces approval gate (no bypass)
- [x] Add candidate opportunity list endpoint
- [x] Add opportunity detail with cluster info
- [x] Add approve/reject/defer actions with audit
- [x] Add long-form selection per topic
- [x] Add filters (category, score, status, date, source)

### Stage 5 — Research and Brief
- [x] Detect and handle `finish_reason == "length"` truncation
- [x] Mark truncated research as incomplete, not successful
- [x] Target 3+ independent sources per brief
- [x] Record source metadata (URL, title, publisher, date, language, type)
- [x] Extract key claims with source associations
- [x] Add YouTube transcript data to research when available
- [x] Add research completion and validation status to Brief
- [x] Multi-tool candidate gathering: topic discovery sources → category RSS feeds (relevance-filtered) → YouTube Data API (with `YOUTUBE_API_KEY`) → web search; deduped by URL with per-source provenance

### Stage 6 — Content Strategy and Production
- [x] Verify channel-specific writers use CafeTadris guidelines
- [x] Verify Persian writing rules (half-spaces, punctuation, numerals)
- [x] Implement planning phase before generation
- [x] Store content plans for inspection
- [x] Verify 72 content items from 30 approved topics

### Stage 7 — Visual Production and Asset Management
- [x] Generate Visual Brief and image prompt from content
- [x] Implement "Copy Prompt" action (no provider call)
- [x] Implement "Approve & Generate" action (explicit approval required)
- [x] Add configurable image provider (API_KEY, BASE_URL, MODEL_NAME)
- [x] Secure API key storage (never expose to frontend)
- [x] Add image guideline management (editable rules)
- [x] Implement manual image upload
- [x] Implement asset library (list, preview, associate, replace)
- [x] Environment-driven provider fallback: `IMAGE_API_KEY` / `IMAGE_PROVIDER_BASE_URL` / `IMAGE_MODEL_NAME` (process env or `.env`) drive generation with no DB row; writer-config page exposes image provider settings UI

### Stage 8 — Quality and Human Review
- [x] Verify deterministic quality checks
- [x] Detect unsupported claims outside Research Brief
- [x] Detect truncated LLM responses in content
- [x] Add bounded revision workflow (max retries configurable)
- [x] Route unresolved failures to human review
- [x] Preserve version history

### Stage 9 — Authentication, Security and Frontend Completion
- [x] Implement secure authentication
- [x] Add RBAC (admin config, content review, viewer roles)
- [x] Protect provider credentials
- [x] Add tests for unauthorized/forbidden access
- [x] Complete dashboard interfaces
- [x] Verify no secrets in logs

### Stage 10 — Integration Testing and Stabilization
- [x] Verify end-to-end workflow: discovery → approval → research → content → QC → review
- [x] Writer-config targets act as goals, not hard gates: approvals, selections, research and content packages follow the actual editorial batch, so lowered پیکربندی numbers keep the pipeline testable end to end
- [x] Verify a topic cannot enter Deep Research without approval
- [x] Verify a rejected topic cannot enter Deep Research
- [x] Verify workflow recovers after restart
- [x] Verify no duplicate content from repeated jobs
- [x] Document known issues and blockers
- [x] Create PHASE_1_COMPLETION_REPORT.md

---

## 4. Sub-task Checklist (Detailed)

### Stage 1 — Architecture and Data Foundation
- [ ] Audit existing models for workflow compliance
- [ ] Create migration for topic_clusters table
- [ ] Create migration for visual_briefs and image_assets tables
- [ ] Create migration for audit_log table
- [ ] Create migration for user and role tables
- [ ] Create migration for image_provider_config table
- [ ] Create migration for image_guidelines table
- [ ] Add indexes for frequently queried fields
- [ ] Update foreign key constraints

### Stage 2 — Durable Workflow and Orchestrator
- [ ] Evaluate task queue options (keep existing or add lightweight queue)
- [ ] Implement workflow execution persistence
- [ ] Add recovery logic for interrupted workflows
- [ ] Implement job locking to prevent duplicate execution
- [ ] Add correlation IDs to all workflow logs
- [ ] Document worker startup/shutdown commands

### Stage 3 — Discovery and Topic Intelligence
- [ ] Investigate YouTube transcript provider options
- [ ] Implement Persian text normalization (Arabic/Persian variants, spacing)
- [ ] Implement topic similarity detection (pgvector + deterministic)
- [ ] Implement cluster scoring with explanations
- [ ] Add cluster management endpoints
- [ ] Test discovery produces ~60 candidates

### Stage 4 — Human Topic Approval
- [ ] Add GET /cycles/{id}/opportunities endpoint
- [ ] Add GET /topics/{id}/opportunity_detail endpoint
- [ ] Add POST /topics/{id}/approve endpoint with audit
- [ ] Add POST /topics/{id}/reject endpoint with audit
- [ ] Add POST /topics/{id}/defer endpoint with audit
- [ ] Add PUT /topics/{id}/long_form_select endpoint
- [ ] Enforce approval at service layer, not just frontend

### Stage 5 — Research and Brief
- [ ] Add truncation detection to LLM client
- [ ] Add finish_reason handling (length vs stop)
- [ ] Create research validation endpoint
- [ ] Add source_traceability to ResearchBrief schema
- [ ] Add YouTube transcript extraction to research flow
- [ ] Record research completion status explicitly

### Stage 6 — Content Strategy and Production
- [ ] Verify all four writers use versioned prompts
- [ ] Add content planning phase with stored plan
- [ ] Verify Telegram AI voice (تو) and length (~1200 chars)
- [ ] Verify Telegram Academic voice (ما) and length (550-850 chars)
- [ ] Verify Blog structure (H2, H3, FAQ, sources)
- [ ] Verify YouTube script structure (6-10 min, hook, sections)
- [ ] Verify Reels structure (4-6 scenes, hook, CTA)

### Stage 7 — Visual Production and Asset Management
- [ ] Create visual_brief schema (topic, channel, dimensions, style)
- [ ] Create image_prompt generation from visual brief
- [ ] Add Copy Prompt endpoint (no image generation)
- [ ] Add Approve & Generate endpoint (user approves prompt first)
- [ ] Create image provider abstraction (API_KEY, BASE_URL, MODEL_NAME config)
- [ ] Add secure storage for API keys
- [ ] Add image guideline CRUD endpoints
- [ ] Add image upload endpoint with validation
- [ ] Add asset library endpoints
- [ ] Add asset-to-content association

### Stage 8 — Quality and Human Review
- [ ] Add truncation detection to quality checks
- [ ] Add unsupported claim detection (compare against Brief)
- [ ] Add revision count tracking per content item
- [ ] Add max_revision_limit to settings
- [ ] Add human review routing for failed items
- [ ] Add content version history

### Stage 9 — Authentication, Security and Frontend Completion
- [ ] Choose authentication method (JWT, session, etc.)
- [ ] Implement user registration/login
- [ ] Implement role-based access control
- [ ] Protect all sensitive endpoints
- [ ] Add auth tests for unauthorized access
- [ ] Complete frontend approval interface
- [ ] Complete frontend image prompt interface
- [ ] Complete frontend asset library interface

---

## 5. Dependencies

### 5.1 Internal Dependencies
- Stage 1 (schema) → Stage 2 (workflow) → Stage 3 (discovery) → Stage 4 (approval) → Stage 5 (research) → Stage 6 (content) → Stage 7 (visual) → Stage 8 (quality) → Stage 9 (auth) → Stage 10 (testing)

### 5.2 External Dependencies
- PostgreSQL (existing)
- LLM Provider (configured)
- YouTube Data API (optional for transcripts)
- Image Generation API (configurable, not implemented in Phase 1 backend)

### 5.3 Configuration Requirements
- `DATABASE_URL` - existing
- `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_BASE_URL` - existing
- `YOUTUBE_API_KEY` - optional for transcripts
- Image provider config (new in Stage 7)
- Auth configuration (new in Stage 9)

---

## 6. Acceptance Criteria

### 6.1 Critical Acceptance Tests
1. [ ] A discovered topic cannot enter Deep Research before human approval
2. [ ] A rejected topic cannot enter Deep Research
3. [ ] An approved topic can enter Deep Research
4. [ ] A failed Research task is not marked successful
5. [ ] A truncated LLM response is detected (finish_reason == "length")
6. [ ] A workflow can recover after worker restart
7. [ ] A repeated job does not create duplicate content
8. [ ] Copy Prompt does not call the image provider
9. [ ] Approve & Generate calls the configured provider with the approved prompt
10. [ ] An image provider API key is never returned to the frontend
11. [ ] Manual image upload works without an image-generation provider
12. [ ] Failed quality checks trigger feedback and bounded revision
13. [ ] Final content cannot be marked published without actual publication confirmation
14. [ ] Unauthorized users cannot access protected operations

### 6.2 Business Rules
- Discovery targets ~60 candidates (30 AI + 30 Academic)
- Approval requires 15 AI + 15 Academic
- Reels selection requires 7 AI + 7 Academic
- Long-form selection requires 7 AI + 7 Academic (shared Blog + YouTube)
- All 30 approved topics receive Telegram content
- Total output: 72 content items (30 Telegram + 14 Reels + 14 Blog + 14 YouTube)
- Topic clustering groups related sources into opportunities
- Every claim in Research Brief is traceable to a source

---

## 7. Status of Each Task

| Stage | Status | Notes |
|---|---|---|
| Stage 0 | DONE | Repository audited, baseline verified |
| Stage 1 | DONE | Single migration `e8f1a2b3c4d5` (clusters, governance, users, visual, revisions) |
| Stage 2 | DONE | Durable queue + `app.worker`; `workflow_execution_mode=background\|worker` |
| Stage 3 | DONE | Deterministic clustering + explainable scores; merge/split; auto-run after discovery |
| Stage 4 | DONE | approve/reject/defer with audit; research blocked for unapproved topics (backend-enforced) |
| Stage 5 | DONE | `finish_reason=="length"` rejected everywhere; `validation_status`+`limitations` on briefs |
| Stage 6 | DONE | Persisted plan snapshot; `GET /cycles/{id}/plan`; 72-item contract unchanged |
| Stage 7 | DONE | Visual pipeline (Copy Prompt → Approve & Generate → upload → assets) + UI panel |
| Stage 8 | DONE | Bounded revisions (`content_max_revisions`, default 2) with snapshot history |
| Stage 9 | DONE | Auth+RBAC (PBKDF2, HMAC tokens); login UI not built (auth off by default) — see report |
| Stage 10 | DONE | 273 backend tests pass; frontend typecheck+build pass; report written |

---

## 8. Files Created, Modified, or Removed

### Files to Create
- `backend/app/models/topic_clustering.py` - Topic clusters model
- `backend/app/models/visual.py` - Visual briefs and image assets models
- `backend/app/models/auth.py` - User and role models
- `backend/app/services/clustering.py` - Topic clustering service
- `backend/app/services/image_production.py` - Visual production service
- `backend/app/services/auth.py` - Authentication service
- `backend/app/api/v1/opportunities.py` - Topic opportunities API
- `backend/app/api/v1/visual.py` - Visual production API
- `backend/app/api/v1/auth.py` - Authentication API
- `backend/migrations/versions/[new_migration].py` - Schema changes

### Files to Modify
- `backend/app/models/*.py` - Add fields as needed
- `backend/app/services/research.py` - Add truncation handling
- `backend/app/services/workflows.py` - Make durable
- `backend/app/services/quality.py` - Add truncation detection
- `backend/app/api/v1/*.py` - Add new endpoints, protect existing
- `frontend/src/app/cycles/[cycleId]/approvals/page.tsx` - Improve interface
- `frontend/src/app/**/page.tsx` - Add visual production UI

---

## 9. Database Migrations

### Required Migrations
1. `topic_clusters` - Store clustered topic opportunities
2. `visual_briefs` - Store generated visual briefs
3. `image_assets` - Store generated/uploaded image assets
4. `audit_log` - Store approval and review decisions
5. `users` and `roles` - Authentication infrastructure
6. `image_provider_configs` - Configurable image provider settings
7. `image_guidelines` - Editable visual rules

### Migration Strategy
- Use Alembic for all changes
- Never modify applied migrations
- Test migrations against development database
- Provide rollback path for each change

---

## 10. Commands Used for Tests and Checks

```bash
# Backend tests
cd backend
DATABASE_URL=postgresql+psycopg://cafetadris:change-me@127.0.0.1:5433/cafetadris .venv/bin/pytest -q

# Lint and format
cd backend
.venv/bin/ruff check app tests
.venv/bin/ruff format --check app tests

# Frontend typecheck and build
cd frontend
npm run typecheck
npm run build

# Docker Compose validation
docker compose config
```

---

## 11. Test Results

### Baseline (Before Phase 1)
- **Backend tests:** 222 passing (measured at Phase 1 start; CHANGELOG recorded 213 at v0.3.0)
- **Lint/format:** Clean
- **Frontend:** typecheck and build pass
- **Database:** 2 categories, 58 keywords, 17 courses

### Measured (After Phase 1, 2026-11-20)
- **Backend tests:** `pytest -q` → **273 passed** (222 baseline + 51 new Phase 1 tests), against isolated `cafetadris_test` DB on port 5433 (hard `_test` name guard in `tests/conftest.py`)
- **Lint:** `ruff check app` → clean
- **Frontend:** `npm run typecheck` → clean; `npm run build` → success (all routes compiled)
- **Migrations:** `alembic upgrade head` / `downgrade -1` / re-upgrade verified on the test DB; single head `e8f1a2b3c4d5`

---

## 12. Known Issues and Blockers

### Known Issues (resolved in Phase 1)
1. ~~Research truncation~~ → `finish_reason=="length"` raises `ProviderError(code="llm_output_truncated")` in the OpenAI-compatible provider and is rejected provider-independently in `StructuredLLMClient`
2. ~~Background jobs~~ → durable queue (`workflow_runs` claim/heartbeat/recover) + `app.worker`; `background` mode remains the dev default
3. ~~No authentication~~ → PBKDF2 passwords + HMAC bearer tokens + RBAC guards on sensitive endpoints (`AUTH_ENABLED=false` keeps dev/tests open)
4. ~~No topic clustering~~ → deterministic clustering with auditable score breakdown + merge/split
5. **Publishing integrations:** still no external connectors (by design — approval sets `export_ready`; explicit `POST /content/items/{id}/publish` records the human publication confirmation)

### Remaining (documented, non-blocking)
- Login/session UI in the frontend (auth is disabled by default; API auth fully tested)
- Approvals UI does not yet surface the `defer` action or the opportunities/clusters view (APIs exist and are tested)

### Blockers
- None identified at Stage 0

---

## 13. Security Considerations

1. **API keys** must never be exposed to frontend or logged
2. **Authentication** required for all sensitive operations
3. **RBAC** separates admin config from content review
4. **File uploads** must validate type/size and prevent path traversal
5. **SSRF protection** already implemented for web fetching
6. **Provider credentials** stored securely, not in code or logs

---

## 14. Decisions That Need Human Review

1. **Task queue implementation:** Use existing BackgroundTasks with persistence or add lightweight queue (e.g., Dramatiq)? Current `BackgroundTasks` are in-process and unsuitable for production but worker infrastructure already exists in workflow execution functions.
2. **Authentication method:** JWT tokens vs session-based auth?
3. **Image provider selection:** Which provider API to support first?

---

## 15. Change Log

| Date | Stage | Changes |
|---|---|---|
| 2026-11-19 | 0 | Initial audit completed. Baseline verified (2 categories, 58 keywords, 17 courses, 213 tests). Known issues identified. |
| 2026-11-20 | 1 | Phase 1 schema migration `e8f1a2b3c4d5` (clusters, audit, users, provider configs, guidelines, visual briefs, assets, plans, revisions) |
| 2026-11-20 | 2 | Durable workflow queue + worker + dispatch mode configuration |
| 2026-11-20 | 3 | Clustering engine, opportunities API, auto-clustering after discovery |
| 2026-11-20 | 4 | Approval gate (defer + audit), research approval guard |
| 2026-11-20 | 5 | Truncation detection, brief validation status/limitations |
| 2026-11-20 | 6 | Persisted generation plan + plan endpoint |
| 2026-11-20 | 7 | Visual production service/providers/API + frontend visual panel |
| 2026-11-20 | 8 | Bounded revision loop with snapshot history |
| 2026-11-20 | 9 | Auth service, RBAC guards, publication boundary endpoints |
| 2026-11-20 | 10 | 273 tests pass, frontend build verified, PHASE_1_COMPLETION_REPORT.md written |
