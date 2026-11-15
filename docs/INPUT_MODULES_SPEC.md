# CaféTadris — Input Modules Specification (Addendum)

**Manual Input + Automated Discovery**

| Property | Value |
|---|---|
| Document | INPUT_MODULES_SPEC.md |
| Status | Approved extension (product owner authorization, 2026-11-15) |
| Parent documents | `docs/SPEC.md`, `docs/AGENTS.md` |
| Owner | Technical Lead |
| Architecture | Modular Monolith (same deployable backend) |

---

## 0. Authorization and relationship to SPEC.md

`docs/SPEC.md` sections 7.3 and 19 list the following as deferred: YouTube Data API,
RSS ingestion, and automated scheduling. The product owner has explicitly authorized
these capabilities for this iteration, together with the Manual Input module and the
shared `Input Contract`.

Therefore, for this addendum only:

- YouTube Data API v3 discovery and YouTube metadata retrieval are **in scope**.
- RSS/Atom feed ingestion is **in scope**.
- A configurable discovery schedule is **in scope**.
- Manual input for web pages, YouTube videos, free text and PDF files is **in scope**.

Still explicitly **out of scope** (unchanged):

- Reddit and any Reddit ingestion.
- Speech-to-text, transcript extraction and audio/video processing.
- X/Twitter and Instagram scraping or discovery.
- OCR for scanned PDFs (status `no_extractable_text` is recorded instead).
- Image generation and automated publishing.

Everything else in `SPEC.md` and `AGENTS.md` — layering, contracts, persistence,
testing, security, traceability — continues to apply unchanged.

### 0.1. Conflict resolution rule

If this addendum conflicts with `SPEC.md`, this addendum wins **only** for the
input-source domain (tables, endpoints, screens, providers listed here). The weekly
72-output pipeline, the 15/15 approval rule, 7/7 selections and prompt rules are not
modified.

---

## 1. Scope and traceability matrix

Every required tool/capability from the product brief maps to a concrete deliverable.

### 1.1. Manual Input

| Requirement | Service / provider | Endpoint | Primary test |
|---|---|---|---|
| Web URL: validate + fetch + extract main text | `ManualWebInputService`, `SafeHttpFetcher`, `TrafilaturaExtractor`, `WebMetadataExtractor` | `POST /inputs/web` | `test_manual_input_web.py` |
| Web URL: title, description, author, publisher, dates, thumbnail, language | `WebMetadataExtractor`, `LanguageDetector` | `POST /inputs/web` | `test_manual_input_web.py` |
| Web URL: metadata survives when full text is not extractable | `ManualWebInputService` status mapping | `POST /inputs/web` | `test_manual_input_web.py` |
| Web URL: login-wall / restricted / unreachable status recorded | status mapping (`unavailable`, `partial_success`) | `POST /inputs/web` | `test_manual_input_web.py` |
| Web URL: publication date empty, never guessed | metadata extractor returns `None` | `POST /inputs/web` | `test_manual_input_web.py` |
| Web URL: original URL stored unmodified | `InputSource.original_url` | `POST /inputs/web` | `test_input_contract.py` |
| Web URL: raw HTML optionally retained | `FileStorage` + `INPUT_STORE_RAW_HTML` | `POST /inputs/web` | `test_manual_input_web.py` |
| YouTube URL: validate + extract video id | `YouTubeUrlParser` | `POST /inputs/youtube` | `test_manual_input_youtube.py` |
| YouTube URL: title, description, channel, published_at, duration | `YouTubeDataProvider` (`videos.list`), `channels.list` | `POST /inputs/youtube` | `test_manual_input_youtube.py` |
| YouTube URL: statistics with `null` when unavailable | `YouTubeVideo.statistics` | `POST /inputs/youtube` | `test_manual_input_youtube.py` |
| YouTube URL: deleted/private/unavailable recorded | `ProviderError` mapping | `POST /inputs/youtube` | `test_manual_input_youtube.py` |
| YouTube URL: `video_id` is the dedupe identity | dedupe key `youtube:{video_id}` | `POST /inputs/youtube` | `test_input_contract.py` |
| YouTube URL: partial field failures do not erase successes | merge policy in service | `POST /inputs/youtube` | `test_manual_input_youtube.py` |
| YouTube URL: **no** transcript / STT | not implemented (scope) | — | — |
| Free text: validation, trimming, structure preserved | `ManualTextInputService` | `POST /inputs/text` | `test_manual_input_text.py` |
| Free text: character/word counts + language | `ManualTextInputService`, `LanguageDetector` | `POST /inputs/text` | `test_manual_input_text.py` |
| Free text: raw text kept, normalized copy separate | `raw_content.text` + `raw_content.normalized_text` | `POST /inputs/text` | `test_manual_input_text.py` |
| Free text: configurable length limit | `INPUT_TEXT_MAX_CHARS` | `POST /inputs/text` | `test_manual_input_text.py` |
| Free text: multiple texts at once | `POST /inputs/text/batch` | `POST /inputs/text/batch` | `test_manual_input_text.py` |
| PDF: format/size/page validation | `ManualPdfInputService`, `LocalFileStorage` | `POST /inputs/pdf` | `test_manual_input_pdf.py` |
| PDF: store original file unmodified + address | `LocalFileStorage`, `raw_metadata.file` | `POST /inputs/pdf` | `test_manual_input_pdf.py` |
| PDF: page count + text extraction + language | `PdfTextExtractor` (pypdf) | `POST /inputs/pdf` | `test_manual_input_pdf.py` |
| PDF: scanned file → `no_extractable_text`, file still stored | service status mapping | `POST /inputs/pdf` | `test_manual_input_pdf.py` |
| PDF: SHA256 dedupe | dedupe key `pdf:{sha256}` | `POST /inputs/pdf` | `test_input_contract.py` |

