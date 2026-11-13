# CaféTadris — AI Content Intelligence & Production System

A modular monolith for the weekly CaféTadris editorial pipeline:

**60 discovered candidates → 30 approved topics → 14 Reels + 14 long-form → research → 72 Persian content items → deterministic QC → human review → export.**

- **Backend:** FastAPI, SQLAlchemy 2.x, PostgreSQL, Alembic
- **Frontend:** Next.js App Router, React, strict TypeScript
- **LLM:** provider-independent structured-output client (`mock` for local, any OpenAI-compatible endpoint in production)
- **No Celery/Redis/image generation/scraping.** Workflows run in-process with persisted run records.

## Weekly output contract

| Channel | AI | Academic | Total |
|---|---:|---:|---:|
| Telegram | 15 | 15 | 30 |
| Instagram Reels | 7 | 7 | 14 |
| Blog | 7 | 7 | 14 |
| YouTube | 7 | 7 | 14 |
| **Total** | **36** | **36** | **72** |

Invariants enforced by the backend:

- Discovery targets exactly 30 AI + 30 Academic candidates.
- Approval requires exactly 15 AI + 15 Academic topics.
- Reels and Long-form selections are independent, each exactly 7 AI + 7 Academic.
- Blog and YouTube always share the same Long-form selection.
- Every approved topic receives exactly one Telegram item.
- Re-running generation or QC is idempotent.

## Repository layout

```text
backend/
  app/
    api/v1/            FastAPI routers
    core/              settings, logging, errors
    domain/            business constants/invariants
    models/            SQLAlchemy models
    repositories/      persistence queries
    services/          discovery, approvals, selections, research, content, QC, workflows
    writers/           four independent writers + versioned prompts
    providers/         search, fetch/extract, LLM adapters
    seed/              idempotent catalog + prompt seed
  migrations/versions/ Alembic revisions
  tests/               unit, integration, API and full weekly-cycle tests
frontend/
  src/app/             15 screens (App Router)
  src/components/      shared editorial UI
  src/lib/             typed API client and response types
docs/
  SPEC.md              product specification
  AGENTS.md            engineering and AI rules
  IMPLEMENTATION_PLAN.md
```

## Quick start with Docker Compose

Requires Docker with the Compose plugin.

```bash
cp .env.example .env
# Set POSTGRES_PASSWORD to a real secret and, for production, LLM_PROVIDER/LLM_API_KEY.
docker compose up --build
```

- Frontend: <http://localhost:3000>
- API docs: <http://localhost:8000/docs>
- Health: <http://localhost:8000/health/ready>

The backend container runs `alembic upgrade head` and the idempotent seed on startup
(disable with `RUN_MIGRATIONS=false` / `RUN_SEED=false`).

Validate the configuration without starting containers:

```bash
docker compose config
```

## Local development without Docker

### Backend

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -e '.[dev]'
cp ../.env.example ../.env   # point DATABASE_URL at your PostgreSQL instance
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed
.venv/bin/uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

`NEXT_PUBLIC_API_URL` must be reachable **from the browser**:
`http://localhost:8000/api/v1` for local development.

### Tests

The test suite expects a PostgreSQL database and applies migrations itself.

```bash
cd backend
DATABASE_URL=postgresql+psycopg://cafetadris:cafetadris@127.0.0.1:5433/cafetadris_test \
  .venv/bin/pytest -q
```

Useful focused runs:

```bash
.venv/bin/pytest -q tests/test_weekly_cycle.py
.venv/bin/pytest -q tests/test_seed_migrations.py
.venv/bin/pytest -q tests/test_api.py tests/test_content_generation.py
```

Frontend verification:

```bash
cd frontend
npm run typecheck
npm run build
```

## Configuration

All settings are environment-based (`backend/app/core/config.py`). Important variables:

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | local PostgreSQL | SQLAlchemy URL using `psycopg` |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated origins |
| `LLM_PROVIDER` | `mock` | `mock` or `openai_compatible` |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | Provider base URL |
| `LLM_API_KEY` | — | Required for `openai_compatible` in production |
| `LLM_MODEL` | `gpt-4o-mini` | Model identifier |
| `DISCOVERY_TARGET_AI` / `DISCOVERY_TARGET_ACADEMIC` | `30` / `30` | Candidate targets |
| `RESEARCH_SOURCES_PER_TOPIC` | `5` | Source cap |
| `FETCH_ALLOWED_CONTENT_TYPES` | HTML/plain | SSRF-safe fetch whitelist |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000/api/v1` | Browser-visible API base |

No credentials are committed. `.env` is ignored; only `.env.example` is tracked.

## Pipeline and API

The main routes (all under `/api/v1`):

1. **Create a cycle:** `POST /cycles` with `{ "target_ai_count": 30, "target_academic_count": 30 }`.
2. **Discovery:** `POST /cycles/{id}/discovery/start`, then `GET /cycles/{id}/discovery`.
3. **Review candidates:** `GET /cycles/{id}/topics` (paged), `GET /topics/{topic_id}`.
4. **Approve 15/15:** `POST /cycles/{id}/approvals/validate`, then `POST /cycles/{id}/approvals`.
5. **Select Reels 7/7:** `PUT` draft, `POST /validate`, `POST /submit` on `/cycles/{id}/selections/reels`.
6. **Select Long-form 7/7:** same flow on `/cycles/{id}/selections/long_form`.
7. **Research:** `POST /cycles/{id}/research/start`, then `GET /cycles/{id}/research` and `/research/briefs`.
8. **Generate content:** `POST /cycles/{id}/content/start`, then `GET /cycles/{id}/content`.
9. **Quality control:** `POST /cycles/{id}/quality/start`, then `GET /cycles/{id}/quality`.
10. **Edit/review:** `PATCH /content/items/{id}`, `POST /content/items/{id}/review`.
11. **Export:** `GET /cycles/{id}/export?format=json|markdown|csv&status=approved|all`.

Generation tasks are derived from selection state. Clients cannot request arbitrary
channel counts; all 72 items are created from the 30 approved + 14 selected topics.

## Writers and prompts

Four channels, five writer classes (Telegram is split by category):

| Writer | Prompt task | Category |
|---|---|---|
| `TelegramAIWriter` | `telegram_ai` | AI |
| `TelegramAcademicWriter` | `telegram_academic` | Academic |
| `ReelsWriter` | `reels` | Both |
| `BlogWriter` | `blog` | Both |
| `YouTubeWriter` | `youtube` | Both |

Prompts are versioned Markdown files under `backend/app/writers/*/prompts/`.
Each writer has its own Pydantic schema, validators, prompt name and version.
Generated Persian content is validated for language, length, template compliance,
URLs, research fidelity, duplicates, exaggerated claims and academic safety.
QC is deterministic and never calls an LLM; humans retain final authority.

## Operational notes

- Workflows are persisted in `workflow_runs`; a partial unique index prevents two
  concurrent runs of the same type for one cycle.
- Research fetching is SSRF-protected: HTTP(S) only, DNS/IP checks, redirect
  revalidation, timeouts, response-size and content-type limits.
- The `mock` LLM is deterministic and intended for development/testing. It does
  not represent production content quality.
- The MVP intentionally has no authentication; reviewer identifiers are stored
  for auditability. Put the stack behind an authenticated reverse proxy before
  exposing it outside a trusted network.

## Known limitations

- Docker runtime verification may be limited in environments without Docker socket
  access; `docker compose config`, native PostgreSQL, backend tests and the frontend
  production build are the verification path in that case.
- Background workflows run in the API process. A restart can leave a `running`
  workflow; rerunning the corresponding start endpoint is safe and idempotent.
