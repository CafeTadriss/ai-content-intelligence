# Feature Matrix

Date: 2026-12-01
Branch: `integration/unified-product`

Legend: **Preserved** = existing capability retained; **New** = added by this
integration; **Real data** = backed by the live API/DB (no mocks).

## 1. Authentication & access

| Capability | Backend | Frontend | Status | Data |
| --- | --- | --- | --- | --- |
| Username login / session | `POST /auth/login`, `GET /auth/me` | `/login` | Preserved | Real |
| Capability-based permissions | `app/domain/permissions.py` | `useAuth().can()` | Preserved | Real |
| Category-scoped RBAC | `ScopeDep` | guarded nav/pages | Preserved | Real |
| User administration (CRUD, role, status, scope, password reset) | `/auth/users` | `/users`, `/admin` tab | Preserved + New page | Real |
| Admin dashboard | `/admin/overview` | `/admin` | Preserved | Real |

## 2. Input & discovery

| Capability | Backend | Frontend | Status | Data |
| --- | --- | --- | --- | --- |
| Single-source input (web/YouTube/text/PDF/batch) | `/inputs/*` | `/inputs` quick form | Preserved | Real |
| Multi-source submission grouping | `/inputs/submissions` | `/inputs` composer | **New** | Real |
| Per-item status + retry failed | `/inputs/submissions/{id}/retry-failed` | composer item list | **New** | Real |
| Source registry / RSS | `/sources`, `/cycle-sources` | `/sources` | Preserved | Real |
| Discovery cycles & topics | `/cycles`, `/discovery` | `/cycles`, `/discovery` | Preserved | Real |
| Opportunity clusters + rebuild | `/opportunities` | `/opportunities` | Preserved + New page | Real |
| Keyword management | `/keywords` | `/keywords` | Preserved | Real |

## 3. Research & generation

| Capability | Backend | Frontend | Status | Data |
| --- | --- | --- | --- | --- |
| Research runs / briefs / gap analysis | `/cycles/{id}/research`, `/research` | `/research`, cycle research | Preserved + New page | Real |
| Topic selection & approvals | `/approvals`, `/selections` | cycle approvals/selections | Preserved | Real |
| Content generation (AI + academic) | `/cycles/{id}/content` | `/library`, cycle content | Preserved | Real |
| Content library with filters | `/cycles/{id}/content/items` | `/library` | **New page** | Real |
| Item editor (full workflow) | `/content/items/{id}` | `/cycles/{id}/content/{itemId}` | Preserved | Real |
| Writer configuration | `/writer-config` | `/writer-config` | Preserved | Real |

## 4. Quality, review & visuals

| Capability | Backend | Frontend | Status | Data |
| --- | --- | --- | --- | --- |
| Quality checks | `/content/items/{id}/quality-check` | `/editorial-qc`, cycle quality | Preserved + New page | Real |
| Review decisions | `/content/items/{id}/review` | `/editorial-qc` | Preserved + New page | Real |
| Revision requests | `/content/items/{id}/revisions` | `/editorial-qc` | Preserved | Real |
| Visual briefs / assets | `/visual/*` | `/visual-studio` | Preserved + New page | Real |
| Prompt edit / approve / generate / upload / select | `/visual/*` | `/visual-studio` | Preserved | Real |

## 5. Publishing

| Capability | Backend | Frontend | Status | Data |
| --- | --- | --- | --- | --- |
| Telegram publishing policies/jobs | `/publishing/*` | `/publishing` | Preserved | Real |
| Blog studio (draft→review→publish) | `/blog/studio/*` | `/blog/studio` | Preserved | Real |
| Public blog index/detail | `/public/blog` | `/blog`, `/blog/[slug]` | Preserved | Real |
| Public blog cover (published only) | `/public/blog/{slug}/cover` | blog cards/article | **New** | Real |
| Open Graph / Twitter metadata | — | `/blog/[slug]` | **New** | Real |

## 6. Operations & administration

| Capability | Backend | Frontend | Status | Data |
| --- | --- | --- | --- | --- |
| Monitoring / workflows | `/monitoring`, `/workflows` | cycle monitoring | Preserved | Real |
| Automation policies | `/automation` | `/admin` automation tab | Preserved | Real |
| Image provider admin | `/admin/image-providers` | `/admin` images tab | Preserved | Real |
| Tool registry / executions | `/tools` | `/admin` tools tab | Preserved | Real |
| Audit events | `/admin/audit-events` | `/admin` audit tab | Preserved | Real |
| LLM usage | `/admin/llm-usage` | `/admin` LLM tab | Preserved | Real |
| Error center | `/admin/errors` | `/admin/errors` | Preserved | Real |
| Category workspaces | `/manage` | `/manage`, `/manage/[slug]` | Preserved | Real |
| Course catalog | `/courses` | `/courses` | Preserved | Real |

## 7. Dashboard

| Capability | Status | Data |
| --- | --- | --- |
| Cycle selector + 5 KPIs | **New** | Real |
| 5-stage pipeline | **New** | Real |
| Channel progress | **New** | Real |
| AI vs academic comparison | **New** | Real |
| Needs-attention list | **New** | Real |
| Activity (audit/workflows) | **New** | Real |
| Publishing/quality summary | **New** | Real |
| Input statistics | **New** | Real |

## 8. Explicitly out of scope

| Item | Status |
| --- | --- |
| Reddit integration | Not added (owner constraint) |
| Vite runtime rewrite | Rejected (kept Next.js) |
| Mock/demo data at runtime | Removed / never added |
