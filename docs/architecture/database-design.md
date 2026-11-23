# Database Design

**Status:** current as of 2026-11-22. Migration chain is linear; single head `e8f1a2b3c4d5`.

## 1. Conventions (from `AGENTS.md` §10)

- SQLAlchemy 2.x typed mappings; Alembic for every schema change.
- Explicit foreign keys; indexes on frequently queried columns; unique constraints where business rules demand.
- UTC timestamps (`created_at`, `updated_at`).
- JSONB only for genuinely flexible data (`source_metadata`, `scores`, structured LLM output, audit details).
- SQLAlchemy models are never returned directly — Pydantic schemas are the API contract.
- Applied migrations are immutable; new changes = new migration.
- Every migration is tested (upgrade → downgrade → re-upgrade on the isolated `_test` DB).

## 2. Migration chain

| Revision | Contents |
|---|---|
| `e31bf66b1943` | Initial schema: categories, keywords, courses, discovery_cycles, topics, topic_sources, research_runs/sources/briefs precursor, prompt_templates, content_packages, content_items, quality_checks, topic_approvals, content_selections, workflow_runs, llm_usage. Partial unique index `uq_workflow_runs_active_type_cycle` prevents two concurrent runs of one type per cycle. |
| `a7c41e9b2f60` | Content provenance: `content_items.research_brief_id`, brief version, generation-error fields. |
| `b8f2c5d9a104` | Input modules: `input_sources`, `category_discovery_settings`, `rss_feeds`, `source_discovery_runs`. |
| `c3d7e1f4a920` | `CREATE EXTENSION vector` + `published_content` (pgvector 1536-d archive). |
| `d4e8b2c7f910` | `runtime_settings` (key/value JSONB) for writer-config limits. |
| `e8f1a2b3c4d5` | Phase 1: `topic_clusters`, `audit_events`, `users`, `image_provider_configs`, `image_guidelines`, `visual_briefs`, `image_assets`, `content_plans`, `content_revisions`; `topics.cluster_id`; durable-queue columns on `workflow_runs` (attempts, max_attempts, claimed_by, claimed_at, heartbeat_at, idempotency_key); `research_briefs.validation_status` + `limitations`; `content_items.revision_count`, `publication_status`, `published_at`, `publication_reference`. |
| `b1c2d3e4f5a6` | Phase 2: `users.must_change_password`, `user_categories` (category-scoped RBAC). |
| `c5f7a9b1d3e2` | Phase 5: `blog_articles` (unique slug + content item, SEO fields, lifecycle, schedule/publish timestamps, cover asset). |
| `d6a1b3c5e7f9` (head) | Phase 6: `publishing_policies`, `publishing_jobs` (outbox, unique item×channel + idempotency key), `publishing_attempts`, `telegram_messages`. |

**Remaining (optional):** `notifications` (only if an in-panel inbox is justified).

## 3. Entity map (verified against models)

### Catalog & editorial
- `categories` (slug `ai`/`academic`, extensible) → `keywords` (language-aware), `courses` (department, type, optional real URL).
- `discovery_cycles` (status, target_ai_count, target_academic_count).
- `topics` → `topic_sources` (provider, snippet, metadata); scoring JSON; `long_form_suitability`; `status` (discovered→processed→scored→pending_approval→approved/rejected/deferred); `cluster_id`.
- `topic_clusters` (members, explainable `score_breakdown`), `topic_approvals` (decision, reviewer, note), `content_selections` (unique per topic×cycle×type; `reels`, `long_form`).

### Research
- `research_runs` (per topic; status incl. `partial`) → `research_sources` (url, snippet, extracted_text, extraction_status, metadata incl. `origin` provenance).
- `research_briefs` (versioned; summary, key facts, claims↔source, examples, questions, angle, course ref; `validation_status` validated/needs_review/unvalidated; `limitations` JSON).

### Content
- `content_packages` (per approved topic) → `content_items` (channel: telegram/instagram_reels/blog/youtube; status lifecycle per SPEC §12; prompt name+version; model; token usage; research provenance; `revision_count`; `publication_status` unpublished→export_ready→published(+failed reserved); `published_at`; `publication_reference`).
- `content_plans` (persisted generation plan snapshot), `content_revisions` (title/body/QC snapshots per revision).
- `quality_checks` (dimension results, explanations).
- `visual_briefs` → `image_assets` (source: generated/uploaded; provider/model/prompt sha256 provenance; exclusive selection per item).
- `image_provider_configs` (active provider; `api_key_env_var` = **name** of env var, never the key), `image_guidelines` (editable visual rules per channel).

### Platform
- `workflow_runs` (type, cycle, status pending/running/completed/partial/failed/cancelled, progress, metadata, durable-queue columns, `idempotency_key` — reserved for publishing jobs).
- `users` (email unique-lower, PBKDF2 hash, role, is_active, last_login_at), `audit_events` (actor, entity, details).
- `input_sources` (the shared Input Contract record; manual vs automated origin; processing status; dedup keys), `category_discovery_settings`, `rss_feeds`, `source_discovery_runs`.
- `published_content` (pgvector archive for duplicate detection; provenance metadata).
- `publishing_policies` (category×channel; default manual + mandatory final approval, `auto_publish` opt-in, per-category target channel) → `publishing_jobs` (durable outbox: status pending/scheduled/running/sent/failed/cancelled, attempts, next_attempt_at, payload snapshot, captured message id) → `publishing_attempts` (per-try error code/HTTP status/duration) and `telegram_messages` (chat+message id, kind, preview).
- `blog_articles` (public editorial layer over an approved blog `content_item`: unique slug, title/excerpt/meta, sanitized `body_html`, lifecycle status, schedule/publish timestamps, cover asset, author/reviewer audit trail).
- `user_categories` (user↔category scope for editors), `users.must_change_password`.
- `runtime_settings`, `prompt_templates` (versioned + SHA-256 checksums), `llm_usage`.

## 4. Integrity highlights

- Approval validity (15/15) is enforced in services; DB constrains selection uniqueness.
- Duplicate publishing is blocked by the gate before any publication status changes.
- Blog visibility is status-derived: only `status='published'` rows are served publicly; drafts/scheduled are 404. One article per content item is a DB unique constraint.
- Telegram sends are idempotent by schema: `uq_publishing_jobs_item_channel` (one job per item) plus the already-published guard; only APPROVED content is ever queued and a sent job can never be re-queued.
- `users.email` uniqueness is case-insensitive (functional index).
- Workflows: partial unique index blocks concurrent same-type runs; claim/heartbeat columns enable safe multi-worker leases.

## 5. Data lifecycle

- Seed is idempotent (catalog + prompts + discovery defaults) and runs at container start (`RUN_SEED=true`).
- `data/ai.json` (historical Telegram posts) is loaded into the vector archive via `python -m app.cli.load_embeddings` — **operator action**, not automatic.
- Deleting workflows/content is never automatic; cancellations and failures are terminal states with reasons.
