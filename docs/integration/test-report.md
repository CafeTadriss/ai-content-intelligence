# Test Report

Date: 2026-12-01
Branch: `integration/unified-product`
Environment: local Docker Compose (backend `:8000`, frontend `:3000`, Postgres `:5433`).

## 1. Automated checks

| Check | Command | Result |
| --- | --- | --- |
| Backend test suite | `cd backend && .venv/bin/pytest -q` | **526 passed** in 309.10s |
| Backend lint | `cd backend && .venv/bin/ruff check app/ tests/` | **All checks passed!** |
| Frontend typecheck | `cd frontend && npx tsc --noEmit` | no output (pass) |
| Frontend production build | `cd frontend && npm run build` | success; 39 routes generated |
| Alembic head | `.venv/bin/alembic heads` | `f2a3b4c5d6e7 (head)` |

Baseline before this work was 521 passing tests; the integration adds 5 new
tests, for 526 total.

## 2. New tests

### Multi-source submissions — `backend/tests/test_inputs_api.py`

1. `test_multi_source_submission_groups_items_and_retries_only_failures`
   - Creates a submission, attaches multiple sources, asserts aggregate
     status/counts, and confirms retry touches only failed items.
2. `test_submission_rejects_category_mismatch`
   - Attaching a source whose category differs from the submission raises a
     business-rule error.
3. `test_submission_is_category_scoped`
   - A scoped user cannot list or read submissions outside their categories.

### Public blog cover — `backend/tests/test_phase5_blog.py`

4. `test_public_cover_only_while_published`
   - Cover is served only while the article is PUBLISHED; unpublishing makes the
     endpoint 404.
5. `test_article_without_cover_reports_no_cover_url`
   - Public payload reports `cover_url = null` when no cover exists.

## 3. Live smoke tests

Performed against the running Compose stack with a real admin session. No
credentials are recorded here.

| Flow | Action | Observed |
| --- | --- | --- |
| Health | `GET /health` | `200` |
| Auth session | `GET /auth/me` | `200` |
| Submissions list | `GET /inputs/submissions` | `200` |
| Create submission | `POST /inputs/submissions` | `201`, `status=empty` |
| Add text source | `POST /inputs/text` with `submission_id` | source created |
| Read submission | `GET /inputs/submissions/{id}` | `status=completed`, `{total:1,succeeded:1,failed:0,pending:0}`, 1 item |
| Retry failed | `POST /inputs/submissions/{id}/retry-failed` | `200` |
| Unknown cover | `GET /public/blog/does-not-exist/cover` | `404` |

Frontend route checks (after rebuilding the image):

| Route | Status |
| --- | --- |
| `/` | 200 |
| `/login` | 200 |
| `/blog` | 200 |
| `/users` | 200 |
| `/library` | 200 |
| `/editorial-qc` | 200 |
| `/visual-studio` | 200 |
| `/research` | 200 |
| `/opportunities` | 200 |
| `/inputs` | 200 |

## 4. Not covered / residual risk

- **Positive live cover response:** the local database has no published article
  with a cover (`GET /public/blog` returned 0 articles), so only the `404` path
  was exercised live. The positive path is covered by test #4.
- **No browser E2E suite:** verification is API + HTTP route smoke testing.
  Playwright/Cypress is not part of this repository.
- **No load/performance testing** was run for the new submission endpoints.

## 5. Reproduction

```bash
# Backend
cd backend
.venv/bin/pytest -q
.venv/bin/ruff check app/ tests/

# Frontend
cd frontend
npx tsc --noEmit
npm run build

# Full local stack
cd ..
docker compose up -d --build
curl -fsS http://localhost:8000/health
```
