# Live /docs module

The web app serves a public `/docs` page that combines a pitch deck, technical documentation and live aggregate stats. Admins edit it at `/docs/admin` and control when it is public. This document covers how it is built and how to operate it.

## Overview

| Piece | Location |
|---|---|
| Public page | `frontend/src/pages/DocsPage.tsx` (route `/docs`, no login) |
| Admin panel | `frontend/src/pages/DocsAdminPage.tsx` (route `/docs/admin`, login + admin) |
| Data and rendering helpers | `frontend/src/lib/docs.ts` |
| Styles (screen, mobile, print) | `frontend/src/styles/docs.css` |
| Schema, RLS, RPCs, storage | `supabase/migrations/20261214000000_docs_module.sql` |
| Initial content | `supabase/migrations/20261214000100_docs_seed.sql` |

Routing: both routes are registered in `frontend/src/App.tsx`, rewritten to `app.html` in `frontend/vercel.json` and `frontend/server.js`, and `/docs/admin` is disallowed in `robots.txt` (`frontend/src/seo/files.ts`).

## Access control

Visibility is enforced in Postgres, not in the browser.

- `docs_settings` holds one row: `is_enabled`, `starts_at`, `ends_at`, `team_name`. It ships with `is_enabled = false`.
- `docs_is_public()` is true only when `is_enabled` is set and `now()` is inside the window. An empty start or end means no limit on that side.
- Every content table has an RLS select policy of the form `docs_is_public() or is_docs_admin()`. When /docs is hidden, anonymous and non-admin users get zero rows, whatever the client does.
- `docs_status()` tells the page whether to render. Schedule details are returned only to admins.
- Writes are allowed only to users in `docs_admins`. `super_admin` can also add and remove admins.

The public page shows a 403-style "Not available" screen when hidden. Admins see the page anyway, with a "Preview" banner.

## Data model

| Table / function | Purpose |
|---|---|
| `docs_admins (user_id, role)` | Admins: `admin` or `super_admin` |
| `docs_settings` | Visibility toggle, schedule window, team name |
| `docs_sections` | One row per section: `slug`, `group_key` (`pitch` / `tech`), `kind`, `title`, published `body_md`, `draft_md` / `draft_title`, `position`, `is_visible` |
| `docs_section_versions` | A snapshot on every publish |
| `docs_team_members` | Name, role, email, photo URL, position |
| `docs_features` | Feature matrix: name, category, status (`live` / `beta` / `upcoming` / `planned`), description |
| `docs_changelog` | Version, date, Markdown notes |
| `docs_publish_section(id)` | Copies the draft to published and records a version (admin only) |
| `docs_restore_version(id)` | Copies an old version into the draft for review (admin only) |
| `docs_live_stats()` | Aggregate usage: sessions, minutes, users, screeners, languages, agents, sessions per week |
| Storage bucket `docs-team` | Team photos. Public read; admin-only write; 1 MB limit; WebP / JPEG / PNG |

Section `kind` decides what renders under the Markdown body:

- `markdown`: text only
- `team`: the team grid
- `features`: the feature matrix
- `stats`: the live stats panel
- `changelog`: the changelog

## Privacy of live stats

`docs_live_stats()` reads production tables (`sessions`, `profiles`, `screeners`), so it is aggregate-only:

- No per-user rows.
- Language and agent breakdowns drop any group under 10 sessions.
- The user count is rounded down to the nearest 10, and shown as "<10" below that.

It returns `null` whenever /docs is hidden and the caller is not an admin. Do not add per-user or free-text fields to it.

## Rendering

- **Markdown** goes through `marked` (GFM), then `DOMPurify`. Content is admin-authored, but it is sanitised because the page is public.
- **Mermaid diagrams.** Mermaid is loaded with a dynamic `import()` only when a diagram is present, with `securityLevel: 'strict'`. Write a fenced code block tagged `mermaid` in any section.
- **Search** filters sections client-side over titles, body text, team members and features.
- **Navigation:** a sticky section nav with scroll-spy, `#slug` anchors, and a collapsible nav on mobile.
- **Export:**
  - Markdown download builds one file from all sections plus team, features, stats and changelog.
  - PDF uses the browser's print dialog with a print stylesheet.
  - "Share" copies the `/docs` URL.
- **Team photos** are centre-cropped and resized to 512×512 WebP in the browser before upload, so every card is uniform. A member without a photo gets an initials avatar.

`mermaid`, `marked` and `dompurify` are only in the `/docs` chunks; the landing bundle is unaffected.

## Operating it

1. Apply both migrations to the Supabase project. Use `supabase db push`, or paste them into the SQL editor in order.
2. Make yourself super admin (once) in the SQL editor:
   ```sql
   insert into public.docs_admins (user_id, role)
   select id, 'super_admin' from auth.users where email = '<your-kensho-login-email>'
   on conflict (user_id) do update set role = 'super_admin';
   ```
3. Sign in, open `/docs/admin` and edit the sections. Then use the Visibility tab:
   - **Save:** applies the toggle and any start/end times you set.
   - **On for 24 h / 3 days / 7 days:** publish now for a fixed time.
   - **Turn off now:** hide immediately.
4. Content edits: **Save draft** keeps changes private, **Publish** makes them live and records a version, and **Restore to draft** brings an old version back for review.

Adding another admin needs their `auth.users.id`. There is no UI for this yet; insert into `docs_admins` from the SQL editor.

## Gotchas

- **Seed only adds missing rows.** The seed migration inserts content only for slugs and tables that are empty. Re-running it never overwrites edits.
- **The changelog is editable data.** It is not generated from git.
- **The feature matrix is hand-maintained.** It is not derived from code. Keep it in sync when a feature ships.
- **Mermaid's dark theme in PDFs.** Diagrams keep the dark theme in the PDF export.
- **Open question:** should `docs_live_stats()` exclude test or internal accounts from the counts?

## Related docs

[Frontend](frontend.md) · [Data model](data-model.md) · [Deployment](deployment.md)