### 1.2. Automated Discovery

| Requirement | Service / provider | Endpoint | Primary test |
|---|---|---|---|
| Per-category discovery settings (enabled, languages, sources, schedule) | `CategoryDiscoverySetting`, `DiscoverySettingsService` | `GET/PUT /discovery/settings` | `test_discovery_settings.py` |
| Keywords never hardcoded; independent per category | `Keyword` table (existing) + settings response projection | `GET /discovery/settings` | `test_discovery_settings.py` |
| YouTube Latest discovery | `YouTubeDiscoveryService.discover_latest` | `POST /discovery/runs` | `test_discovery_youtube.py` |
| YouTube Popular discovery | `YouTubeDiscoveryService.discover_popular` | `POST /discovery/runs` | `test_discovery_youtube.py` |
| Latest + Popular merged, deduped by `video_id` | `YouTubeDiscoveryService` merge step | `POST /discovery/runs` | `test_discovery_youtube.py` |
| Video + channel + statistics retrieval | `YouTubeDataProvider` | `POST /discovery/runs` | `test_discovery_youtube.py` |
| Statistics timestamped at retrieval | `raw_metadata.statistics_captured_at` | `POST /discovery/runs` | `test_discovery_youtube.py` |
| API key in env; quota managed | `YOUTUBE_API_KEY`, `youtube_max_search_calls_per_run` | — | `test_discovery_youtube.py` |
| One video failure does not abort the run | per-item error isolation | `POST /discovery/runs` | `test_discovery_youtube.py` |
| Web search discovery per keyword | `WebSearchDiscoveryService`, `SearchProvider` | `POST /discovery/runs` | `test_discovery_web.py` |
| Domain preference / restriction | `CategoryDiscoverySetting.domains` | `POST /discovery/runs` | `test_discovery_web.py` |
| Publisher / date / thumbnail enrichment (optional, capped) | `WebMetadataExtractor`, `web_discovery_enrich_limit` | `POST /discovery/runs` | `test_discovery_web.py` |
| Same/canonical URL never stored twice | canonical dedupe key | `POST /discovery/runs` | `test_discovery_web.py` |
| Matched keyword stored per result | `discovery.matched_keywords` | `POST /discovery/runs` | `test_discovery_web.py` |
| RSS: per-feed enable, interval, max items | `RssFeed`, `DiscoverySettingsService` | `GET/POST/PATCH /discovery/rss-feeds` | `test_discovery_rss.py` |
| RSS: title, link, summary, author, date, thumbnail, item id | `FeedReader` + `feedparser` | `POST /discovery/runs` | `test_discovery_rss.py` |
| RSS: ETag / Last-Modified conditional requests | `RssFeed.etag`, `last_modified` | `POST /discovery/runs` | `test_discovery_rss.py` |
| RSS: one broken feed does not stop others | per-feed error isolation | `POST /discovery/runs` | `test_discovery_rss.py` |
| RSS: previous items not re-inserted | `item_id` / URL dedupe | `POST /discovery/runs` | `test_discovery_rss.py` |
| Configurable weekly default schedule | `schedule_frequency`, `schedule_interval_hours` | `GET /discovery/schedule` | `test_discovery_settings.py` |
| Run history + method + discovered_at | `SourceDiscoveryRun`, `discovery.*` | `GET /discovery/runs` | `test_discovery_runs.py` |

