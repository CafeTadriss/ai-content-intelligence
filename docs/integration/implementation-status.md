# Implementation Status

Date: 2026-12-02
Branch: `integration/unified-product`
Base: `main` at `0018698`
State: **uncommitted**, not merged, not deployed.

## 1. Status summary

| Area | Status | Evidence |
| --- | --- | --- |
| Design tokens & shell | Done | `globals.css`, `sidebar.tsx`, `header.tsx`, `auth-provider.tsx` |
| Real dashboard | Done | `app/page.tsx` using real endpoints |
| Multi-source submissions (backend) | Done | models, migration, service, endpoints, tests |
| Multi-source composer (frontend) | Done | `components/submission-composer.tsx`, `app/inputs/page.tsx` |
| Opportunities | Done | `app/opportunities/page.tsx` |
| Content library | Done | `app/library/page.tsx` |
| Research | Done | `app/research/page.tsx` |
| Visual studio | Done | `app/visual-studio/page.tsx` |
| Editorial QC | Done | `app/editorial-qc/page.tsx` |
| User management page | Done | `app/users/page.tsx` + `components/user-management.tsx` |
| Login restyle | Done | `app/login/page.tsx` + auth CSS |
| Cycle identity + overview | Done | migrations `a3b4c5d6e7f8`, `b4c5d6e7f8a9`, `cycle_overview.py` |
| Cycle workspace shell | Done | `cycle-workspace-header.tsx`, `cycle-tabs.tsx`, `cycles/[cycleId]/page.tsx` |
| Cycle management list | Done | `app/cycles/page.tsx` on `/cycles/overview` |
| Cycle multi-source inputs | Done | `cycles/[cycleId]/inputs/page.tsx`, cycle-bound submissions |
| Cycle opportunities | Done | `cycles/[cycleId]/opportunities/page.tsx`, `opportunity-card.tsx` |
| Topic cards | Done | `cycles/[cycleId]/topics/page.tsx` |
| Automation visibility | Done | monitoring + read-only policy panel for non-admins |
| Header search removed / toasts top-left | Done | `header.tsx`, `globals.css` |
| Blog covers + OG | Done | `lib/blog.ts`, `lib/types.ts`, blog pages, cover endpoint |
| Docs | Done | `docs/integration/*` |
| Automated checks | Green | 526 tests, ruff, tsc, build |
| Live smoke | Green | health, auth, submissions flow, routes |
| Commit | Pending | next step |
| Merge / deploy | Blocked | requires owner approval |

## 2. Backend changes

- `app/models/sources.py`: `InputSubmission`, `InputSubmissionItem`.
- `app/models/__init__.py`: model registration.
- `migrations/versions/f2a3b4c5d6e7_input_submissions.py`: additive tables.
- `app/services/submissions.py`: grouping, counts/status, add/read/retry.
- `app/schemas/sources.py`: submission schemas + optional `submission_id`.
- `app/api/v1/inputs.py`: submission endpoints + ingestion wiring.
- `app/api/v1/blog.py`: `cover_url` + `GET /public/blog/{slug}/cover`.
- Tests: 3 submission tests, 2 cover tests.

## 3. Frontend changes

- `app/globals.css`: saffron/teal/charcoal tokens, dark theme, shell,
  dashboard, composer, auth, blog cover styles.
- `components/sidebar.tsx`: grouped navigation incl. `/users`.
- `components/header.tsx`: search, attention, theme, session.
- `components/auth-provider.tsx`: mounts new shell.
- `components/submission-composer.tsx`: real multi-source workflow.
- `components/user-management.tsx`: shared real user CRUD.
- New pages: `page.tsx` (dashboard), `opportunities`, `library`, `research`,
  `visual-studio`, `editorial-qc`, `users`.
- `app/inputs/page.tsx`: composer above preserved quick form.
- `app/login/page.tsx`: split auth layout with logo, icon fields, password
  visibility, Caps Lock hint, and clearer Persian copy.
- `public/brand/cafe-tadrees-logo.png`, `app/icon.png`: brand logo and favicon,
  also used by the sidebar, header breadcrumb, and public blog shell.
- `app/blog/page.tsx`, `app/blog/[slug]/page.tsx`, `lib/blog.ts`,
  `lib/types.ts`, `lib/format.ts`: covers, OG metadata, labels/types.
- `package.json` / lockfile: `lucide-react`.

## 4. Verification snapshot

```
backend: 526 passed in 309.10s
ruff:    All checks passed!
tsc:     no output (pass)
build:   success (39 routes)
live:    health 200, submissions 200, create/add completed, retry 200,
         unknown cover 404, all checked frontend routes 200
```

## 5. Known limitations / follow-ups

1. No published article with a cover in local data → positive live cover only
   covered by automated test.
2. No browser E2E suite (API + HTTP route smoke only).
3. No load testing for submission endpoints.
4. Positive cover caching is 60s (unpublish revocation delay bounded by cache).

## 6. Exact next actions

1. Commit in logical chunks on `integration/unified-product`.
2. Request owner review of this branch.
3. After approval only: merge, tag, deploy per `deployment-guide.md`.
