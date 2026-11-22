# Workflow: Content Production

**Status:** implemented (Phase 1).

## 1. Planning before generation

`ContentGenerationService.build_plan(cycle_id)` derives the task list **from persisted state only** — never from request payloads. Clients cannot request arbitrary channel counts:

- every approved topic → 1 Telegram task;
- submitted Reels selection (7/7) → Reels tasks;
- submitted Long-form selection (7/7) → Blog + YouTube tasks (shared set).

The plan is persisted at enqueue time **and** at execution start (`content_plans`), so interrupted runs remain auditable. `GET /cycles/{id}/plan` builds+persists on first request (no LLM involved). The 72-item contract is unchanged and still enforced.

## 2. Writer selection (category × channel)

| Channel | Writer | Category handling |
|---|---|---|
| telegram | `TelegramAIWriter` | AI guideline (`ai_guideline_v1.md`) |
| telegram | `TelegramAcademicWriter` | Academic guideline (`academic_guideline_v1.md`) |
| instagram_reels | `ReelsWriter` | shared guideline |
| blog | `BlogWriter` | shared guideline |
| youtube | `YouTubeWriter` | shared guideline |

Each writer receives: Research Brief, channel guideline, channel template, course info, generation config, shared Persian rules. Prompts compose (AGENTS §7.2): system rules → Persian rules → category guideline → channel guideline → template → brief → output schema.

## 3. Channel templates (authoritative: SPEC §5)

- **Telegram AI:** «تو», conversational, ≤~1200 chars (target ~720), 💡/📌 note, 🎯 takeaway, real source links, fixed signature. Explanatory + infographic formats.
- **Telegram Academic:** «ما», warm/empathetic (چراغ مطالعه), 550–850 chars, 3 title options, hook, reframing, 3–4 practical points, 🌱 closing, real episode links, department signature.
- **Blog:** «شما», 1200–2600 words, 3 title options + recommended, intro, H2/H3 body, examples, 3–5 FAQ, conclusion+CTA, sources, SEO (primary keyword, meta 40–200, internal links only when real).
- **YouTube:** spoken, hook in first 10–15s, presenter, promise, 3–12 sections with transitions, examples, advantages/limitations, resources (verified only), conclusion, CTA, visual notes.
- **Reels:** hook (3s), 4–6 scenes (visual/on-screen text/voice-over), one CTA, short caption, structured visual brief.

## 4. Quality control (deterministic, never an LLM)

Dimensions per SPEC §6: guideline compliance, template compliance, research fidelity, duplicate detection. Checks include: category/channel/language correctness, tone/audience address, required sections, approximate length, unsupported claims (vs the brief), missing source refs, in-channel repetition, broken/fabricated URLs, academic safety (no diagnosis/prescriptions), AI-specific checks (model names, dates for time-sensitive news).

- Failures: reason + problematic dimension recorded; failed items route back to revision.
- **Bounded revisions** (`POST /content/items/{id}/revisions`): snapshot current version into `content_revisions`, regenerate once with the feedback attached. Cap `content_max_revisions` (default 2; 0 disables). Beyond the cap → human editing required. Final human decisions (approved/rejected) block automatic revision.

## 5. Human review

`POST /content/items/{id}/review` with `approved | changes_requested | rejected` (+ note, distinctness note). Approval sets `publication_status="export_ready"` only — **never** published (see [publishing-workflow.md](publishing-workflow.md)).

## 6. Traceability (SPEC §15.4)

Every item records: topic → content package → research brief id + version → sources → writer → prompt name/version → model → token usage → workflow id. Export (JSON/Markdown/CSV) carries the same provenance.