### 1.3. Shared contract

| Requirement | Deliverable | Test |
|---|---|---|
| One standardized `Input Contract` for all sources | `app/schemas/input_contract.py`, `InputSource` model | `test_input_contract.py` |
| Manual priority = 1, automated priority = 2 | `priority_for(input_method)` | `test_input_contract.py` |
| Both paths validated and deduplicated | `InputSourceService.ingest` | `test_input_contract.py` |
| Type-specific fields preserved in `raw_metadata` | contract serializer | `test_input_contract.py` |
| Missing optional field never fails the operation | contract validation rules | `test_input_contract.py` |
| Raw data never overwritten by normalized data | separate columns/keys | `test_input_contract.py` |
| Per-source independent processing status | `processing_status` | `test_input_contract.py` |
| Errors persisted | `error` JSONB + run errors | `test_input_contract.py` |
| Incomplete source still forwarded to processing | non-blocking statuses | `test_input_contract.py` |

---

## 2. Architecture

### 2.1. Module map (follows existing repository conventions)

```text
backend/app/
├── api/v1/
│   ├── inputs.py                  # Manual Input endpoints + source listing
│   └── source_discovery.py        # settings, runs, schedule, RSS feeds
├── models/
│   └── sources.py                 # InputSource, CategoryDiscoverySetting,
│                                  # RssFeed, SourceDiscoveryRun
├── repositories/
│   └── sources.py                 # InputSourceRepository, SettingRepository,
│                                  # RssFeedRepository, RunRepository
├── schemas/
│   ├── input_contract.py          # the shared contract (read model)
│   └── sources.py                 # request/response schemas
├── services/
│   ├── input_sources.py           # contract creation, dedupe, priority upgrade
│   ├── manual_input.py            # orchestration for 4 manual types
│   ├── source_discovery.py        # run orchestration
│   ├── discovery_settings.py      # category settings + schedule calculation
│   └── discovery_scheduler.py     # optional in-process due-run tick
├── providers/
│   ├── youtube/
│   │   ├── base.py                # Protocol + normalized dataclasses + errors
│   │   ├── data_api.py            # YouTube Data API v3 adapter
│   │   └── oembed.py              # keyless partial fallback for manual input
│   ├── rss/
│   │   ├── base.py                # FeedItem / FeedFetchResult
│   │   └── reader.py              # safe fetch + feedparser parsing
│   ├── web/
│   │   └── metadata.py            # OG/meta/canonical/JSON-LD metadata extractor
│   ├── pdf/
│   │   └── extractor.py           # pypdf text + page count
│   └── storage/
│       ├── base.py                # FileStorage protocol
│       └── local.py               # local filesystem adapter
└── shared/
    └── language.py                # deterministic language heuristic
```

No new microservice, queue or distributed component is introduced. The existing
in-process persisted runner pattern is reused for automated discovery.

### 2.2. Dependency direction

`api → services → repositories/models` and `services → provider protocols`.
Provider modules never import services. Services never import FastAPI or SQLAlchemy
provider row types. All vendor payloads are normalized at the adapter boundary.

### 2.3. Reused infrastructure

- `app/providers/fetch/safe_http.py` — SSRF-safe fetch for web input, enrichment and RSS.
- `app/providers/extraction/trafilatura.py` — main article text extraction.
- `app/providers/search/duckduckgo.py` — web search discovery.
- `app/core/errors.py` — `AppError`, `ProviderError`, `BusinessRuleError`.
- `app/services/workflows.py` persistence pattern for background execution.

---

## 3. Data model

All timestamps are UTC (`TIMESTAMPTZ`). UUID primary keys. JSONB only for
provider-specific/raw payloads. Enums are stored as strings, matching the existing
codebase.

### 3.1. `input_sources`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | exposed as `source_id` |
| `source_type` | varchar(16) | `web`, `youtube`, `text`, `pdf`, `rss` |
| `input_method` | varchar(16) | `manual`, `automated` |
| `priority` | int | 1 manual, 2 automated |
| `category_id` | UUID FK categories | RESTRICT |
| `original_url` | varchar(2048) null | stored verbatim |
| `canonical_url` | varchar(2048) null | null if unknown |
| `title` | varchar(500) null | |
| `description` | text null | |
| `author` | varchar(255) null | |
| `publisher` | varchar(255) null | |
| `language` | varchar(16) null | heuristic detection |
| `thumbnail_url` | varchar(2048) null | |
| `published_at` | timestamptz null | never guessed |
| `content_updated_at` | timestamptz null | source-declared update time |
| `raw_metadata` | jsonb | type-specific raw fields |
| `raw_content` | jsonb | `{text, normalized_text, content_available, statistics, extraction_method}` |
| `discovery` | jsonb | `{discovery_method, discovery_run_id, matched_keywords}` |
| `user_metadata` | jsonb | `{note, tags}` |
| `submitted_at` | timestamptz null | manual path |
| `discovered_at` | timestamptz null | automated path |
| `processing_status` | varchar(32) | see §6 |
| `dedupe_key` | varchar(512) null | unique index when not null |
| `error` | jsonb | `{stage, code, message, retryable}` |
| `created_at`, `updated_at` | timestamptz | |

