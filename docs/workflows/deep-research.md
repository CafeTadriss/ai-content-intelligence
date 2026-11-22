# Workflow: Deep Research

**Status:** implemented (Phase 1). The Research Brief is the **only factual source** writers may use.

## 1. Preconditions (backend-enforced)

- The topic must be `approved` — `ResearchService.research_topic` refuses pending/rejected/deferred topics **regardless of entry path** (defense-in-depth, tested).
- Triggered per cycle (`POST /cycles/{id}/research/start`) or automatically after approvals are complete (never restarting existing/finished research).

## 2. Source gathering (multi-tool, provenance-tracked)

`ResearchService._gather_candidates` collects candidates in priority order:

1. The topic's own discovery sources (`topic_discovery` origin).
2. The category's enabled RSS feeds — scored against the topic's title/keyword tokens; only relevant entries become candidates (`research_rss`).
3. YouTube Data API search when `YOUTUBE_API_KEY` is set (silently skipped when unset; failures isolated) (`research_youtube`).
4. General web search provider (`research_search`).

All origins are deduplicated by URL; the total stays capped by `RESEARCH_SOURCES_PER_TOPIC` (5) with per-origin caps (RSS 3, YouTube 3). Every persisted source keeps `origin` + provider provenance.

## 3. Extraction & validation

- Fetch via `SafeWebFetcher` (SSRF-safe), extract via trafilatura (BeautifulSoup fallback); snippet-only (unverified) sources are recorded as a limitation, never treated as verified.
- **Validation status on the brief:** distinct source **domains** < `RESEARCH_MIN_INDEPENDENT_SOURCES` (3) → `needs_review`; verified multi-domain → `validated`; schema default `unvalidated`. Flagged briefs are visible in research progress and the UI — they are still useful, but routed for human review (never silently trusted).

## 4. Transcript policy (mandate §8)

- YouTube provider is **metadata-only** (search/oEmbed) today; transcripts are an explicitly deferred feature (SPEC §7.3) and the owner decision keeps them deferred.
- When a video is the key source and no transcript is available: the metadata + snippet stand in, the gap is recorded as a limitation, and **no content is fabricated**. Best-effort audio transcription may be added later as an optional provider behind the same interface.

## 5. Research Brief structure (as built)

Topic, category, summary, why-it-matters, key facts (claims ↔ source references), examples, numbers/statistics, audience questions, recommended angle, difference-from-previous-content, course reference, suggested CTA, source list (with origin/domain/language), research timestamp, `validation_status`, `limitations`.

Rules: every important claim references a source; Academic claims must be credible-research-backed; citations are never fabricated; `research_prompt_max_chars` bounds prompt size.

## 6. Reuse

A brief belongs to a **topic**, not a channel: Telegram, Reels, Blog, and YouTube writers for the same topic all consume the same evidence (tested: `test_phase1_research_validation.py` real flow, weekly-cycle reuse invariants).

## 7. Failure semantics

- Per-source failures are isolated (collected data is never lost because one source fails — SPEC §15.2).
- Truncated LLM output (`finish_reason=="length"`) → `ProviderError(code="llm_output_truncated")`, fail-fast, no silent acceptance.
- Run ends `completed` or `partial` with the reason persisted; polling surfaces progress via `GET /cycles/{id}/research`.
