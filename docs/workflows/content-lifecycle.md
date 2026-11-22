# Workflow: Content Lifecycle (weekly cycle)

The authoritative business numbers live in `SPEC.md` §2. This document describes the lifecycle as implemented.

## 1. The weekly contract

```
Discovery (30 AI + 30 Academic candidates)
      │  human approval: exactly 15 + 15
      ▼
30 approved topics  ──▶  30 Telegram posts (always)
      │
      ├── Reels selection 7/7      ──▶ 14 Reels scripts
      └── Long-form selection 7/7  ──▶ 14 Blog + 14 YouTube (shared set)
                                    ─────────────────
                                    total = 72 items
```

Selections are independent; one topic may be in both. Blog and YouTube always share the Long-form set (backend-enforced).

## 2. Lifecycle stages

| Stage | Actor | Entry state | Exit state | Enforced by |
|---|---|---|---|---|
| Create cycle | editor | — | cycle `pending` | API |
| Discovery | system + sources | cycle `pending` | topics `discovered→processed→scored` | workflow + quotas |
| Clustering | system | topics scored | `topic_clusters` + opportunities | auto after discovery |
| Topic approval | human (category manager) | topics `pending_approval` | approved/rejected/deferred (audited) | `ApprovalService` (15/15) |
| Reels selection | human | approved topics | selection submitted (7/7) | `SelectionService` |
| Long-form selection | human | approved topics | selection submitted (7/7, shared) | `SelectionService` |
| Deep research | system | approved topics | `research_briefs` (validated/needs_review) | workflow |
| Generation | system | selections + approved set | 72 `content_items` | persisted plan |
| Quality check | system | generated items | QC results; failures → revision or review | `QualityService` |
| Human review | human | items in `review` | approved/rejected (+ edits, revisions) | content API |
| Duplicate gate | system | approved items | blocked or distinctness-note required | `PublishingService` |
| Publish/export | human | approved items | `export_ready` → `published` (explicit confirm) or export files | content API |

## 3. Per-channel duplicate semantics

Duplicate checks run per category **and** per channel against the `published_content` vector archive: a topic already published on Telegram is not automatically forbidden for the blog — a *similar* topic needs a documented angle distinctness (≥20 chars) to pass; a *duplicate* is blocked outright (FORBIDDEN).

## 4. What is intentionally NOT automatic

- Topic approval (human mandatory; defer is first-class and audited).
- Image generation (prompt approval gate).
- Publication (approval only reaches `export_ready`; `publish` is an explicit, audited, idempotent action).
- QC never calls an LLM and never silently approves.

## 5. Related documents

- Stage details: [manual-ingestion](manual-ingestion.md) · [automatic-discovery](automatic-discovery.md) · [deep-research](deep-research.md) · [content-production](content-production.md) · [publishing-workflow](publishing-workflow.md)
- Orchestration mechanics: [../architecture/workflow-orchestration.md](../architecture/workflow-orchestration.md)
