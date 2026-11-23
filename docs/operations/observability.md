# Observability (Phase 7)

CaféTadris ships with **structured JSON logging** (always on) and **optional
OpenTelemetry tracing + metrics** (off by default). Everything is derived from
real system data — no demo numbers, and no secrets ever enter telemetry.

## Logging (always on)

`core/logging.py` configures JSON logs (`LOG_JSON=true`, default in production)
or text logs (`LOG_JSON=false`). Every line carries `timestamp`, `level`,
`logger`, `message` and contextual ids (`request_id`, `workflow_id`,
`cycle_id`, `topic_id`, `channel`). When an OpenTelemetry span is active, the
line also carries `trace_id` and `span_id` — copy a trace id from a log line
and open it in Tempo/Grafana.

## Enabling OpenTelemetry

Telemetry is **disabled by default**: without configuration the OpenTelemetry
SDK is never installed and the app runs against no-op providers (zero
overhead, no network calls).

Enable it with either:

```bash
OTEL_ENABLED=true
# or — setting an endpoint alone is enough:
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
```

Optional variables (see `configuration.md` for the full list):
`OTEL_SERVICE_NAME`, `OTEL_EXPORTER_OTLP_HEADERS`, `OTEL_METRICS_INTERVAL_MS`,
`OTEL_TRACE_SAMPLE_RATIO`.

Export is OTLP/HTTP (`/v1/traces`, `/v1/metrics`).

## What is instrumented

| Signal | Name | Where | Attributes |
|---|---|---|---|
| Span | `http.request` | `main.py` middleware | method, path, request id, response status (`/health*` skipped) |
| Span | `workflow.<type>` | `services/workflows.py` executors | workflow type + id + **persisted outcome** |
| Span | `worker.poll` | `app/worker.py` | worker id, claimed + claimed type |
| Span | `llm.generate` | `providers/llm/client.py` | prompt, version, attempt, provider, model, token counts |
| Span | `publishing.execute` | `services/telegram_publishing.py` | channel, job id, attempt, kind, message count |
| Metric | `cafetadris.workflow.duration` | histogram | workflow type, ok |
| Metric | `cafetadris.queue.depth` | gauge | queue: workflow / publishing |
| Metric | `cafetadris.llm.tokens` | counter | provider, model, prompt, token kind |
| Metric | `cafetadris.publishing.sends` | counter | channel, status |

Design rules:

- **No secrets in telemetry.** Attributes carry ids, names, counts, outcomes
  and error codes — never prompts, message bodies, tokens or connection
  strings.
- **Executors swallow failures; spans don't.** Workflow executors persist the
  `FAILED` status and return, so the span wrapper reads the outcome from the
  workflow row and marks the span `ERROR` itself.
- **Shutdown is reference-counted** so an app lifecycle can never tear down
  SDK providers installed by another owner.

## Error Center (Super Admin)

`GET /api/v1/admin/errors` (and the `/admin/errors` page) unions three real
sources of failure, newest first, with totals:

1. **Failed workflows** — `workflow_runs` with `status='failed'` (type,
   attempts vs. max, error message).
2. **Failed publishing jobs** — `publishing_jobs` with `status='failed'`
   (channel, target, last error).
3. **Failure audit events** — audit events matching `*failed*`.

Retry failed publishing jobs from `/publishing`; re-run workflows from the
cycle dashboard.

## Optional Grafana stack

```bash
docker compose --profile observability up
```

Brings up, all inside the compose network:

- **otel-collector** (OTLP gRPC 4317 / HTTP 4318) → traces to **Tempo**,
  metrics exposed on :8889.
- **Tempo** (trace backend, UI :3200).
- **Prometheus** (scrapes the collector; UI :9090).
- **Grafana** (UI :3001, anonymous admin for local use) with Prometheus and
  Tempo pre-provisioned as datasources.

Point the backend at the collector with
`OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318` in `.env`, then
restart the stack. Grafana is pre-provisioned for local use with anonymous
admin access — do not expose it publicly without configuring authentication.
