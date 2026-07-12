# Role Hardening — customer portal authorization

**Status:** Feature-complete — PR 1 (backend authz gates) + PR 2 (frontend
write-control gating) merged; PR 3 (forbidden panels + dev-hint fix) open
2026-07-12. All decisions shipped as designed.
**Started:** 2026-07-12. Second "portal depth" arc, after the notifications hub.

## Why

An authorization audit of the customer portal found that several write
endpoints were gated **only on the frontend** (button hidden from viewers) but
enforced nothing on the backend — `get_current_user`, i.e. ANY authenticated
user, including a read-only `viewer`, could mutate via a direct API call (and,
for defects/sites, through the normal UI). None cross tenants (every write is
org-scoped by the service layer), so the exposure is *role within your own org*,
not other customers' data — but it's still real.

**Highest severity:** `DELETE /organizations/{id}` — any authed user could
permanently delete their own org (cascades to all sites/inspections/defects).

## Load-bearing decisions (locked via AskUserQuestion 2026-07-12)

- **Write model = admin + analyst can edit data.** Org-scoped data writes
  (create/edit sites, defect status/notes, SCADA upload, org logo, inspection/
  asset create+edit) require own-org `admin` or `analyst`. `viewer` and
  `field_tech` are read-only on the web (field_tech keeps mobile photo upload,
  already `field_tech,admin`-gated).
- **Org destructive = Terranova staff only.** `PATCH` and `DELETE
  /organizations/{id}` require `is_platform_staff`. A customer's own admin must
  not be able to rename or delete their tenant (matches staff-only org creation
  from the onboarding arc).

## Key implementation decision (not a user LBD, but load-bearing)

**Staff must pass the data-write gate.** `require_role(*roles)` checks only
`user.role`, so it would reject a Terranova staff user (role usually `viewer` +
`is_platform_staff=true`). But in this managed service, staff operate the
platform and manage every tenant's data on the customer's behalf — the founder
literally creates/edits sites via the web. So a new dependency
`require_staff_or_role(*allowed)` (auth.py) admits `is_platform_staff` OR
`role in allowed`. Data writes use `require_staff_or_role("admin","analyst")`;
destructive record deletes (defect/inspection/asset) use
`require_staff_or_role("admin")`.

**Ingestion is NOT affected:** the operator/ingestion pipeline writes DIRECTLY
to the DB (`app/ingestion/pipeline.py` via `AsyncSessionLocal`/`session.add`),
not through these HTTP endpoints — verified before gating. The gated endpoints
are used by the customer web app + tests only.

## Decomposition

- **PR 1 — backend authz gates (this PR).** `require_staff_or_role` dep + gate
  the holes:
  - `require_staff_or_role("admin","analyst")`: POST/PATCH `/sites`, POST/PATCH
    `/defects`, POST/PATCH `/inspections`, POST/PATCH `/assets`, POST
    `/sites/{id}/inverter-data`, POST `/organizations/me/logo`.
  - `require_staff_or_role("admin")`: DELETE `/defects`, `/inspections`,
    `/assets`.
  - `require_staff`: PATCH + DELETE `/organizations/{id}`.
  - Tests: `test_role_write_gates.py` (viewer 403 / analyst+staff pass) +
    org staff-only tests in `test_organizations.py`.
  - Left unchanged (already correctly gated): DELETE `/sites` (admin-only, #296);
    move/sub-org endpoints (staff-or-admin enforced in-body); defect visibility
    (staff); quote accept (admin); managed flight (admin); technicians (admin).
- **PR 2 — frontend write-control gating.** Hide the now-gated controls from
  viewers via a `canEditData(me)` helper (`is_platform_staff || role in
  {admin,analyst}`) in use-current-user.ts: New-site/Edit buttons
  (sites/page.tsx), defect status select + notes editor (defect-slide-over,
  read-only view for viewers), bulk acknowledge/resolve (bulk-actions-toolbar,
  keeps CSV export), SCADA upload (scada-upload-button returns null), logo
  upload (settings). Playwright: `role-write-controls.spec.ts`.
- **PR 3 — frontend UX correctness.** Friendly forbidden panels on
  `/admin/leads`, `/admin/invoices`, `/admin/onboarding` (match
  `/admin/quotes`); fix the unconditional `terranova-ingest` dev-hint leak at
  `sites/[id]/page.tsx:~334` (gate on `NODE_ENV`).

## Notes

- No new routes → the multi-tenant isolation drift-guard is unaffected.
- The audit matrix (all mutation endpoints × backend guard × frontend gate) is
  the basis for this arc; the "correctly-guarded look-alikes" (move/sub-org)
  enforce staff-or-admin in-function rather than via a dependency and were left
  as-is.
