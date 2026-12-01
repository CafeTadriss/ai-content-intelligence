# Versioning & Release Policy

Date: 2026-12-01

## 1. Scheme

The project follows Semantic Versioning `MAJOR.MINOR.PATCH` and Keep a Changelog.
While pre-1.0 (`0.x`):

| Change | Bump |
| --- | --- |
| New input module or user-facing module | MINOR |
| Breaking API/contract change | MINOR (documented explicitly) |
| Feature addition within an existing module | MINOR |
| Fix / internal improvement | PATCH |

Current version in `backend/pyproject.toml` and `frontend/package.json`: `0.1.0`.

## 2. Changelog rules

- Every user-visible change gets an entry under `## [Unreleased]` in
  `CHANGELOG.md`.
- Group under `Added`, `Changed`, `Fixed`, `Security`, `Deprecated`, `Removed`.
- Include the date and a short module tag, e.g.
  `### Added (2026-12-01 — unified UI/UX integration)`.
- On release, rename `[Unreleased]` to `[x.y.z] - YYYY-MM-DD` and add a fresh
  empty `[Unreleased]`.

## 3. Branching

| Branch | Purpose |
| --- | --- |
| `main` | Protected, releasable |
| `integration/unified-product` | This integration; reviewed before merge |
| `feat/*`, `fix/*` | Short-lived work branches |

Rules:
- No direct commits to `main`.
- No force push.
- Merge only after review and explicit owner approval.
- Keep the branch rebased/merged from `main` before review when needed.

## 4. Release checklist

1. All checks green (`pytest`, `ruff`, `tsc`, `npm run build`).
2. `docs/integration/test-report.md` updated with real evidence.
3. `CHANGELOG.md` updated under `[Unreleased]`.
4. Version bumped if releasing.
5. Migration head confirmed (`alembic heads`).
6. Owner approval recorded.
7. Merge, tag (`vX.Y.Z`), build immutable images, deploy per
   `deployment-guide.md`.
8. Post-deploy checklist completed; rollback tag recorded.

## 5. This integration

- Branch: `integration/unified-product`
- Base: `main` @ `0018698`
- Migration: `f2a3b4c5d6e7` (additive)
- Intended release type: **MINOR** (new multi-source module, new pages, new
  public cover contract).
- Status: uncommitted at time of writing; merge/deploy pending owner approval.
