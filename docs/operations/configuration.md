# Configuration Reference

All settings are environment-based (`backend/app/core/config.py`, pydantic-settings; `env_file=("../.env", ".env")`; case-insensitive; unknown vars ignored). Full authoritative list with defaults lives in the code — this document groups the operational surface.

## App & logging

| Variable | Default | Notes |
|---|---|---|
| `ENVIRONMENT` | `development` | `development` \| `test` \| `production` |
| `LOG_LEVEL` / `LOG_JSON` | `INFO` / `true` | Structured JSON logs |

## Database

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://cafetadris:cafetadris@localhost:5432/cafetadris` | Must end `_test` for the suite |
| `DATABASE_POOL_SIZE` / `DATABASE_MAX_OVERFLOW` / `DATABASE_ECHO` | 5 / 10 / false | |

## CORS

`CORS_ORIGINS` (comma-separated, default `http://localhost:3000`).

## LLM

`LLM_PROVIDER` (`mock` \| `openai_compatible`; aliases openai/avalai/gapgpt/openrouter normalize), `LLM_BASE_URL`, `LLM_API_KEY` (required for openai_compatible in production), `LLM_MODEL` (default `gpt-4o-mini`), `LLM_TEMPERATURE`, `LLM_TIMEOUT_SECONDS` (120), `LLM_MAX_RETRIES` (2), `LLM_MAX_OUTPUT_TOKENS` (4000), `LLM_ESTIMATED_COST_PER_1K_INPUT/OUTPUT`, `LLM_PROXY_URL`.

## Discovery & search

`DISCOVERY_PROVIDER` (`duckduckgo`), `DISCOVERY_RESULTS_PER_KEYWORD` (5), `DISCOVERY_TARGET_AI/ACADEMIC` (30/30), `DISCOVERY_REQUEST_DELAY_SECONDS`, `DISCOVERY_MAX_QUERIES_PER_CATEGORY` (40), `SEARCH_TIMEOUT_SECONDS`, `SEARCH_REGION`, `SEARCH_SAFESEARCH`, `SEARCH_PROXY_URL`.

## Automated discovery & scheduler

`WEB_DISCOVERY_MAX_QUERIES_PER_RUN` (10), `WEB_DISCOVERY_ENRICH_LIMIT` (5), `DISCOVERY_SCHEDULER_ENABLED` (false — opt-in), `DISCOVERY_SCHEDULER_TICK_SECONDS` (300), `DISCOVERY_ACTIVE_RUN_TIMEOUT_HOURS` (6).

## YouTube

`YOUTUBE_API_KEY` (optional; SecretStr; never logged), `YOUTUBE_API_BASE_URL`, `YOUTUBE_OEMBED_FALLBACK` (true), `YOUTUBE_TIMEOUT_SECONDS`, `YOUTUBE_DAILY_QUOTA_UNITS` (10000 per-run guard), `YOUTUBE_MAX_SEARCH_CALLS_PER_RUN` (5), `YOUTUBE_PROXY_URL`.

## RSS

`RSS_USER_AGENT` (identifies the fetcher to feed hosts).

## Research & fetch

`RESEARCH_SOURCES_PER_TOPIC` (5), `RESEARCH_RSS/YOUTUBE_SOURCES_PER_TOPIC` (3/3), `RESEARCH_MAX_SOURCE_CHARS`, `RESEARCH_SEARCH_RESULTS_PER_QUERY`, `RESEARCH_MIN_INDEPENDENT_SOURCES` (3 — briefs below become `needs_review`), `RESEARCH_REQUIRE_EXTRACTED_SOURCE`, `RESEARCH_PROMPT_MAX_CHARS`, `FETCH_TIMEOUT_SECONDS`, `FETCH_MAX_BYTES`, `FETCH_MAX_REDIRECTS`, `FETCH_ALLOWED_PORTS` (`80,443`), `FETCH_USER_AGENT`, `FETCH_ALLOWED_CONTENT_TYPES` (SSRF whitelist).

## Inputs & storage

`INPUT_TEXT_MAX_CHARS` (100k), `INPUT_TEXT_BATCH_LIMIT` (50), `INPUT_PDF_MAX_BYTES` (20 MiB), `INPUT_PDF_MAX_PAGES` (300), `INPUT_STORE_RAW_HTML` (false), `INPUT_WEB_MAX_TEXT_CHARS`, `STORAGE_BACKEND` (`local`), `STORAGE_ROOT` (`var/storage`).

## Images

`IMAGE_UPLOAD_MAX_BYTES` (10 MiB), `IMAGE_ALLOWED_UPLOAD_TYPES` (png/jpeg/webp), `IMAGE_HTTP_TIMEOUT_SECONDS` (120), and the env fallback trio `IMAGE_API_KEY` / `IMAGE_PROVIDER_BASE_URL` / `IMAGE_MODEL_NAME` (used when no DB provider row is active; **the DB stores the env-var *name*, never the key**).

## Workflows

`WORKFLOW_EXECUTION_MODE` (`background` dev default | `worker` production), `WORKFLOW_WORKER_EMBEDDED` (false), `WORKFLOW_WORKER_POLL_SECONDS` (2), `WORKFLOW_WORKER_HEARTBEAT_SECONDS` (30), `WORKFLOW_WORKER_LEASE_SECONDS` (300), `WORKFLOW_WORKER_MAX_ATTEMPTS` (3).