Indexes: unique `dedupe_key`; `(source_type, created_at desc)`;
`(input_method, priority)`; `(category_id, processing_status)`;
GIN on `raw_metadata` is **not** added (no query need).

### 3.2. `category_discovery_settings`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `category_id` | UUID FK categories unique | |
| `enabled` | bool | default true |
| `languages` | jsonb | e.g. `["fa","en"]` |
| `sources` | jsonb | `{"youtube":{"enabled":true},"web":{...},"rss":{...}}` |
| `domains` | jsonb | preferred/restricted domains for web search |
| `schedule_frequency` | varchar(16) | `daily`, `weekly`, `monthly` |
| `schedule_interval_hours` | int | default 168 |
| `max_results` | int | per source, default 20 |
| `lookback_days` | int | latest-video window, default 30 |
| `last_run_at` | timestamptz null | |
| `created_at`, `updated_at` | timestamptz | |

**Keyword storage decision:** keywords remain in the existing `keywords` table
(category-scoped, language and `target_source` aware). The settings API exposes them
read-only in its response for contract completeness. Keyword edits continue through
the existing `/keywords` endpoints; this avoids two competing sources of truth.
This is a deliberate, documented adaptation of the brief's example JSON.

### 3.3. `rss_feeds`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `category_id` | UUID FK categories | RESTRICT |
| `feed_url` | varchar(2048) | unique with category |
| `source_name` | varchar(255) | |
| `enabled` | bool | default true |
| `check_interval_minutes` | int | default 1440 |
| `max_items` | int | default 20 |
| `last_checked_at` | timestamptz null | |
| `etag` | varchar(512) null | |
| `last_modified` | varchar(128) null | |
| `last_status` | varchar(32) null | |
| `last_error` | text null | |
| `consecutive_failures` | int | default 0 |
| `created_at`, `updated_at` | timestamptz | |

### 3.4. `source_discovery_runs`

| Column | Type | Notes |
|---|---|---|
| `id` | UUID PK | |
| `label` | varchar(32) unique | `run_2026_001` |
| `status` | varchar(32) | pending/running/completed/partial/failed |
| `trigger` | varchar(16) | `manual`, `scheduled` |
| `category_ids` | jsonb | requested categories |
| `sources_requested` | jsonb | requested methods |
| `stats` | jsonb | per-source found/created/duplicates/failed |
| `errors` | jsonb | isolated per-item errors |
| `started_at`, `completed_at` | timestamptz null | |
| `created_at` | timestamptz | |

---

## 4. Shared Input Contract

Canonical API representation (exact field names):

```json
{
  "source_id": "uuid",
  "source_type": "web",
  "input_method": "manual",
  "priority": 1,
  "category_id": "uuid",
  "original_url": "https://example.com/article",
  "canonical_url": "https://example.com/article",
  "title": "Article Title",
  "description": "Article Description",
  "author": null,
  "publisher": null,
  "language": "en",
  "thumbnail_url": null,
  "published_at": null,
  "content_updated_at": null,
  "raw_metadata": {},
  "raw_content": {"text": "...", "content_available": true, "statistics": {}},
  "discovery": {"discovery_method": null, "discovery_run_id": null, "matched_keywords": []},
  "user_metadata": {"note": null, "tags": []},
  "timestamps": {"submitted_at": "2026-11-01T10:00:00Z", "discovered_at": null},
  "processing_status": "pending",
  "error": null,
  "created_at": "2026-11-01T10:00:00Z",
  "updated_at": "2026-11-01T10:00:00Z"
}
```

Rules:

1. `source_id` is always server-generated and unique.
2. `priority` is derived, never client-supplied.
3. Type-specific payloads live under `raw_metadata` and are never flattened.
4. Optional/absent fields are `null` (or omitted inside JSONB), never sentinel values.
5. `raw_content.text` is never replaced by `normalized_text`.
6. A source is persisted even when metadata is partial; `processing_status` states why.
7. Errors are recorded per source; ingestion never returns a bare 500 for provider gaps.

