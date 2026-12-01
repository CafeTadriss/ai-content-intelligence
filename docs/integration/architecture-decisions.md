# Architecture Decisions

Date: 2026-12-01
Branch: `integration/unified-product`

## ADR-001 — Keep Next.js as the product frontend

**Context:** The approved design lives in a Vite SPA; the product already ships
a Next.js 16.4.6 App Router frontend with real API integration and a public blog
that depends on SSR/SEO.

**Decision:** Keep Next.js. Port the design system, layout, and information
architecture into the existing app instead of adopting Vite.

**Consequences:**
- Preserves working API clients, auth, and public blog/SEO.
- Avoids a multi-week rewrite and duplicate contract maintenance.
- Requires re-implementing approved screens in React Server/Client component
  patterns rather than copying Vite components.

**Rejected:** Vite runtime, static export, hybrid dual frontend.

## ADR-002 — Re-theme via CSS tokens, no Tailwind migration

**Context:** The existing app uses a hand-written `globals.css` token system.
The approved palette is saffron `#FF9000`, teal `#16857C`, charcoal.

**Decision:** Update CSS custom properties and component classes in place.

**Consequences:**
- Minimal build risk; no new dependency or purge pipeline.
- Dark theme remains supported through `[data-theme="dark"]`.
- Future contributors must follow the token system, not hard-coded colors.

## ADR-003 — Additive submission grouping model

**Context:** Multi-source batches need a parent concept, but existing
`input_sources` rows must keep independent processing, deduplication, and retry.

**Decision:** Add `input_submissions` and `input_submission_items` (join table).
Do not add `submission_id` to `input_sources`.

**Consequences:**
- A source can belong to at most one submission via the join table; ingestion
  behavior is unchanged.
- Partial failure is first-class: counts and status are derived per item.
- Deleting/retrying a submission never cascades into source processing logic.
- Slight extra join cost on submission reads (acceptable at current volume).

**Rejected:** Nullable FK on `input_sources` (couples batch and item lifecycle).

## ADR-004 — Public blog cover endpoint gated on PUBLISHED

**Context:** Covers are stored as `ImageAsset` rows. Draft assets must not leak.

**Decision:** Expose `GET /public/blog/{slug}/cover` that resolves the article
by public slug and returns `404` unless the article is public and the asset is
`ready`.

**Consequences:**
- Unpublishing immediately revokes cover access.
- Cover URL is API-relative (`/api/v1/public/blog/<slug>/cover`); the frontend
  resolves it to an absolute URL for `<img>` and Open Graph.
- Caching is short (`max-age=60`) to honor unpublish quickly.

## ADR-005 — Derive dashboard metrics from existing endpoints

**Context:** The approved dashboard needs KPIs that have no single endpoint.

**Decision:** Compose real payloads (cycle metadata, content items, research
topics, content packages, inputs, audit/workflows) client-side and derive
metrics. Do not add a metrics endpoint that could drift from source data.

**Consequences:**
- No duplicated aggregation logic in the backend.
- Slightly more client requests; mitigated by `useResource` caching.
- Every displayed number is traceable to a real endpoint.

## ADR-006 — Shared user-management component

**Context:** User CRUD already existed inside the `/admin` page; the new IA adds
a dedicated `/users` route.

**Decision:** Extract `UserManagement` into `components/user-management.tsx` and
use it from both `/admin` and `/users`.

**Consequences:**
- One implementation of real `/auth/users` CRUD.
- No duplication or divergence between admin and focused page.

## ADR-007 — No Reddit integration

**Context:** The design source may have suggested social channels.

**Decision:** Reddit is explicitly out of scope and is not referenced in code,
docs, or configuration.

## ADR-008 — No production deployment in this branch

**Context:** Owner approval is required for merge/production rollout.

**Decision:** Work stays on `integration/unified-product`, uncommitted until the
final commit step; no push, merge, or deploy is performed without approval.

**Consequences:** Release remains a reviewed, reversible operation (see
`deployment-guide.md`).
