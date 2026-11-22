# Testing Strategy

## 1. Suites

| Suite | Command | State (2026-11-22) |
|---|---|---|
| Backend unit+integration+e2e | `cd backend && DATABASE_URL=postgresql+psycopg://cafetadris:change-me@127.0.0.1:5433/cafetadris_test .venv/bin/pytest -q` | **291 passed** |
| Lint | `.venv/bin/ruff check app` (+ `ruff format --check app tests`) | clean |
| Frontend types | `cd frontend && npm run typecheck` | clean |
| Frontend build | `npm run build` | success (19 routes) |
| Frontend tests (Playwright) | — | **not present** (SPEC §9.9 asks for it on critical flows) |

## 2. Hermetic guarantees

- `tests/conftest.py` **hard-aborts** unless `DATABASE_URL` names a DB ending `_test` (protects the dev DB; TRUNCATE between tests; schema rebuilt via Alembic once per session).
- Network is never called: `LLM_PROVIDER=mock` forced; `YOUTUBE_API_KEY`, `IMAGE_API_KEY`, `IMAGE_PROVIDER_BASE_URL`, `IMAGE_MODEL_NAME` are force-emptied (process env beats the `.env` file in pydantic precedence); search/fetch/extractor have `fake_*` fixtures.
- `get_settings.cache_clear()` must follow any env change in tests (see `test_phase1_auth.py` pattern).

## 3. What the suite covers (mandatory business rules)

- Weekly-cycle invariants: 30/30 discovery, 15/15 approval, 7/7 reels, 7/7 long-form (shared blog+youtube), 30 telegram, 72 total; idempotent re-runs.
- Discovery: runs, per-source stats, RSS, YouTube quotas, settings, web discovery; manual input contract (web/YT/text/PDF); promotion semantics.
- Research: multi-tool candidate gathering with provenance; brief validation (`needs_review`); truncation rejection (`finish_reason=="length"`); approval gate (no research for unapproved topics).
- Content: writer schemas (language/length/template/URLs/fidelity); QC dimensions; bounded revisions; duplicate gate (FORBIDDEN / ALLOWED_WITH_NOTE + distinctness note).
- Workflows: worker claim/heartbeat/lease/bounded failure; queue stats; cancellation; dispatch modes.
- Visual: prompt composition without provider; exact-prompt generation; upload validation (type/magic/size); asset exclusivity; approval revocation on edit.
- Auth: hash round-trip; token tamper/expiry; 401/403 role matrix; login failures; publish confirmation idempotency; auth-CLI bootstrap (8 tests).
- E2E: full HTTP-driven weekly cycle (`test_weekly_cycle.py`, `test_cycle_inputs_e2e.py` incl. publish gate).

## 4. Testing rules for new features (AGENTS §14)

1. Business rules in services — test with fakes, no network, deterministic.
2. Every new API surface: success + validation-failure + auth-matrix (401/403) cases.
3. Every migration: covered by the upgrade/downgrade cycle in the suite setup.
4. External providers: adapter + factory + a fake in `conftest`/fakes module; never call live endpoints in tests.
5. Publishing (Phase 6) must add: duplicate-send prevention, caption-split policy, retry-with-backoff, cancel-scheduled, rate-limit (429) handling — all with fakes.
6. Blog (Phase 5) must add: draft-not-public guard, slug uniqueness, sanitize-on-render, lifecycle transitions.

## 5. Running focused suites

```bash
.venv/bin/pytest -q tests/test_weekly_cycle.py
.venv/bin/pytest -q tests/test_seed_migrations.py
.venv/bin/pytest -q tests/test_api.py tests/test_content_generation.py
.venv/bin/pytest -q tests/test_auth_cli.py
```