---

## 5. Deduplication and priority rules

Dedupe key derivation:

| Type | Key |
|---|---|
| YouTube | `youtube:{video_id}` |
| Web (manual/discovery/RSS article) | `web:{normalized_canonical_url}` |
| RSS item | `rss:{item_id}`; fallback `web:{canonical_url}` |
| PDF | `pdf:{sha256}` |
| Free text | `text:{category_slug}:{sha256(normalized_text)}` |

Normalization of URL: lowercase scheme/host, strip default port, remove fragment,
remove tracking params (`utm_*`, `fbclid`, `gclid`, `ref`, `source`), sort remaining
query params, keep path case.

Ingestion algorithm (single transaction):

1. Compute `dedupe_key`. If it is `None`, create a new source.
2. Look up an existing source by key.
3. If none → create with derived priority and status.
4. If exists and the new input is **manual** while the existing is **automated**:
   promote to manual (`input_method=manual`, `priority=1`), merge `user_metadata`,
   set `submitted_at`, preserve discovery info in `discovery_history`, reset
   `processing_status` to `pending`, and return `upgraded: true`.
5. Otherwise return the existing source unchanged with `deduplicated: true`.
6. Response: `{source, deduplicated, upgraded}`.

Manual input never bypasses validation or deduplication. Priority affects only the
processing queue order, never correctness.

---

## 6. Status and error model

`processing_status` values (all requested by the brief):

- `pending` — persisted, waiting for Input Processing.
- `processing` — reserved for the downstream processor.
- `success` — full content available.
- `partial_success` — metadata stored, content incomplete.
- `failed` — unexpected failure; `error` explains.
- `no_extractable_text` — file/page fetched but no text (e.g. scanned PDF).
- `unavailable` — upstream refused or resource missing (401/403/404/410/private).
- `duplicate` — reserved for a duplicate record retained for audit.

`error` JSONB shape:

```json
{"stage": "fetch|extract|metadata|provider|storage", "code": "http_403|quota_exceeded|no_text|invalid_format", "message": "...", "retryable": true}
```

Provider errors map to HTTP:
`ProviderError` → 502 with structured code; `UpstreamTimeoutError` → 504; validation
problems → 422; unknown → 500. No stack traces or secrets leak to the client.

Retry policy: transient provider failures are retried by the existing tenacity-based
client policy (max 2 attempts, exponential backoff). Retries are idempotent because
dedupe keys are stable.

---

## 7. Manual input behavior

### 7.1. Web URL

1. Validate scheme/host through the SSRF guard (no localhost, private IPs, link-local,
   metadata IPs; revalidate redirects; ports 80/443 only).
2. Fetch with timeout, byte cap and allowed content types.
3. Extract metadata: `<title>`, `og:title`, `meta[name=description]`,
   `og:description`, `meta[name=author]`, `article:author`, `og:site_name`,
   `article:published_time`, `article:modified_time`, `og:image`, `<link rel=canonical>`,
   JSON-LD `NewsArticle`/`Article` when present.
4. Extract main text with Trafilatura (fallback BeautifulSoup paragraph join).
5. Detect language from extracted text (fallback title/description).
6. Persist: original URL verbatim, canonical URL when discovered, metadata, text.
7. Status: `success` when text exists; `partial_success` when only metadata exists;
   `unavailable` for blocked/login/404; `failed` otherwise.
8. Raw HTML is stored only when `INPUT_STORE_RAW_HTML=true`, under `raw/{yyyy}/{sha}.html`.

Never invent a publication date. If no date is found it stays `null`.

### 7.2. YouTube URL

Accepted forms: `youtube.com/watch?v=`, `youtu.be/`, `youtube.com/shorts/`,
`youtube.com/embed/`, `m.youtube.com`. Anything else is a 422 validation error.

1. Fetch `videos.list` (`snippet,contentDetails,statistics`) and `channels.list`
   (`snippet,statistics`) when an API key is configured.
2. Without a key (or on quota/auth failure) use the oEmbed endpoint for title,
   channel name and thumbnail, and record `metadata_status: partial_success`.
3. Store video id, duration (ISO-8601 plus seconds), statistics with `captured_at`,
   channel block, thumbnail, and detected language (`defaultAudioLanguage` or heuristic).
4. Deleted/private videos produce `unavailable` with a structured error.
5. Field-level failure keeps successfully retrieved fields; nothing is rolled back.
6. No transcript, caption download or speech-to-text is performed.

### 7.3. Free text

