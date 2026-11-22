# Workflow Orchestration

**Status:** current as of 2026-11-22.

## 1. Execution modes

`workflow_execution_mode` (env `WORKFLOW_EXECUTION_MODE`):

| Mode | Behavior | Use |
|---|---|---|
| `background` (default) | Workflow starts in-process via FastAPI `BackgroundTasks`; startup recovery marks orphaned runs failed | Dev/test |
| `worker` | Runs are enqueued as `pending` rows; `app.worker` claims them | Production |

Mode is configuration, never per-request. All start endpoints dispatch through `services/dispatch.py`.

## 2. Durable queue semantics

The queue is the `workflow_runs` table itself — no broker.

- **Claim:** atomic `SELECT … FOR UPDATE SKIP LOCKED`; the claim sets `claimed_by`, `claimed_at`, heartbeat.
- **Heartbeat:** the executor renews `heartbeat_at` (`WORKFLOW_WORKER_HEARTBEAT_SECONDS`).
- **Lease recovery:** a run whose heartbeat is older than `WORKFLOW_WORKER_LEASE_SECONDS` is requeued (attempts+1) by another worker or a recovery pass.
- **Bounded failure:** after `WORKFLOW_WORKER_MAX_ATTEMPTS` (default 3) the run is marked `failed` with the reason — it never loops forever.
- **Idempotent re-runs:** generation and QC re-runs never duplicate items (uniqueness + plan derivation from persisted state).
- **Concurrency guard:** partial unique index `uq_workflow_runs_active_type_cycle` blocks two pending/running workflows of the same type per cycle.
- **Cancellation:** `POST /workflows/{id}/cancel` sets a cancel flag; the executor finalizes `cancelled` and refuses to overwrite it (worker-side `_finalize_cancelled`).

## 3. Workflow types and their triggers

| Type | Start endpoint | Precondition (backend-enforced) | Produces |
|---|---|---|---|
| `discovery` | `POST /cycles/{id}/discovery/start` | cycle exists; no active discovery | topics + topic_sources; auto-clustering afterwards |
| `research` | `POST /cycles/{id}/research/start` (or auto after approvals) | ≥1 approved topic; per-topic guard: only `approved` | research runs, sources, briefs |
| `content_generation` | `POST /cycles/{id}/content/start` | selections submitted (or approved set for Telegram) | persisted plan + content items |
| `quality_check` | `POST /cycles/{id}/quality/start` | generated items exist | quality checks + revisions routing |

## 4. State model

`workflow_runs.status`: `pending → running → completed | partial | failed | cancelled`

Entity states (authoritative vocabulary in `models/enums.py`):

- **Cycle:** pending → running → completed | partial | failed
- **Topic:** discovered → processed → scored → pending_approval → approved | rejected | deferred
- **ContentItem:** pending → generating → generated → quality_check → review → approved | rejected | failed
- **Publication:** unpublished → export_ready → published (publish_failed reserved for the Phase 6 publisher)

Transitions are validated in application services; the frontend renders them but never decides them.

## 5. Operations

```bash
python -m app.worker                     # long-running worker
python -m app.worker --once              # drain once (cron/systemd)
python -m app.worker --poll-seconds 5 --worker-id worker-1
WORKFLOW_WORKER_EMBEDDED=true            # worker thread inside the API process
curl $API/api/v1/workflows/queue         # pending/running/failed counts
```

Recovery after crash: pending runs are simply claimed again; abandoned leases are requeued by the next worker; after max attempts a run fails with an explicit error. In `background` mode, startup recovery fails orphaned runs so the user can safely re-start.

## 6. Extending

New workflow types must: define an executor function, register in `WorkflowType` enum + dispatch, derive their plan from persisted state (never from request payloads), persist progress for polling endpoints, and respect the idempotency rules above.
