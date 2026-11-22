# Workflow: Publishing

**Status:** boundary implemented (Phase 1); blog platform + Telegram publisher are Phase 5/6.

## 1. Current boundary (implemented)

- Approval (`POST /content/items/{id}/review`, decision `approved`) runs the **duplicate gate** first (pgvector archive): `FORBIDDEN` blocks with a business-rule error; `ALLOWED_WITH_NOTE` requires a ≥20-char distinctness note. Then it sets `publication_status="export_ready"` — approval never publishes.
- The approved text is stored in the `published_content` vector archive with full provenance so future candidates are checked against it.
- `POST /content/items/{id}/publish` is the **only** path to `published`: requires approved status, idempotent on the same reference, sets `published_at` + `publication_reference` (default `manual:{id}`), writes the `publication_confirmed` audit event.
- Export (`GET /cycles/{id}/export?format=json|markdown|csv`) is the human copy-paste boundary used today for Telegram and blog posts.

## 2. Publishing states

`unpublished → export_ready → published` (`publish_failed` reserved for the Phase 6 publisher). Human confirmations are explicit, audited, and idempotent.

## 3. Phase 5 design — Independent blog platform

Mandate constraint: **standalone inside this project**; it must not pretend to be connected to cafetadris.com (reference design: `https://cafetadris.com/blog/`, analyzed at build time; if unreachable, the CaféTadris visual identity + blog UX best practices are used and the limitation is documented).

- **Schema:** `blog_articles` — content_item link (nullable for manual posts), category, slug (unique), title, seo_title, meta_description, excerpt, body (safe HTML), cover image (media asset link), tags, status, scheduled_at, published_at, timestamps.
- **Lifecycle:** `DRAFT → IN_REVIEW → APPROVED → SCHEDULED → PUBLISHED` (+ `REJECTED`, `ARCHIVED`). Guards: only approved content can be published; drafts are never public; publish is explicit and audited.
- **Public pages (Next.js, RTL):** blog index (cards: cover, date, reading time, category, tags), category filter, search, article page (title, cover, lead, TOC, safe-rendered body, CTA, FAQ, sources, related articles), SEO metadata per page, responsive.
- **Blog Studio (panel):** drafts list, title/slug/SEO editing, image management, preview, publish/unpublish/schedule, history.
- **Sanitization:** stored HTML is sanitized server-side; rendering never uses raw `dangerouslySetInnerHTML` on untrusted input.
- **Status mapping:** the existing `content_items` review flow feeds the blog: approved blog items can be converted to blog articles; the Studio manages the article lifecycle independently for manual posts.

## 4. Phase 6 design — Telegram publisher

- **Provider adapter** (`providers/telegram/`): Bot API `sendMessage`/`sendPhoto`; text → message, image+caption → `sendPhoto` caption; caption/message length limits enforced with a documented split policy.
- **Env:** `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNE_USERNAME` (mandate spelling — kept), alias `TELEGRAM_CHANNEL_USERNAME` also accepted (standard name wins only when the mandate name is absent — precedence documented in configuration.md).
- **Policies** (`publishing_policies`): per category×channel — approval requirement (`final_approval` | `auto_after_initial`), publishing mode (`manual` | `scheduled` | `auto_after_approval`), schedule (times/timezone), retry policy, enabled. **Default everywhere: mandatory final approval** (owner decision 2026-11-22). Rules enforced in backend services, not UI.
- **Jobs** (`publishing_jobs`, `publishing_attempts`): idempotency key (reusing the `workflow_runs.idempotency_key` pattern), states `PENDING → SCHEDULED → PUBLISHING → PUBLISHED` + `FAILED | CANCELLED | RETRYING`; attempt history; Telegram `message_id` + send timestamp + publisher user captured on success.
- **Scheduling:** worker-based (durable queue), browser-independent; due jobs claimed by the worker; cancellation supported.
- **Safety:** rate-limit handling (429 + retry_after), controlled retries with backoff, duplicate-send prevention via idempotency keys, preview before send, secrets only in env/backend, audit events for every publish/cancel/retry.

## 5. Related

- Duplicate semantics: [content-lifecycle.md](content-lifecycle.md#3-per-channel-duplicate-semantics)
- Orchestration: [../architecture/workflow-orchestration.md](../architecture/workflow-orchestration.md)
- Module docs when built: `docs/modules/blog-platform.md`, `docs/modules/telegram-publisher.md`