1. Reject empty/whitespace-only input (422).
2. Trim leading/trailing whitespace and normalize line endings to `\n`; collapse 3+
   blank lines to 2. Paragraph order and wording are preserved.
3. Store the trimmed original in `raw_content.text`; store the normalized copy in
   `raw_content.normalized_text` when it differs.
4. Compute character count (excluding trailing whitespace) and word count.
5. Detect language; record `submitted_at`.
6. Enforce `INPUT_TEXT_MAX_CHARS` (default 100000) with a clear 422 message.
7. Batch endpoint accepts 1–50 items and reports per-item results; one failure does
   not roll back the others.

### 7.4. PDF

1. Validate extension and magic bytes (`%PDF`), MIME `application/pdf`.
2. Enforce `INPUT_PDF_MAX_BYTES` (default 20 MiB) and `INPUT_PDF_MAX_PAGES`
   (default 300).
3. Compute SHA256; store the untouched file at `documents/{yyyy}/{sha256}.pdf`.
4. Extract text page by page with pypdf; record `page_count`, `text_page_count`.
5. No text → status `no_extractable_text`, file stored, `error.code=no_text`.
6. Title resolution: user title → PDF `/Title` metadata → filename stem.
7. Detect language from extracted text.

Storage adapter contract: `save(key, data, content_type) -> StoredFile`,
`read(key) -> bytes`, `exists(key)`, `delete(key)`; local backend under
`STORAGE_ROOT` (default `backend/var/storage`), path traversal rejected, atomic write.

---

## 8. Automated discovery behavior

### 8.1. Per-category settings

Each category has independent settings. Discovery reads only active keywords
(`target_source` matching the source). No keyword list lives in code.

`GET /discovery/settings` returns, per category: `enabled`, `languages`, `keywords`
(read-only projection), `sources`, `domains`, `schedule`, `max_results`,
`lookback_days`, `last_run_at`, `next_run_at`.

### 8.2. Run lifecycle

`POST /discovery/runs` accepts:

```json
{
  "category_ids": ["uuid"],
  "sources": ["youtube_latest", "youtube_popular", "web_search", "rss"],
  "trigger": "manual"
}
```

Defaults: all enabled categories, all sources enabled in their settings. The endpoint
returns 202 with the run id and executes in the background using the existing
`BackgroundTasks` pattern. Status and stats are polled via `GET /discovery/runs/{id}`.

Run status: `pending → running → completed | partial | failed`. `partial` when at least
one source succeeded and at least one item/source failed. Per-item failures are
collected in `errors` and never abort sibling work.

### 8.3. YouTube Latest

For each active YouTube keyword of the category (cap: `youtube_max_search_calls_per_run`,
default 5 per category, deduplicated case-insensitively):

1. `search.list` with `order=date`, `publishedAfter = now - lookback_days`,
   `type=video`, `maxResults=min(setting.max_results, 25)`, `relevanceLanguage`.
2. Collect video ids; batch `videos.list` in chunks of 50; `channels.list` for unique
   channel ids.
3. Merge results, dedupe by `video_id` (a video matched by several keywords keeps all
   matched keywords).
4. Persist with `discovery_method=latest`, `discovered_at`, run id.
5. Quota accounting: each `search.list` = 100 units, `videos.list`/`channels.list` = 1
   unit per call. Estimated usage is recorded in run stats. If the daily budget
   (`YOUTUBE_DAILY_QUOTA_UNITS`, default 10000) would be exceeded, the run stops that
   source with a `quota_exceeded` error instead of failing everything.

### 8.4. YouTube Popular

Same pipeline with `order=viewCount`, no `publishedAfter` in the request; the
publication window is applied locally after `videos.list`. `discovery_method=popular`.
Latest and Popular are separate operations with separate ordering criteria; their
results are merged and deduplicated by `video_id`.

### 8.5. Web Search

For each active web keyword (cap `web_max_queries_per_run`, default 10 per category):

1. Run the configured `SearchProvider` (DuckDuckGo adapter).
2. If `domains` is configured, append `site:` restrictions (positive list) in a
   deterministic round-robin; record the domain constraint in discovery metadata.
3. Take top `setting.max_results`; drop non-http(s) URLs.
4. Canonicalize URLs; skip ones already stored.
5. Optionally enrich up to `web_discovery_enrich_limit` results per run (default 5):
   safe fetch + metadata extraction for publisher/date/thumbnail/description.
6. Persist with `discovery_method=web_search`, `matched_keywords`, run id, `discovered_at`.
7. A search failure for one keyword is recorded and the next keyword continues.

