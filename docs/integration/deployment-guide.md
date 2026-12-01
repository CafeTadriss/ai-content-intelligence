# Deployment Guide

Date: 2026-12-01
Branch: `integration/unified-product`

> **Approval gate:** this integration has **not** been merged to `main`, pushed,
> or deployed to production. Production rollout requires explicit owner
> approval. The steps below describe the intended, reversible process.

## 1. Artifacts

| Artifact | Location |
| --- | --- |
| Backend image | `backend/Dockerfile` |
| Frontend image | `frontend/Dockerfile` |
| Compose stack | `docker-compose.yml` |
| DB migration | `backend/migrations/versions/f2a3b4c5d6e7_input_submissions.py` |

## 2. Required environment

Copy `.env.example` to `.env` and set real values. Never commit `.env`.

| Variable | Purpose | Example |
| --- | --- | --- |
| `DATABASE_URL` | Postgres DSN | `postgresql+psycopg://…@db:5432/cafetadris` |
| `AUTH_ENABLED` | Enforce bearer auth | `true` |
| `AUTH_DEFAULT_ADMIN_USERNAME` | Bootstrap admin | set to a private value |
| `AUTH_DEFAULT_ADMIN_PASSWORD` | Bootstrap admin password | set to a strong private value |
| `NEXT_PUBLIC_API_URL` | Browser-facing API base | `https://api.example.com/api/v1` |
| `INTERNAL_API_URL` | Container-to-container API base | `http://backend:8000/api/v1` |
| `STORAGE_ROOT` | Uploaded asset root | `var/storage` |
| `FRONTEND_PORT` / `BACKEND_PORT` | Host ports | `3000` / `8000` |

Frontend notes:
- `NEXT_PUBLIC_API_URL` is inlined at build time; rebuild the frontend image when
  it changes.
- `INTERNAL_API_URL` is used by server components for public blog fetches.
- Public cover/OG URLs resolve against `NEXT_PUBLIC_API_URL`; make sure it is the
  externally reachable API origin.

## 3. Local / staging deployment

```bash
cp .env.example .env    # then edit values
docker compose up -d --build
docker compose exec backend alembic upgrade head
docker compose exec backend alembic current   # f2a3b4c5d6e7 (head)
curl -fsS http://localhost:8000/health
```

Open `http://localhost:3000` and sign in with the bootstrap admin.

## 4. Production deployment (after approval)

1. Merge `integration/unified-product` into the release branch (no force push).
2. Build and tag immutable images:
   ```bash
   docker build -t registry/cafetadris-backend:<tag> backend
   docker build --build-arg NEXT_PUBLIC_API_URL=https://api.example.com/api/v1 \
     -t registry/cafetadris-frontend:<tag> frontend
   ```
3. Back up the database.
4. Run the migration as a one-shot job **before** starting new app replicas:
   ```bash
   alembic upgrade head
   ```
5. Roll out backend, then frontend.
6. Verify:
   - `GET /health` → 200
   - login and `GET /auth/me` → 200
   - `GET /inputs/submissions` → 200
   - `GET /public/blog` → 200
   - a published article cover (if present) → 200; unknown slug → 404
   - `/users` visible only to admins

## 5. Rollback

Application rollback is independent of the additive migration:

1. Redeploy the previous image tags.
2. If a schema rollback is required (only after app rollback):
   ```bash
   alembic downgrade e0f1a2b3c4d5
   ```
   This drops the two submission tables; source rows are untouched.

Because the migration is additive, leaving it applied while running the previous
app version is safe.

## 6. Health & observability

- Backend health: `/health` (liveness), Compose healthcheck configured.
- Optional observability profile: `docker compose --profile observability up`
  (OTLP collector, Tempo, Grafana) — off by default.
- Backend logs include submission retry warnings with `submission_id` and
  `source_id` (no secrets).

## 7. Post-deploy checklist

- [ ] Migration head is `f2a3b4c5d6e7`.
- [ ] Admin login works; non-admin cannot open `/users`.
- [ ] Submission create → add source → retry-failed works.
- [ ] Dashboard shows real cycle data.
- [ ] Public blog loads; published covers render; unpublished cover returns 404.
- [ ] No console/network errors on the new routes.
- [ ] Rollback image tag and DB backup are recorded.
