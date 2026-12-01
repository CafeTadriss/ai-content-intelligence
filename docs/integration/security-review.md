# Security Review

Date: 2026-12-01
Scope: integration changes on `integration/unified-product` (submissions, blog
cover, new frontend pages, user-management extraction).

## 1. Authentication & authorization

| Surface | Control | Assessment |
| --- | --- | --- |
| `/inputs/submissions*` | Bearer auth + `CategoryScope` | Create asserts category write access; list filters to allowed categories; read/retry resolve through the same scope. |
| Submission add-source | `ensure_category_matches` + scope | A source cannot be attached to a submission in another category. |
| `/auth/users*` | `require_admin` | Admin-only, unchanged. |
| `/users` page | Client guard + server enforcement | Non-admins see an access notice; API still enforces admin. |
| Self-deletion | Server blocks acting user | Prevents an admin locking themselves out; UI also disables the button. |
| Public blog | Public by design | Only PUBLISHED articles and ready cover assets are reachable. |

## 2. Data exposure

- **Draft cover leakage:** prevented. `GET /public/blog/{slug}/cover` resolves
  through `get_public_by_slug`, so drafts, scheduled, and unpublished articles
  return `404`; it also requires `asset.status == "ready"`.
- **Unpublish revocation:** effective, bounded by `Cache-Control: max-age=60`.
  Worst case a previously fetched cover remains in a client cache for 60s.
  Rated **Low**; acceptable for non-sensitive cover imagery.
- **Unknown slug enumeration:** unknown and unpublished slugs both return `404`,
  so the endpoint does not reveal draft existence.
- **Cover headers:** `X-Content-Type-Options: nosniff` and
  `Content-Disposition: inline` are set; `Content-Type` comes from the stored
  asset.

## 3. Injection & XSS

- `blog_articles.body_html` is produced only through
  `render_article_html()` (`app/services/sanitizer.py`), which sanitizes after
  Markdown conversion. Every body update is re-sanitized before persistence.
- The public article page uses `dangerouslySetInnerHTML` only with this
  server-sanitized `body_html`; user-supplied Markdown is never rendered raw.
- All new database access uses SQLAlchemy ORM/select constructs; no string-built
  SQL was added.
- React escapes all other rendered values by default.

## 4. Secrets & credentials

- No credentials, tokens, or admin passwords were added to source, docs, or
  logs. The live smoke test read the admin token from a local temp file and did
  not print it.
- Submission audit fields store an actor name, not a secret.
- `.env` values are not committed.

## 5. Input validation

- Pydantic bounds: labels ≤255, notes ≤4000, actor ≤120, submission list
  `limit` 1–100, offset ≥0.
- Tags are normalized, deduplicated, length-limited (≤50), and capped at 20.
- Source URLs remain subject to the existing ingestion validation (including
  SSRF protections already present in the product).
- Retry only targets web/YouTube source types; PDFs and other types are skipped.

## 6. Dependency & build

- Added `lucide-react@^0.546.0` (icon library, no runtime network access).
- No Tailwind or other build-pipeline dependency added.
- `npm ci` and `npm run build` succeed; backend lint and tests pass.

## 7. Findings summary

| ID | Severity | Finding | Status |
| --- | --- | --- | --- |
| S1 | Low | Cover cache may serve a stale image up to 60s after unpublish | Accepted |
| S2 | Low | No dedicated rate limit on submission creation (relies on auth + existing global controls) | Accepted / follow-up |
| S3 | Info | Bearer token stored in `localStorage` (pre-existing design) | Pre-existing; XSS surface mitigated by sanitizer |
| S4 | Info | No browser E2E security tests | Follow-up |

No High or Critical findings were identified in the integration changes.

## 8. Recommendations

1. Add a Playwright smoke suite covering login, submission create, and review.
2. Consider shortening cover cache to `no-store` or `max-age=0` if covers ever
   become sensitive.
3. Add per-principal rate limiting to submission creation if abuse is observed.