Search-result presence is not editorial approval. Sources are ingested as `pending`
for the downstream Input Processing module.

### 8.6. RSS

For each enabled feed of the category:

1. Load the feed with conditional headers `If-None-Match` / `If-Modified-Since`.
2. `304` → record `not_modified`, keep prior ETag/Last-Modified, no items.
3. Parse with `feedparser`; take the newest `max_items` items.
4. Item identity: `id`/`guid` if present, else normalized link. Skip already-stored keys.
5. Persist title, link, summary, author, published date, thumbnail (media/enclosure),
   feed metadata, `discovery_method=rss`, run id.
6. Update `last_checked_at`, ETag, Last-Modified, status, failure counter.
7. Feed-level errors are isolated; other feeds continue. No full-article extraction at
   discovery time (that belongs to Input Processing / Research).

### 8.7. Schedule

- Default frequency: `weekly` (168 h), configurable per category to daily/monthly or a
  custom hour interval.
- `GET /discovery/schedule` returns `last_run_at`, `next_run_at`, `due` per category.
- `POST /discovery/schedule/run-due` creates runs for due categories (idempotent within
  the same minute; an active run for a category suppresses a second one).
- Optional in-process scheduler: enabled only with `DISCOVERY_SCHEDULER_ENABLED=true`;
  ticks every `DISCOVERY_SCHEDULER_TICK_SECONDS` (default 300) and calls the same
  due-run service. Default is **off** so tests and local development stay deterministic.
  External cron/CI may call `run-due` instead; the service layer is identical.

---

## 9. Configuration

New environment variables (documented in `.env.example`):

```text
# YouTube
YOUTUBE_API_KEY=
YOUTUBE_API_BASE_URL=https://www.googleapis.com/youtube/v3
YOUTUBE_OEMBED_FALLBACK=true
YOUTUBE_DAILY_QUOTA_UNITS=10000
YOUTUBE_MAX_SEARCH_CALLS_PER_RUN=5

# Automated discovery
DISCOVERY_SCHEDULER_ENABLED=false
DISCOVERY_SCHEDULER_TICK_SECONDS=300
WEB_DISCOVERY_MAX_QUERIES_PER_RUN=10
WEB_DISCOVERY_ENRICH_LIMIT=5
RSS_USER_AGENT=CafeTadrisFeedBot/1.0 (+https://cafetadris.com)

# Manual input / storage
INPUT_TEXT_MAX_CHARS=100000
INPUT_TEXT_BATCH_LIMIT=50
INPUT_PDF_MAX_BYTES=20971520
INPUT_PDF_MAX_PAGES=300
INPUT_STORE_RAW_HTML=false
STORAGE_BACKEND=local
STORAGE_ROOT=var/storage
```

`YOUTUBE_API_KEY` is a `SecretStr`, never logged, never returned by the API.

---

## 10. API surface (`/api/v1`)

### Manual input

| Method | Path | Purpose |
|---|---|---|
| POST | `/inputs/web` | Ingest a web article URL |
| POST | `/inputs/youtube` | Ingest a YouTube URL |
| POST | `/inputs/text` | Ingest one free-text item |
| POST | `/inputs/text/batch` | Ingest up to 50 texts |
| POST | `/inputs/pdf` | Upload and ingest a PDF (multipart) |
| GET | `/inputs` | List sources (filters: type, method, category, status, q, page) |
| GET | `/inputs/{source_id}` | Source detail (full contract) |
| POST | `/inputs/{source_id}/retry` | Re-run extraction when `retryable` |
| GET | `/inputs/stats` | Counts by method/type/status for the dashboard |

### Automated discovery

| Method | Path | Purpose |
|---|---|---|
| GET | `/discovery/settings` | All category settings |
| GET | `/discovery/settings/{category_id}` | One category settings |
| PUT | `/discovery/settings/{category_id}` | Update sources/languages/schedule/domains |
| GET | `/discovery/runs` | Run history (paginated) |
| POST | `/discovery/runs` | Start a run (202) |
| GET | `/discovery/runs/{run_id}` | Run detail + stats + errors |
| GET | `/discovery/runs/{run_id}/sources` | Sources created by a run |
| GET | `/discovery/rss-feeds` | List feeds |
| POST | `/discovery/rss-feeds` | Create feed |
| PATCH | `/discovery/rss-feeds/{feed_id}` | Update feed |
| DELETE | `/discovery/rss-feeds/{feed_id}` | Delete feed |
| GET | `/discovery/schedule` | Due/next-run overview |
| POST | `/discovery/schedule/run-due` | Trigger due categories |

