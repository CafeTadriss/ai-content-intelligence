# Gap Analysis

Date: 2026-12-01

This document records the gaps found between the approved design and the real
product, and how each was resolved. "Resolved" means implemented and verified by
the checks in `test-report.md`.

## 1. Design source gaps

| # | Gap | Impact | Resolution | Status |
| --- | --- | --- | --- | --- |
| G1 | All 11 data modules in the design source were mocked | Shipping it would show fake numbers and fake actions | Rebuilt each view against real endpoints; no mocks at runtime | Resolved |
| G2 | Design source was a Vite SPA | Losing SSR blog/SEO and rewriting working API code | Kept Next.js App Router; ported design tokens + IA | Resolved |
| G3 | Design used a different icon set | Visual inconsistency | Added `lucide-react` and applied consistently | Resolved |
| G4 | Dashboard metrics had no single backend endpoint | Risk of inventing numbers | Derived KPIs from real cycle/content/research/input payloads | Resolved |
| G5 | Users screen assumed a mock user list | Could not administer real accounts | Reused real `/auth/users` CRUD via shared component | Resolved |
| G6 | Opportunities/library/research/visual/QC pages had no routes | Approved IA incomplete | Added six real-API pages | Resolved |

## 2. Backend gaps

| # | Gap | Impact | Resolution | Status |
| --- | --- | --- | --- | --- |
| B1 | No way to group multiple manual sources into one batch | Multi-source UX impossible without faking it | Additive `InputSubmission` + `InputSubmissionItem` tables and service | Resolved |
| B2 | No aggregate batch status/counts | UI could not show partial failures | Per-item isolation + `status`/`counts` in read models | Resolved |
| B3 | No batch retry | Users would retry item-by-item manually | `POST /inputs/submissions/{id}/retry-failed` with per-item error capture | Resolved |
| B4 | No public cover URL | Blog covers could not render publicly | `cover_url` + `GET /public/blog/{slug}/cover`, gated on PUBLISHED | Resolved |
| B5 | Cover URL is API-relative | Browser/OG would hit the frontend origin | `publicAssetUrl()` resolves against `NEXT_PUBLIC_API_URL` | Resolved |

## 3. Data-model gaps

| # | Gap | Resolution |
| --- | --- | --- |
| D1 | Adding `submission_id` to `input_sources` would couple processing/retry | Used a join table so each source stays independently addressable |
| D2 | Existing ingestion endpoints had no batch context | Added optional `submission_id`; existing callers unchanged |
| D3 | Category scope for submissions | List filters by allowed category IDs; add-source validates category match |

## 4. Verification gaps

| # | Gap | Resolution | Remaining risk |
| --- | --- | --- | --- |
| V1 | No published article with cover in local DB | Positive path covered by automated tests | Low: manual visual check pending when content exists |
| V2 | Live stack image predated `/users` | Rebuilt frontend image and re-checked routes | None |
| V3 | No end-to-end browser automation | API + route smoke checks performed | Medium: no Playwright suite yet |

## 5. Intentionally not addressed

- Reddit integration (explicitly out of scope).
- A full Vite→Next component-by-component port (rejected to avoid a rewrite).
- New design features that have no backend contract and would require inventing
  data (none were added).
