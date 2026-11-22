# Workflow: Manual Ingestion

**Status:** implemented (v0.3.0 features). Spec: `docs/INPUT_MODULES_SPEC.md`.

## 1. Sources accepted

| Type | Endpoint | Validation |
|---|---|---|
| Web URL | `POST /inputs/web` | SSRF-safe fetch; HTML/plain content-type whitelist; size cap |
| YouTube URL | `POST /inputs/youtube` | video-id parse; Data API v3 metadata (key) or oEmbed fallback (keyless) |
| Free text | `POST /inputs/text`, `/inputs/text/batch` | ≤100k chars; batch ≤50 |
| PDF | `POST /inputs/pdf` (multipart) | ≤20 MiB, ≤300 pages, magic-byte sniffing |
| Multi-source | batch endpoints + repeat submissions | each row deduplicated independently |

## 2. Shared Input Contract

Every source (manual **and** automated) is normalized to the same contract (`app/schemas/input_contract.py`): source type, title, description, URL, provider, extracted text, metadata, extracted-at, input method. Downstream modules (discovery, dedup, vector archive) never branch on "manual vs automated" except for priority.

## 3. Processing order

1. **Fetch** (via the safe provider for the type).
2. **Type detection** — explicit per endpoint; PDF magic bytes, YouTube id parse.
3. **Extract** content + metadata (OpenGraph/JSON-LD for web; video metadata; PDF text).
4. **Related/aggregate** — the source lands as a `source_item`/topic candidate; clustering groups same-subject sources into one opportunity.
5. **Deduplicate** — per-type dedup keys; a matching row is updated, not duplicated.
6. **→ Content Opportunity** — via the cycle's discovery flow + clustering (CORE-03).
7. **→ Processing queue** — input sources carry `processing_status` (`pending → completed | failed`) with retry.

## 4. Manual-over-automated promotion (mandate §6.1)

A manual submission whose dedup key matches an existing discovered row **promotes** that row to priority 1, preserves the previous discovery payload in `raw_metadata.discovery_history`, and resets processing to `pending`. Priority 1 rows are processed first; automated rows follow (single queue — no starvation mechanism is needed at current scale; the scheduler tick and `run-due` endpoint both enqueue at low priority).

## 5. Retry & failure

- `GET /inputs` lists with filters (type, method, status, category, q) + stats.
- `POST /inputs/{id}/retry` re-runs processing for manual web/YouTube rows.
- Failures keep the error message and never silently disappear.

## 6. Security

- Web fetch: SSRF-safe (scheme, DNS/IP, redirects, size, type, timeout) — see `providers/fetch/safe_http.py`.
- PDF: size/page caps; text-only extraction (no code execution).
- Raw HTML persisted only when `INPUT_STORE_RAW_HTML=true` (default false).
