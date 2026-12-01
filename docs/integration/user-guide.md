# User Guide

CaféTadris is a content-intelligence workspace: it turns real input sources into
researched, reviewed, and published content. Every screen reads and writes the
live API — there is no demo or mock data.

## 1. Signing in

- Go to `/login` and enter the username and password issued by the super admin.
- Accounts are created and managed centrally; there is no self-service signup.
- Your role and category scope decide which menus and actions you see.

Roles:
| Role | Typical access |
| --- | --- |
| Admin | Everything, including `/users` and `/admin` |
| Editor | Inputs, discovery, research, content, visual studio, blog studio |
| Reviewer | Review/QC decisions |
| Viewer | Read-only views |

## 2. Dashboard (`/`)

- Pick a content cycle from the header selector.
- See KPIs, the five-stage pipeline, channel progress, AI vs academic output,
  items needing attention, recent activity, and publishing/quality summaries.
- All numbers come from the selected cycle's real data.

## 3. Adding sources (`/inputs`)

### Multi-source submission (recommended)

1. Open **ورودی دستی چندمنبعی**.
2. Create a submission (label/note optional).
3. Add items one by one or in a batch:
   - web page URL,
   - YouTube URL,
   - pasted text (single or batch),
   - PDF upload.
4. Watch each item's real status. Partial failures do not discard successes.
5. Use **retry failed** to retry only failed web/YouTube items.
6. Previous submissions are listed with their counts.

### Quick single source

The original single-source form is still available below the composer for
one-off entries.

## 4. Discovery & opportunities

- `/discovery` and `/cycles/.../discovery` show discovered topics and progress.
- `/opportunities` shows real opportunity clusters; rebuild clusters when
  sources change.
- `/keywords` manages keyword rules.

## 5. Research (`/research`)

- View research runs, briefs, and gap analysis per cycle.
- Start research for a cycle when topics are ready.
- Open the cycle research page for full detail.

## 6. Library (`/library`)

- Browse all content items for a cycle with filters (channel, category, status,
  search).
- Open an item to reach the full editor at
  `/cycles/{cycleId}/content/{itemId}`.

## 7. Editorial QC (`/editorial-qc`)

1. Choose a cycle.
2. Filter the queue (needs review / approved / all).
3. Select an item to see the body and the latest quality checks.
4. Run a quality check if permitted.
5. Record a decision: approve, request changes, or reject.
6. Optionally request a revision with mandatory feedback.

Final decisions cannot be re-reviewed; use the full item page for deeper work.

## 8. Visual studio (`/visual-studio`)

- Pick a cycle and content item.
- Review or edit the visual brief/prompt.
- Approve, generate, upload, or select an asset.
- Only real assets from the configured providers are shown.

## 9. Publishing

- `/publishing` manages Telegram policies and jobs.
- `/blog/studio` manages blog drafts through review, scheduling, and publish.
- `/blog` is the public blog; published covers appear on cards and article
  pages. Draft covers are never public.

## 10. Users (`/users`, admin only)

- Create accounts with username, password, role, and optional category scope.
- Edit role, active status, full name, scope, or reset the password.
- Delete accounts (you cannot delete your own).
- The same tools are available in `/admin` → **کاربران**.

## 11. Tips

- If a page shows “دسترسی غیرمجاز”, your role/scope is missing the capability.
- If data looks empty, confirm the correct cycle is selected.
- Failed sources show their error; retry only affects failed items.
