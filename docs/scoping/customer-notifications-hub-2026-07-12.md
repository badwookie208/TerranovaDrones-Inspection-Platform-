# Customer Notifications Hub

**Status:** Feature-complete — PR 1 (backend feed) + PR 2 (frontend page +
sidebar badge) merged; PR 3 (weekly-digest opt-out) open 2026-07-12. All three
locked decisions shipped as designed.
**Arc owner:** founder (solo).
**Started:** 2026-07-12. Follows the customer-portal-depth investigation.

## Why

The customer portal displays inspection data well but is thin on
self-service and "awareness." Today a customer only learns that a new
inspection completed, a critical defect was found, or a report was
generated via the **weekly digest email** (`app/services/weekly_digest.py`,
admins only) — there is no in-app signal. This arc surfaces that signal in
the portal and gives customers control over the email.

## Load-bearing decisions (locked via AskUserQuestion 2026-07-12)

**D1 — Architecture: derived feed + read watermark (NOT a notifications
table).** The portal already computes a "recent activity" union over three
event sources on the dashboard (`dashboard_service.build_portfolio`, top-15
widget). The notifications feed reuses those same sources — completed
inspections, critical (severity ≥ 4) customer-visible defects, new reports —
org-scoped via `accessible_org_ids`, paginated. There is **no `notifications`
table**; items are computed on read. "Unread" is a single per-user watermark
`User.notifications_read_at`: an item is unread when its event timestamp is
newer than the watermark. `POST /notifications/mark-read` bumps the watermark
to `now()`.
  - *Trade-off accepted:* no per-item read state (only a watermark), and the
    notification types are limited to what's derivable from existing rows.
    If per-type read state or non-inspection notification types are needed
    later, migrate to a persisted table then.
  - *Event-time choice:* inspections key on `updated_at` (when the row flipped
    to PROCESSED / became visible), not `inspection_date` (flight date), so a
    just-processed inspection reads as unread even if it was flown days ago.
    Defects/reports key on `created_at`.

**D2 — UI placement: sidebar entry + unread badge → dedicated
`/notifications` page.** The app is sidebar-only (no global topbar), so the
notifications affordance is a sidebar nav item carrying an unread-count badge,
linking to a `/notifications` list page — consistent with the existing nav
pattern, no new global chrome. (A header bell was considered and deferred; it
would require introducing a topbar the app doesn't have.)

**D3 — Email preferences: per-user weekly-digest opt-out.** One toggle in
`/settings`: "Email me the weekly digest." Backed by
`User.weekly_digest_opt_in` (default true); the digest job skips opted-out
users. Matches what exists (the digest is the only email today); a
per-category × per-channel matrix was considered and rejected as premature.

## Decomposition (small-bite PRs)

- **PR 1 — backend feed (this PR).** Migration 0025 `users.notifications_read_at`
  (nullable). `app/services/notification_service.py` (derived feed + unread
  count + mark-read). `app/api/v1/notifications.py`:
  - `GET /api/v1/notifications?limit=&offset=` → feed page + `unread_count` +
    `read_at`.
  - `GET /api/v1/notifications/unread-count` → cheap count for the sidebar badge.
  - `POST /api/v1/notifications/mark-read` → bump watermark.
  Schemas in `app/schemas/notification.py` (kinds mirror `dashboard.ActivityKind`).
  Registered in the v1 router + the multi-tenant isolation drift-guard.
  Tests: `tests/test_notifications.py`.
- **PR 2 — frontend feed UI.** `/notifications` page + sidebar entry with an
  unread badge; `use-notifications` hook (feed + unread count) + mark-read
  mutation. Poll `unread-count` for the badge.
- **PR 3 — digest opt-out.** Migration `users.weekly_digest_opt_in` (default
  true); `weekly_digest.run_weekly_digest` skips opted-out admins; a toggle in
  `/settings` + the endpoint to persist it.

## Notes

- Mobile has no CI job; this arc is web + backend only.
- Backend tests run locally via `terranova/backend/.venv` against a local
  Postgres+PostGIS on :5432. CI shards are pytest-only (no ruff gate); match
  the codebase's `timezone.utc` idiom rather than ruff's `datetime.UTC`.
- The multi-tenant isolation guard (`tests/test_multi_tenant_isolation.py`)
  is stricter locally than in CI — every new `/api/v1/` route must be added to
  `KNOWN_ISOLATION_COVERED`. Done for all three notification routes.