## Auth & RBAC

`AUTH_ENABLED` (**false** dev default; production validator refuses to boot without it), `AUTH_SECRET_KEY` (required when enabled; SecretStr), `AUTH_TOKEN_TTL_SECONDS` (86400), `AUTH_PBKDF2_ITERATIONS` (200000), `AUTH_MIN_PASSWORD_LENGTH` (10), `AUTH_BOOTSTRAP_ADMIN_EMAIL`, `AUTH_BOOTSTRAP_ADMIN_PASSWORD` (bootstrap; also auto-consumed at startup — see installation.md).

## Content rules

`WRITER_MAX_ATTEMPTS` (2), `CONTENT_MAX_REVISIONS` (2, 0 disables), `TELEGRAM_AI_SIGNATURE`, `TELEGRAM_ACADEMIC_SIGNATURE`, `TELEGRAM_ACADEMIC_SERIES` (چراغ مطالعه), `TELEGRAM_ACADEMIC_CLOSING`.

## Scoring weights

`SCORING_WEIGHT_TREND/RELEVANCE/EDUCATIONAL/AUDIENCE/COURSE` (0.20/0.30/0.20/0.15/0.15) — explainable breakdowns persist the exact weights used.

## Duplicates & embeddings

`EMBEDDING_PROVIDER` (`auto`|`local`|`openai`), `EMBEDDING_MODEL`, `EMBEDDING_API_KEY`, `EMBEDDING_BASE_URL`, `EMBEDDING_DIMENSIONS` (1536), `DUPLICATE_SIMILARITY_THRESHOLD` (0.86), `DUPLICATE_TITLE_OVERLAP_THRESHOLD` (0.6), `DUPLICATE_ANGLE_OVERLAP_THRESHOLD` (0.45), `VECTOR_LOADER_FILE` (`data/ai.json`).

## Frontend

`NEXT_PUBLIC_API_URL` (browser-visible API base; **build-time** in Docker).

## Telegram publishing (Phase 6)

`TELEGRAM_BOT_TOKEN` — the bot token (secret; without it jobs stay queued and the UI reports the token as unconfigured). `TELEGRAM_CHANNEL_USERNAME` — the default target channel (`@username` or numeric chat id); the mandate's spelling `TELEGRAM_CHANNE_USERNAME` is accepted as an alias and takes precedence when both are set. Optional tuning: `TELEGRAM_API_BASE_URL` (default `https://api.telegram.org`), `TELEGRAM_TIMEOUT_SECONDS` (20), `TELEGRAM_MAX_ATTEMPTS` (3), `TELEGRAM_RETRY_BASE_SECONDS` (5, exponential ×2ⁿ), `TELEGRAM_MAX_TEXT_LENGTH` (4096), `TELEGRAM_MAX_CAPTION_LENGTH` (1024).

Behavior: no policy row = manual publishing with mandatory final approval; a per-category policy (`/publishing`) can enable automatic queueing after approval and set its own target channel. Only APPROVED content is ever queued; one job per content item; sent jobs cannot be re-sent. Every attempt is recorded with its error code, HTTP status and duration; 429 responses wait exactly `retry_after`, other errors back off exponentially.

## Observability — OpenTelemetry (Phase 7)

Off by default. Enable with `OTEL_ENABLED=true` or by setting `OTEL_EXPORTER_OTLP_ENDPOINT` (OTLP/HTTP, e.g. `http://otel-collector:4318` inside the compose `observability` profile, `http://localhost:4318` for a host collector). Without the SDK enabled the app runs against no-op providers — zero overhead, no network calls.

Optional: `OTEL_SERVICE_NAME` (default `cafetadris-backend`), `OTEL_EXPORTER_OTLP_HEADERS` (`key=value,key2=value2`, never a secret store), `OTEL_METRICS_INTERVAL_MS` (60000), `OTEL_TRACE_SAMPLE_RATIO` (1.0).

What is instrumented: HTTP server spans (`http.request`, `/health*` skipped), workflow executors (`workflow.<type>` with the persisted outcome), the worker poll (`worker.poll` + `cafetadris.queue.depth` gauge), LLM calls (`llm.generate` + `cafetadris.llm.tokens` counter) and Telegram publishing (`publishing.execute` + `cafetadris.publishing.sends` counter). Attributes carry ids, names, counts and outcomes — never prompts, message bodies, tokens or connection strings. Logs include `trace_id`/`span_id` when a span is active, so a JSON log line joins to its trace.

The optional Grafana stack (`docker compose --profile observability up`) provides the OTel collector (traces → Tempo, metrics → Prometheus scrape), Tempo, Prometheus and a pre-provisioned Grafana at `:3001`.

## Production validation rules

The settings validator refuses to boot production when: `openai_compatible` without `LLM_API_KEY`; `AUTH_ENABLED=false`; auth enabled without `AUTH_SECRET_KEY`. Non-test with auth enabled but no secret also fails.

## Secrets policy

`.env` is git-ignored; only `.env.example` is tracked. API keys are never returned by APIs, never logged, never stored in the DB (env-var *name* references only).
