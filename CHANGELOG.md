# Changelog

All notable changes to CaféTadris are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project uses [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`.
While the product is pre-1.0, a new input module or a breaking contract change
increments `MINOR`, and a fix or internal improvement increments `PATCH`.

## [Unreleased]

### Added

- Frontend manual-input screens: `/inputs` (four tabs, result panel, filtered
  recent-sources table) and `/inputs/[sourceId]` (contract detail, extracted
  text, discovery context, retry for manual web/YouTube sources).
- Sidebar group «ورودی منابع» and dashboard input-source counters
  (manual vs automated, per type, failed).
- Automated-discovery UI (`/discovery`): per-category settings, source toggles,
  schedule, run trigger with polling, run history and RSS feed management —
  planned in milestone IM4b.

## [0.2.0] - 2026-11-15

### Added

- Shared Input Contract (`app/schemas/input_contract.py`) delivered by every
  manual and automated source to downstream modules.
- Manual input for web URLs, YouTube URLs, free text (single and batch) and PDF
  uploads, with provider adapters for SSRF-safe fetching, OpenGraph/JSON-LD
  metadata, YouTube Data API v3 + oEmbed, and PDF text extraction.
- Automated discovery for YouTube Latest, YouTube Popular, web search and RSS,
  including per-category settings, keyword grouping, run orchestration,
  schedule calculation, run history and RSS feed CRUD.
- API surface: `/api/v1/inputs/*` (9 paths) and `/api/v1/discovery/*` (11 paths).
- Deduplication keys per source type and manual-over-automated promotion that
  preserves discovery history and resets the row to `pending`.
- Alembic migration `b8f2c5d9a104` (`input_sources`,
  `category_discovery_settings`, `rss_feeds`, `source_discovery_runs`).
- Opt-in in-process discovery scheduler (`DISCOVERY_SCHEDULER_ENABLED=false`)
  plus a deterministic `POST /discovery/schedule/run-due` entry point.
- Seed defaults for per-category discovery settings (idempotent).
- Offline, deterministic test coverage for the new modules (213 backend tests).

### Changed

- `SafeWebFetcher` accepts per-call extra headers and content-type allowlists
  and exposes ETag/Last-Modified/content-type metadata (backward compatible).
- YouTube provider adds `search.list` support and cumulative quota accounting.
- Keyword repository gains a scoped, SQL-filtered category query.

### Security

- All outbound fetching remains SSRF-protected (scheme, DNS/IP, redirects,
  size, timeout and content-type checks).
- The YouTube API key is never logged or returned; errors use stable codes.

## [0.1.0] - 2026-11-13

### Added

- Initial CaféTadris platform: categories, keywords, courses, discovery cycles,
  topic approval, Reels/long-form selections, research briefs, four content
  writers, deterministic quality control, export and writer configuration.
- PostgreSQL schema with Alembic, idempotent seed data, Docker Compose stack.
- Next.js App Router frontend with Persian RTL UI for all SPEC screens.
