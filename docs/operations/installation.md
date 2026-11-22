# Installation

## 1. Docker Compose (recommended)

```bash
cp .env.example .env
# Set POSTGRES_PASSWORD to a real secret. For production also set:
#   LLM_PROVIDER=openai_compatible, LLM_API_KEY, AUTH_ENABLED=true, AUTH_SECRET_KEY
docker compose up --build
```

- Frontend: <http://localhost:3000>
- API docs: <http://localhost:8000/docs>
- Health: `GET /health/ready`

The backend entrypoint runs `alembic upgrade head` + idempotent seed on startup (disable with `RUN_MIGRATIONS=false` / `RUN_SEED=false`).

Validate config without starting containers: `docker compose config`.

## 2. Local development

### Backend

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -e '.[dev]'
cp ../.env.example ../.env   # point DATABASE_URL at your PostgreSQL
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed
.venv/bin/uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm ci
cp .env.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
npm run dev
```

`NEXT_PUBLIC_API_URL` must be reachable **from the browser**. Note: it is a build-time ARG in Docker — changing it requires a rebuild.

## 3. First admin account (auth enabled deployments)

```bash
# Option A — environment-driven (recommended; also runs automatically at startup):
AUTH_ENABLED=true
AUTH_SECRET_KEY='<random-long-secret>'
AUTH_BOOTSTRAP_ADMIN_EMAIL='owner@cafetadris.com'
AUTH_BOOTSTRAP_ADMIN_PASSWORD='<long-random-secret>'

# Option B — one-shot CLI (idempotent):
AUTH_BOOTSTRAP_ADMIN_EMAIL=... AUTH_BOOTSTRAP_ADMIN_PASSWORD=... \
  python -m app.auth_cli bootstrap

# Extra users:
python -m app.auth_cli create-user --email ai@cafetadris.com --role editor   # prompts for password
```

With `AUTH_ENABLED=false` (development default) every request is an anonymous administrator; put the stack behind an authenticated reverse proxy before exposing it.

## 4. Historical Telegram archive (duplicate detection)

```bash
cd backend
.venv/bin/python -m app.cli.load_embeddings            # loads data/ai.json (AI category)
```

## 5. Worker (production workflow execution)

```bash
WORKFLOW_EXECUTION_MODE=worker python -m app.worker          # long-running
python -m app.worker --once                                  # cron/systemd single drain
WORKFLOW_WORKER_EMBEDDED=true                                # worker thread inside API
```

See [../architecture/workflow-orchestration.md](../architecture/workflow-orchestration.md) for semantics.
