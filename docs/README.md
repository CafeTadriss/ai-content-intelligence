# CaféTadris Documentation Map

Welcome. This folder is the single source of documentation for the **CaféTadris AI Content Intelligence & Production System**.

## Start here

| Document | Purpose |
|---|---|
| [`SPEC.md`](SPEC.md) | **Authoritative product requirements** (v2.0): business rules, weekly output contract (72 items), channel guidelines, seed catalogs, QC rules. If any other document conflicts with SPEC.md, SPEC.md wins. |
| [`AGENTS.md`](AGENTS.md) | **Engineering rules** for humans and AI agents working on this repo: architecture, contracts, testing, security, git workflow. |
| [`PROJECT_STATUS.md`](PROJECT_STATUS.md) | **Live feature tracker**: every capability with status, files, tests, acceptance criteria, and gaps. Read this to know what is real. |
| [`audit-report.md`](audit-report.md) | Phase 0 repository audit (2026-11-22): verified stack, capabilities, gaps, risks, decisions. |
| [`../README.md`](../README.md) | Quick start (Docker + local), API surface, configuration table. |

## Architecture

| Document | Purpose |
|---|---|
| [`architecture/system-architecture.md`](architecture/system-architecture.md) | Modular monolith layers, dependency direction, provider isolation, MCP surface. |
| [`architecture/database-design.md`](architecture/database-design.md) | Entity map, migrations chain, conventions (UTC, JSONB policy, indexes). |
| [`architecture/agent-architecture.md`](architecture/agent-architecture.md) | The writer/agent catalog, contracts, prompt versioning, and how the mandate's 17-agent model maps onto services. |
| [`architecture/workflow-orchestration.md`](architecture/workflow-orchestration.md) | Durable queue semantics, workflow states, recovery, cancellation. |

## Workflows (business processes)

| Document | Purpose |
|---|---|
| [`workflows/content-lifecycle.md`](workflows/content-lifecycle.md) | End-to-end weekly cycle with state diagrams per entity. |
| [`workflows/manual-ingestion.md`](workflows/manual-ingestion.md) | The shared Input Contract; web/YouTube/text/PDF paths; dedup and promotion. |
| [`workflows/automatic-discovery.md`](workflows/automatic-discovery.md) | Per-category discovery settings, sources, quotas, scheduler. |
| [`workflows/deep-research.md`](workflows/deep-research.md) | Multi-tool source gathering, extraction, brief validation, transcript policy. |
| [`workflows/content-production.md`](workflows/content-production.md) | Writers, planning, QC dimensions, bounded revisions. |
| [`workflows/publishing-workflow.md`](workflows/publishing-workflow.md) | Duplicate gate, export boundary, and the blog/Telegram publishing design. |

## Operations

| Document | Purpose |
|---|---|
| [`operations/installation.md`](operations/installation.md) | Docker Compose and local development setup. |
| [`operations/configuration.md`](operations/configuration.md) | Every environment variable, grouped, with defaults and security notes. |
| [`operations/observability.md`](operations/observability.md) | Logging, OpenTelemetry tracing/metrics, Error Center and the optional Grafana stack. |
| [`operations/troubleshooting.md`](operations/troubleshooting.md) | Known failure modes and recovery procedures. |

## Testing & Roadmap

| Document | Purpose |
|---|---|
| [`testing/testing-strategy.md`](testing/testing-strategy.md) | Suite layout, hermetic guarantees, how to run, what to test for new features. |
| [`roadmap/implementation-roadmap.md`](roadmap/implementation-roadmap.md) | Phase plan (0–7) with status and decisions. |

## Historical / archived

| Document | Purpose |
|---|---|
| [`phase1-implementation-plan.md`](phase1-implementation-plan.md) | Completed Phase 1 plan (kept for context; status: DONE). |
| [`phase1-completion-report.md`](phase1-completion-report.md) | Phase 1 completion evidence (290 tests, decisions, worker ops). |
| [`INPUT_MODULES_SPEC.md`](INPUT_MODULES_SPEC.md) | Input module specification (v0.3.0 features). |
| [`archive/`](archive/) | Superseded plans kept for history. Do not implement from these. |
| [`plans/`](plans/) | Point-in-time planning notes. |

## Rules for maintaining these docs

1. Update docs **in the same change** as the code they describe.
2. Record every capability change in `PROJECT_STATUS.md` (status + evidence).
3. Never delete a document outright — mark it superseded and move it to `archive/`.
4. English for internal docs (per `AGENTS.md` §2); Persian for user-facing product content.
5. Link, don't duplicate: one fact lives in one document.
