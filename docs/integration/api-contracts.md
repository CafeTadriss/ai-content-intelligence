# API Contracts

Date: 2026-12-01
Base path: `/api/v1`
Auth: `Authorization: Bearer <token>` when `AUTH_ENABLED=true`.
Errors: standard JSON envelope `{ "error": { "code", "message", "details" } }`
(status 4xx/5xx).

This document covers the endpoints added or changed by the integration. All
pre-existing contracts are unchanged.

## 1. Multi-source submissions

A submission is an additive grouping over ordinary input sources. Each source
keeps its own processing status and retry semantics.

### `POST /inputs/submissions`

Create an empty submission.

Request:
```json
{
  "category_id": "uuid",
  "label": "optional short label",
  "note": "optional note",
  "actor": "optional actor name"
}
```

Response `201` (`InputSubmissionRead`):
```json
{
  "id": "uuid",
  "category_id": "uuid",
  "category_slug": "ai",
  "category_name": "هوش مصنوعی",
  "label": "…",
  "note": "…",
  "created_by": "…",
  "status": "empty",
  "counts": { "total": 0, "succeeded": 0, "failed": 0, "pending": 0 },
  "created_at": "…",
  "updated_at": "…",
  "items": []
}
```

Status values: `empty | processing | partial | failed | completed`.
Counts are derived from item statuses; unknown statuses count as failed.

Scope: the caller must be allowed to write `category_id`.

### `GET /inputs/submissions`

Query: `category_id?`, `limit` (1–100, default 20), `offset` (default 0).

Response `200` (`Page<InputSubmissionSummary>`):
```json
{ "items": [ { "id": "…", "status": "partial", "counts": { … }, … } ],
  "total": 3, "limit": 20, "offset": 0 }
```

Scoped users only see submissions in their allowed categories; an out-of-scope
`category_id` is rejected.

### `GET /inputs/submissions/{submission_id}`

Response `200` (`InputSubmissionRead`) with `items: InputContract[]`.
`404` if not found.

### `POST /inputs/submissions/{submission_id}/retry-failed`

Retries every retryable failed item (web/YouTube). Successful and non-retryable
items are untouched. Per-item errors are logged and never abort the batch.

Response `200` (`InputSubmissionRead`) with refreshed status/counts.
`404` if not found.

### Ingestion wiring (changed)

The following endpoints accept an optional `submission_id`. When present, the
created source is attached to that submission and the submission's category must
match the payload category.

| Endpoint | Body |
| --- | --- |
| `POST /inputs/web` | `category_id`, `url`, `title?`, `note?`, `tags?`, `submission_id?` |
| `POST /inputs/youtube` | `category_id`, `url`, `title?`, `note?`, `tags?`, `submission_id?` |
| `POST /inputs/text` | `category_id`, `text`, `title?`, `note?`, `tags?`, `submission_id?` |
| `POST /inputs/text/batch` | `items[]`, `submission_id?` |
| `POST /inputs/pdf` (multipart) | `category_id`, `file`, `title?`, `note?`, `tags?`, `submission_id?` |

Existing callers that omit `submission_id` behave exactly as before.

## 2. Public blog cover

### `GET /public/blog/{slug}/cover`

- `200` with the image bytes and `Content-Type` of the stored asset when the
  article is **published** and the cover asset is `ready`.
- `404` for unknown slug, unpublished article, missing cover, or unreadable file.
- Headers: `X-Content-Type-Options: nosniff`, `Cache-Control: public, max-age=60`,
  `Content-Disposition: inline`.

### `BlogArticlePublic` (changed)

Adds:
```json
{ "cover_url": "/api/v1/public/blog/<slug>/cover" }
```
`cover_url` is `null` when no cover exists. It is API-relative; the frontend
resolves it against `NEXT_PUBLIC_API_URL` for `<img>` and Open Graph.

## 3. User administration (unchanged, now used by `/users`)

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/auth/users` | Admin only |
| `POST` | `/auth/users` | `username`, `password`, `role`, `email?`, `full_name?`, `category_ids?` |
| `PATCH` | `/auth/users/{id}` | `username?`, `role?`, `is_active?`, `full_name?`, `category_ids?`, `new_password?` |
| `DELETE` | `/auth/users/{id}` | Admin only; self-delete blocked |

## 4. Contracts consumed by new pages

| Page | Endpoints |
| --- | --- |
| `/` dashboard | `/cycles`, `/cycles/{id}/content/items`, `/cycles/{id}/quality`, `/cycles/{id}/research`, `/inputs/stats`, `/admin/audit-events` or `/workflows` |
| `/opportunities` | `/opportunities`, `/opportunities/rebuild` |
| `/library` | `/cycles`, `/cycles/{id}/content/items` |
| `/research` | `/cycles`, `/cycles/{id}/research`, `/cycles/{id}/research/start`, gap analysis |
| `/visual-studio` | `/cycles/{id}/content/items`, `/visual/*` |
| `/editorial-qc` | `/cycles`, `/cycles/{id}/content/items`, `/cycles/{id}/quality`, `/content/items/{id}/*` |
| `/inputs` | `/inputs/*`, `/inputs/submissions*` |
| `/users` | `/auth/users`, `/categories` |
