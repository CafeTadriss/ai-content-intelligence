# Developer Guide

Date: 2026-12-01
Product: CaféTadris (FastAPI + Next.js 16 App Router)

## 1. Repository layout

```
backend/
  app/
    api/v1/        # routers (inputs, blog, auth, admin, …)
    services/      # business logic (submissions, blog, quality, …)
    models/        # SQLAlchemy models
    schemas/       # Pydantic contracts
    domain/        # permissions, enums, rules
  migrations/versions/  # Alembic
  tests/           # pytest
frontend/
  src/app/         # Next.js routes
  src/components/  # shell, UI, feature components
  src/lib/         # api client, types, format, auth, useResource
docs/integration/  # this integration's reports and guides
```

## 2. Local setup

```bash
# Full stack
cp .env.example .env
docker compose up -d --build
docker compose exec backend alembic upgrade head

# Backend without Docker
cd backend
python -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload

# Frontend without Docker
cd frontend
npm ci
npm run dev
```

Health: `http://localhost:8000/health`. App: `http://localhost:3000`.

## 3. Commands

| Task | Command |
| --- | --- |
| Backend tests | `cd backend && .venv/bin/pytest -q` |
| Backend lint | `.venv/bin/ruff check app/ tests/` |
| New migration | `.venv/bin/alembic revision -m "…"` |
| Apply migrations | `.venv/bin/alembic upgrade head` |
| Current revision | `.venv/bin/alembic current` |
| Frontend typecheck | `cd frontend && npx tsc --noEmit` |
| Frontend build | `npm run build` |
| Frontend dev | `npm run dev` |

## 4. Frontend patterns

- **Routes** live in `src/app/<route>/page.tsx`; client pages start with
  `"use client"`.
- **Data fetching** uses `useResource(key, fetcher)` from `lib/use-api` plus
  `apiGet/apiPost/apiPatch/apiDelete` from `lib/api`. The API client attaches the
  bearer token and redirects to `/login` on 401.
- **Types** belong in `lib/types.ts`; labels/tones in `lib/format.ts`.
- **UI primitives** (`PageHeader`, `SectionCard`, `StatCard`, `Badge`,
  `EmptyState`, `ErrorState`, `LoadingBlock`, `InlineAlert`, `Field`) live in
  `components/ui`.
- **Permissions**: use `const { can } = useAuth()` and gate actions with
  `can("content.manage")`, `can("content.approve")`, `can("users.manage")`, etc.
- **No mock data.** Every value must come from an endpoint. If an endpoint does
  not exist, add it; do not hard-code demo data.
- **Design tokens:** use CSS variables/classes from `globals.css`; the approved
  palette is saffron `#FF9000`, teal `#16857C`, charcoal. Do not add a second
  styling system.

### Adding a page

1. Create `src/app/<route>/page.tsx`.
2. Add the route to `components/sidebar.tsx` with the right `requires` level.
3. Fetch real data with `useResource`; handle loading/error/empty states.
4. Gate mutations with `can(...)` and show inline errors.
5. Run `npx tsc --noEmit` and `npm run build`.

## 5. Backend patterns

- Router in `app/api/v1/<area>.py`, registered in `app/api/v1/router.py`.
- Business logic in `app/services/<area>.py`; keep routers thin.
- Pydantic request/response models in `app/schemas/<area>.py`.
- Category scoping: inject `ScopeDep` (`CategoryScope`) and call
  `scope.assert_allowed(category_id)` for writes; filter lists by
  `scope.allowed_ids` when `scope.is_scoped`.
- Errors: raise `NotFoundError`, `BusinessRuleError`, etc. from
  `app/core/errors.py`; the app maps them to the standard JSON envelope.
- Migrations must be additive when possible and include a working `downgrade`.
- Audit sensitive mutations with the existing audit helpers.

### Multi-source submissions

- Parent/child tables keep sources independent; never move processing state onto
  the submission.
- Status derivation: `empty` (0 items), `processing` (any pending), `partial`
  (failed + succeeded), `failed` (all failed), `completed` (all succeeded).
- Unknown statuses count as failed, never as success.
- Retry only web/YouTube failed items and capture per-item errors.

## 6. Testing

- Add API tests under `backend/tests/` using the existing fixtures
  (`client`, `rbac_client`, `db`, `seeded`).
- Cover authorization boundaries: out-of-scope read/write must fail.
- For public endpoints, test both allowed and denied states (e.g., published vs
  unpublished cover).
- Run the full suite before claiming completion: `pytest -q`.
- Frontend: typecheck + production build are the current gates; there is no
  browser E2E suite yet.

## 7. Blog cover contract

- Backend returns `cover_url` only for public articles with a cover.
- Frontend resolves it with `publicAssetUrl()` in `lib/blog.ts`, using
  `NEXT_PUBLIC_API_URL` (not the internal container URL) so `<img>` and Open
  Graph work for browsers and crawlers.
- Cover access is revoked on unpublish; cache is 60s.

## 8. Git & release

- Work on a dedicated branch (`integration/unified-product`).
- No force push. No merge/deploy without owner approval.
- See `versioning.md` and `deployment-guide.md`.
