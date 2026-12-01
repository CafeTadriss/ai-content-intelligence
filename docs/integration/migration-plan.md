# Migration Plan

Date: 2026-12-01
Revision: `f2a3b4c5d6e7_input_submissions`
Previous head: `e0f1a2b3c4d5`
Current head: `f2a3b4c5d6e7`

## 1. Summary

One additive Alembic migration introduces two tables for multi-source manual
input grouping. No existing table is altered, and no existing row is rewritten.

| Table | Purpose |
| --- | --- |
| `input_submissions` | Batch parent: category, label, note, actor, timestamps |
| `input_submission_items` | Join rows: `(submission_id, source_id, position)` |

Constraints:
- `input_submissions.category_id → categories.id` (`ON DELETE RESTRICT`).
- `input_submission_items.submission_id → input_submissions.id` (`ON DELETE CASCADE`).
- `input_submission_items.source_id → input_sources.id` (`ON DELETE CASCADE`).
- Unique `(submission_id, source_id)` so a source is attached once per batch.
- Indexes on `(category_id, created_at)` and `(submission_id, position)`.

## 2. Why additive

Adding `submission_id` to `input_sources` would couple batch lifecycle to source
processing, deduplication, and retry. The join table keeps each source
independently addressable; deleting a submission removes only membership rows,
not sources, and deleting a source removes only its membership row.

## 3. Compatibility

- Existing ingestion endpoints work unchanged without `submission_id`.
- Existing queries, indexes, and processing workers are untouched.
- New code paths are additive; rolling back the application leaves the new
  tables unused but harmless.

## 4. Upgrade procedure

```bash
cd backend
.venv/bin/alembic upgrade head
.venv/bin/alembic current   # expect f2a3b4c5d6e7 (head)
```

In Docker:

```bash
docker compose exec backend alembic upgrade head
docker compose exec backend alembic current
```

The migration was applied successfully to:
- the test database used by `pytest` (full chain replayed in the run);
- the live local Compose database.

## 5. Rollback procedure

```bash
cd backend
.venv/bin/alembic downgrade e0f1a2b3c4d5
```

This drops `input_submission_items` then `input_submissions`. Source rows are
not deleted. Application code must be rolled back to a revision that does not
reference the submission tables before/with this downgrade.

## 6. Data considerations

- No backfill is required: existing sources simply have no submission.
- Submission status/counts are derived at read time from item statuses, so no
  denormalized counters can drift.
- Unknown or future item statuses are counted as failed (never silently
  treated as success).

## 7. Verification

- `pytest -q` replays the full migration chain from scratch and passes (526
  tests).
- `alembic heads` reports `f2a3b4c5d6e7 (head)`.
- Live smoke test created a submission, attached a text source, observed
  `completed` with `{total: 1, succeeded: 1}`, and retried failed items (`200`).