All list endpoints return the existing `Page[T]` envelope. All errors use the existing
error envelope.

---

## 11. Frontend

New screens (App Router, strict TypeScript, Persian RTL, existing UI primitives):

1. `/inputs` — «منابع ورودی»:
   - Four tabs: صفحه وب، یوتیوب، متن آزاد، PDF.
   - Forms with category selector, note, tags and inline validation.
   - Result panel showing the standardized contract and processing status.
   - Recent sources table with filters and status badges; link to detail.
2. `/inputs/[sourceId]` — source detail: metadata, extracted text preview, discovery
   context, error details, retry action when applicable.
3. `/discovery` — «کشف خودکار»:
   - Category cards showing enabled state, languages, source toggles, schedule, next run.
   - Per-category save with optimistic feedback.
   - «اجرای کشف» button with source selection; running-state polling.
   - Run history table with stats and per-item errors.
   - RSS feeds management (add/edit/enable/delete, last check, failure count).
4. Sidebar: new group «ورودی منابع» with «منابع دستی» (`/inputs`) and «کشف خودکار»
   (`/discovery`).
5. `/` dashboard: add input-source counters (manual vs automated, per type, failed).

No business rule is enforced only on the client; counts and validations come from the
backend. Next.js 16 App Router rules apply (see `frontend/AGENTS.md`; read the bundled
docs before coding).

---

## 12. Testing plan

All tests are offline and deterministic; no real YouTube/DuckDuckGo/RSS calls.

Backend unit:

- URL canonicalization and dedupe keys (web/youtube/pdf/text/rss).
- Manual priority promotion (automated → manual) and dedupe no-op.
- Text normalization, counts, language heuristic, length limit, batch isolation.
- Web metadata extraction from HTML fixtures (OG, JSON-LD, canonical, missing dates).
- YouTube URL parsing (all accepted forms, rejects others).
- PDF extraction (text PDF, scanned PDF, limits) using generated bytes.
- RSS parsing fixtures (RSS 2.0, Atom, item id fallback, 304).
- YouTube discovery merge latest+popular, keyword matching, quota stop, item isolation.
- Web discovery domain restriction, enrichment cap, canonical dedupe.
- Run status aggregation (`completed` vs `partial`).

Backend integration (PostgreSQL):

- Migration applies and new tables/constraints exist.
- API contracts for every endpoint, validation errors, pagination.
- Background run execution completed synchronously in tests.
- Idempotent re-run: no duplicate sources.

Frontend:

- `npm run typecheck` and `npm run build` pass.
- Manual input and discovery screens render with loading/error/empty states.

Security:

- SSRF guard blocks private hosts for manual web/RSS/enrichment.
- Uploaded files validated before extraction; storage keys sanitized.
- API key never appears in responses or logs.

---

## 13. Milestones

| Milestone | Deliverable | Acceptance |
|---|---|---|
| IM1 — Contract core | enums, models, migration, repositories, `InputSourceService` (dedupe/priority), contract schemas, tests | migration applies; dedupe/priority tests green |
| IM2 — Manual input | web/youtube/text/pdf providers + services + endpoints + tests | 4 input types produce valid contracts; failures isolated; tests green |
| IM3 — Automated discovery | YouTube/Web/RSS adapters, run orchestration, settings, schedule, endpoints + tests | mocked run ingests sources for all 3 methods; partial/failed reported; tests green |
| IM4 — Frontend | `/inputs`, `/inputs/[id]`, `/discovery`, sidebar, dashboard counters | typecheck + build pass; states handled |
| IM5 — Verification | docs, `.env.example`, seed of settings/feeds (optional), full test/lint/build, review report | full suite green; traceability matrix satisfied |

Definition of done for this addendum: every row in §1 has code + a passing test, all
sources deliver the §4 contract, and the existing 30-test baseline still passes.

---

## 14. Known limitations / accepted trade-offs

- Language detection is a deterministic script/ratio heuristic, not a full ML model.
  Good enough to populate `language`; replaceable behind `app/shared/language.py`.
- YouTube quota is estimated and enforced per run; `search.list` is expensive, so the
  per-run search cap defaults to 5 per category.
- Web discovery enrichment is capped to keep runs fast; missing metadata stays `null`
  (Input Processing/Research can complete it).
- RSS discovery stores feed-level content only; full article extraction is deferred to
  the processing/research stages, as required by the brief.
- The scheduler is opt-in and in-process; it can be replaced by an external cron or a
  future queue without touching services.
- No authentication in the MVP (existing decision); reviewer/operator identifiers are
  still recorded for auditability where applicable.
