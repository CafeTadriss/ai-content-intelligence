# Workflow: Automatic Discovery

**Status:** implemented (v0.3.0 features).

## 1. Sources (adapter model)

| Source | Adapter | Credential | Notes |
|---|---|---|---|
| YouTube | `providers/youtube/data_api.py` (+ oEmbed fallback) | `YOUTUBE_API_KEY` optional | search=100 quota units, read=1; per-run caps: `YOUTUBE_MAX_SEARCH_CALLS_PER_RUN` |
| Web search | `providers/search/duckduckgo.py` (ddgs + HTML fallback) | none | Persian-aware (`ir-fa` region, `Accept-Language: fa-IR` for fa queries) |
| RSS | `providers/rss/reader.py` (on SafeWebFetcher, ETag-aware) | none | per-category feed CRUD via `/discovery/rss-feeds` |
| Reddit | — | — | **Excluded** per SPEC §19; owner reaffirmed 2026-11-22. Adding one = new adapter + settings toggle, no orchestration change. |

## 2. Per-category settings

`category_discovery_settings` (one row per category, seeded idempotently): enabled flag, source toggles, languages (`fa`, `en`), domain filters, frequency hours (default weekly/168h), max results, lookback days. Managed via `GET/PUT /discovery/settings/{category_id}` and the **Discovery management page** (`/discovery`, restored 2026-11-22).

Keywords drive queries: grouped per category; Persian Academic keywords are YouTube-bound (per SPEC §8.3); `languages` on the category is stored/returned but keyword `language` remains the effective filter (known limitation, README).

## 3. Run orchestration

- `POST /discovery/runs` (or the page's run trigger) starts a `source_discovery_run` for a category: keywords → per-source adapters → normalization → dedup (per-type keys) → `input_sources` rows → downstream topic creation in the active cycle.
- Run record: per-source stats (found/created/duplicates/failed), quota accounting, errors, feed statuses. `GET /discovery/runs/{id}/sources` lists what a run produced.
- **Stale-run guard:** `DISCOVERY_ACTIVE_RUN_TIMEOUT_HOURS` bounds suppression windows for non-terminal runs (scheduler skips while active).
- **Fairness vs manual priority:** automated rows enqueue at normal priority; manual promotions take priority 1 (see [manual-ingestion.md](manual-ingestion.md)).

## 4. Scheduling

Two complementary mechanisms (mandate §6.2 + OPERATIONS):

1. **Opt-in in-process scheduler** — `DISCOVERY_SCHEDULER_ENABLED=true`, tick `DISCOVERY_SCHEDULER_TICK_SECONDS` (300s default); computes due categories from frequency and triggers runs.
2. **Deterministic cron entry point** — `POST /discovery/schedule/run-due`; the documented alternative for external cron/systemd. **This is the recommended production path** (browser-independent by construction).

## 5. Dedup & quota safety

- Dedup keys per source type; duplicates are counted per run, never re-ingested.
- YouTube quota guard per run; failures isolated per source — one broken feed never fails the run (AGENTS "عدم توقف جریان").
- Outbound calls: SSRF-safe fetch, timeouts, optional proxies (`SEARCH_PROXY_URL`, `YOUTUBE_PROXY_URL`).

## 6. UI

`/discovery` (restored 2026-11-22): settings cards per category, run panel (per-category trigger with polling), schedule overview + run-due, run history (paginated, expandable), RSS feed management. Cycle page additionally embeds quick tools (add manual source / run web-YT-RSS tools for the cycle).
