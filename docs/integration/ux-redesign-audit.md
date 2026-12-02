# Content Cycle UX/UI Redesign — Audit & Roadmap

Date: 2026-12-02
Branch: `integration/unified-product`
Scope: `frontend/src/app/cycles/**`, cycle components, and the additive backend
contracts they depend on. No writer setting was changed and no target count was
hardcoded.

## 1. Guiding rules applied

- All cycle targets and counts come from `writer-config` / `category_targets`.
  When a target is missing the UI says «تنظیم نشده» instead of inventing one.
- Progress and stage are derived from persisted rows (`CycleOverviewService`),
  never from a fixed percentage.
- Human gates are never auto-approved; automation only starts stage transitions
  and is admin-only.
- Existing routes and bookmarks keep working; new routes are additive.
- Reddit is not presented as operational.

## 2. Page inventory

| Route | State | Data source |
| --- | --- | --- |
| `/cycles` | Redesigned | `GET /cycles/overview`, `GET /writer-config/limits` |
| `/cycles/[cycleId]` | New overview | `GET /cycles/{id}/overview`, dashboard, approvals |
| `/cycles/[cycleId]/inputs` | New multi-source page | `GET /cycles/{id}/sources`, submissions API |
| `/cycles/[cycleId]/discovery` | Preserved, inside new shell | discovery + cycle-source APIs |
| `/cycles/[cycleId]/opportunities` | New | `GET /cycles/{id}/opportunities`, merge/split |
| `/cycles/[cycleId]/topics` | Redesigned cards | `GET /cycles/{id}/topics` |
| `/cycles/[cycleId]/topics/[topicId]` | Preserved | `GET /topics/{id}` |
| `/cycles/[cycleId]/approvals` | Preserved + target guard | approvals API |
| `/cycles/[cycleId]/selections/reels` | Preserved workspace | selections API |
| `/cycles/[cycleId]/selections/long-form` | Preserved workspace | selections API |
| `/cycles/[cycleId]/research` | Preserved | research APIs |
| `/cycles/[cycleId]/content` | Preserved | content APIs + runtime limits |
| `/cycles/[cycleId]/content/[itemId]` | Preserved | content item APIs |
| `/cycles/[cycleId]/quality` | Preserved | quality + monitoring APIs |
| `/cycles/[cycleId]/monitoring` | Extended | monitoring + automation policies |

## 3. Backend additions

- Migration `a3b4c5d6e7f8`: `discovery_cycles.name`, `description`.
- Migration `b4c5d6e7f8a9`: `input_submissions.cycle_id` (`SET NULL`).
- `CycleOverviewService` + `GET /cycles/overview`, `GET /cycles/{id}/overview`.
- Submission create/list accept `cycle_id`; unknown cycle → 404.
- Successful cycle-bound batch items are attached to the cycle as priority-1
  manual sources through the existing input contract.
- Tests: `tests/test_cycle_overview.py`.

## 4. Dynamic-target compliance

- No new numeric target/default was introduced in frontend, backend, validation
  or workflow.
- Approval/selection capacity reads `required` from the API. A zero/missing
  target renders as «تنظیم نشده» and never as a fake denominator; the category
  workspace page follows the same rule.
- Category labels are always Persian, including required categories that have
  no discovered topic yet, so raw slugs never appear in headings or counters.
- Cycle cards, overview KPIs and pipeline counters are aggregates of persisted
  rows, not UI constants.
- Writer settings remain the single source of truth and were not modified.

## 5. Phase status

| Phase | Status | Notes |
| --- | --- | --- |
| 1 — Cycle management | Done | list, create, workspace header, overview |
| 2 — Inputs & discovery | Done | batch composer bound to cycle, per-item status, source table |
| 3 — Opportunities & curation | Partial | opportunities page + topic cards done; approval/selection UX retained, target guard added |
| 4 — Research & production | Retained | existing real-data pages; visual polish pending |
| 5 — Visual & quality | Retained | existing real-data pages; gallery/QC polish pending |
| 6 — Monitoring & automation | Partial | monitoring shows automation read-only for non-admins; notification deep-links pending audit |
| 7 — Final polish | Pending | responsive/dark/a11y sweep on retained pages |

## 6. Known limitations

1. Retained pages (research/content/quality/monitoring) keep their previous
   visual density; they are functional and real-data but not fully re-skinned.
2. No browser E2E suite; verification is API tests + typecheck + production
   build + manual smoke.
3. Cluster rebuild stays a platform-wide admin operation by design.
4. Toast placement and header search removal are visual-only changes.

## 7. Verification

- `cd backend && .venv/bin/pytest -q` → 531 passed.
- `cd backend && .venv/bin/ruff check app/ tests/` → clean.
- `cd frontend && npx tsc --noEmit` → clean.
- `cd frontend && npm run build` → success; includes `/cycles/[cycleId]`,
  `/cycles/[cycleId]/inputs`, `/cycles/[cycleId]/opportunities`.
- Migrations applied in Docker (`b4c5d6e7f8a9` head); backend/frontend healthy.
