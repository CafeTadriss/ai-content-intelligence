# Agent Architecture

**Status:** current as of 2026-11-22.

## 1. Design stance (per `SPEC.md` §4.1 and `AGENTS.md` §4)

The system implements **specialized application-level writers and services**, not an autonomous multi-agent framework. LangGraph/CrewAI/AutoGen are intentionally absent (explicitly deferred; owner reaffirmed 2026-11-22). The mandate's 17-agent catalog maps onto the services below — no separate runtime units are required.

## 2. Agent catalog mapping

| # (mandate) | Mandate agent | Implementation | File |
|---|---|---|---|
| 1 | Discovery Agent | discovery orchestrator + source adapters | `services/discovery.py`, `source_discovery.py` |
| 2 | Source Extraction Agent | manual input pipeline + extractors | `services/manual_input.py`, `providers/extraction/` |
| 3 | Trend Analysis Agent | explainable scoring (weighted dimensions + reasons) | `services/topic_processing.py` |
| 4 | Topic Clustering Agent | deterministic clustering + manual merge/split | `services/clustering.py` |
| 5 | Duplicate Detection Agent | pgvector + deterministic checker | `services/duplicate_checker.py`, `embeddings.py` |
| 6 | Research Agent | multi-tool research orchestration | `services/research.py` |
| 7 | Source Verification Agent | brief validation (domains, extraction status, limitations) | `services/research.py` (validation) |
| 8 | Content Strategy Agent | persisted content plan derived from state | `services/content.py` |
| 9 | Blog Writer Agent | `BlogWriter` | `writers/blog/` |
| 10 | Telegram AI Writer Agent | `TelegramAIWriter` | `writers/telegram/` |
| 11 | Telegram Academic Writer Agent | `TelegramAcademicWriter` | `writers/telegram/` |
| 12 | YouTube Script Writer Agent | `YouTubeWriter` | `writers/youtube/` |
| 13 | Reels Script Writer Agent | `ReelsWriter` | `writers/reels/` |
| 14 | Visual Brief Agent | deterministic brief + prompt composer | `services/visual.py` |
| 15 | Quality Control Agent | deterministic QC (never calls LLM) | `services/quality.py` |
| 16 | Publishing Agent | duplicate gate + export/publish boundary (Telegram adapter in Phase 6) | `services/publishing.py` |
| 17 | Reporting Agent | monitoring + dashboard + pipeline trace | `services/monitoring.py`, `dashboard.py`, `pipeline_trace.py` |

## 3. Writer contracts

Every writer follows the same high-level contract and owns:

- **Input:** `WriterContext` (topic, category, Research Brief, category/channel guidelines, template, course info, generation config).
- **Output:** `WriterResult` (channel, topic id, structured content, model info, prompt name+version, token usage, metadata) — validated by Pydantic.
- **Failure:** invalid JSON or incomplete structure → explicit failure with feedback; `finish_reason=="length"` is rejected everywhere (never accepted as success).

```
WriterContext ──▶ prompt_builder (system rules + persian rules + guideline + template + brief + schema)
              ──▶ StructuredLLMClient (retry with error feedback, truncation guard)
              ──▶ writer validators (language, length, template, URLs, fidelity, duplicates, safety)
              ──▶ WriterResult (persisted with prompt provenance)
```

Prompt files are versioned Markdown under `app/writers/*/prompts/` (e.g. `system_v1.md`, `template_v1.md`, `guideline_v1.md`) and mirrored into `prompt_templates` with SHA-256 checksums. Research brief prompts: `app/prompts/research_brief/` — **v2 is active**.

## 4. Writer inventory

| Writer | Schema highlights | Channel | Category |
|---|---|---|---|
| `TelegramAIWriter` | ≤1200-char post, cover-image brief, infographic variant, signature | telegram | AI |
| `TelegramAcademicWriter` | 3 title options, hook, reframing, 3–4 practical points, episode links, «چراغ مطالعه» signature | telegram | Academic |
| `ReelsWriter` | hook, 4–6 scenes (visual/on-screen/voice-over), CTA, caption | instagram_reels | both |
| `BlogWriter` | 3 titles, intro, 3–20 H2/H3 sections, examples, 3–5 FAQ, CTA, sources, SEO (meta 40–200) | blog | both |
| `YouTubeWriter` | hook, presenter, promise, 3–12 sections with transitions, resources, conclusion, CTA, visual notes | youtube | both |

## 5. Guardrails

- **Human gates:** topic approval (research refused for non-`approved` topics, defense-in-depth), prompt approval before image generation, review before publish. Writers never approve anything.
- **Research fidelity:** writers receive only the Research Brief as factual source; QC detects unsupported claims; briefs carry `validation_status` + `limitations`.
- **Prompt injection:** all external content is data, never instructions (`AGENTS.md` §7.4).
- **Bounded loops:** writer attempts (2), revisions (2), worker attempts (3) — every loop terminates and routes to human review instead of spinning.
- **Traceability:** every content item records topic → package → brief version → sources → writer → prompt version → model.
