# Troubleshooting

## Tests

**`FATAL: password authentication failed for user "cafetadris"`** — the suite's default DATABASE_URL assumes the local password `change-me` on port 5433. Point `DATABASE_URL` at the real instance:
```bash
DATABASE_URL=postgresql+psycopg://cafetadris:change-me@127.0.0.1:5433/cafetadris_test .venv/bin/pytest -q
```

**`Database ... does not end with _test`** — hard guard in `tests/conftest.py`; never disable it.

**Two tests fail with `Image provider returned HTTP 404`** — the suite was run with a real `IMAGE_API_KEY` in the environment/.env. Fixed in conftest (env neutralized); if it reappears, ensure no CI/local runner injects `IMAGE_*` vars into pytest.

## Backend startup

**`AUTH_SECRET_KEY is not configured; cannot verify tokens`** — auth enabled without a signing key. Set `AUTH_SECRET_KEY`.

**Production refuses to boot (auth disabled / missing LLM key)** — intentional validator (`core/config.py`); see configuration.md.

**A workflow stuck in `running`** — in `background` mode restart the API (startup recovery finalizes it); in `worker` mode leases expire after `WORKFLOW_WORKER_LEASE_SECONDS` and the run is requeued (bounded to `WORKFLOW_WORKER_MAX_ATTEMPTS`). `GET /api/v1/workflows/queue` shows counts.

## Discovery

**YouTube calls skipped** — `YOUTUBE_API_KEY` unset: discovery falls back to oEmbed for manual URLs; automated YouTube discovery needs the key.

**Discovery returns fewer than 30/category** — shortage is reported honestly (never invented). Check keyword activity/language mapping and per-run limits (`WEB_DISCOVERY_MAX_QUERIES_PER_RUN`).

**A broken RSS feed** — failures are isolated per feed (run continues); inspect run history (`GET /discovery/runs/{id}`) and feed failure counters.

## Frontend

**API unreachable from the browser** — `NEXT_PUBLIC_API_URL` must be browser-reachable; in Docker it is a **build-time** ARG (rebuild to change).

**CORS errors** — add the frontend origin to `CORS_ORIGINS`.

**`401` after enabling auth** — the UI attaches `Authorization: Bearer` from the session in `src/lib/api.ts`; log in again or check token expiry (`AUTH_TOKEN_TTL_SECONDS`).

## Data

**Vector archive empty / duplicate detection weak** — load the historical corpus: `python -m app.cli.load_embeddings`.

**Migration conflicts** — single linear chain; ensure one head (`alembic heads`). Never edit applied migrations.

## Resetting cleanly (development)

```bash
docker compose down -v          # removes DB volume (destructive)
docker compose up --build
```
