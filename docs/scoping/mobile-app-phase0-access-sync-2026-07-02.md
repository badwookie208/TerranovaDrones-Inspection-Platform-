# Mobile app Phase 0 — per-site access + sync API — 2026-07-02

**Status:** ✅ **SCOPED — LBDs locked via AskUserQuestion 2026-07-02.**
Implementation PRs P0.1 → P0.3 below. Backend (+ one small web UI) prerequisites
for the React Native technician app ([`technician-mobile-app-2026-07-02.md`](technician-mobile-app-2026-07-02.md));
nothing in the app can be built correctly until access + sync are settled.

## Why Phase 0 gates the app

The app's whole model is "a technician signs in and sees **only their assigned
sites**, works them **offline**, and syncs." That requires two things that don't
exist yet: a **per-site access model** (who can see which site) and a
**delta sync API** (pull-what-changed for offline). Build these first.

## Load-bearing decisions (LOCKED)

- **D1 — Simple user↔site membership.** A `user_site_assignments` join table
  (user_id, site_id). A user is assigned to a site or not; their existing org
  **role** (field_tech / analyst / …) still governs what they can *do*. No
  role-per-site.
- **D2 — Filter field_tech only.** Only `field_tech` users are restricted to
  their assigned sites. admin / analyst / viewer keep org-wide visibility
  (unchanged — no regression for existing web users). Admins manage assignments.
- **D3 — Single delta endpoint per site.**
  `GET /api/v1/field/sites/{site_id}/sync?since=<cursor>` returns everything
  changed since the cursor (site + inspections + defects + image URLs) in one
  call, plus a new cursor. Built for offline-first pull/merge.
- **D4 — Include a minimal web assignment UI.** Phase 0 ships an admin page to
  assign/unassign technicians to a site (not API-only).

## Decomposition

### P0.1 — Per-site access model + enforcement (~500 LOC, backend)

- `user_site_assignments` table (user_id FK, site_id FK, unique pair) +
  migration; `UserSiteAssignment` model.
- `assignment_service` + admin-gated endpoints:
  `GET/POST/DELETE /api/v1/sites/{site_id}/technicians` (list / assign / unassign
  a user to a site). Org-scoped (both user + site in caller's org).
- **Enforcement — the load-bearing part.** A shared
  `visible_site_ids(session, user)` helper: for `field_tech` returns their
  assigned site ids; for other roles returns `None` (= no extra filter). Applied
  to the **read paths a technician can reach**: site list/get, inspection
  list/get, defect list/get, YoY, reports, punch-list — each adds
  `Site.id.in_(visible)` when the helper returns a set. A field_tech hitting any
  of these for an unassigned site gets the same 404 as cross-org (info-theoretic
  isolation). *Sub-decision D-a below: enforce on all read paths vs field
  endpoints only.*
- Isolation coverage + tests (field_tech sees only assigned; admin unaffected;
  cross-org still 404).

### P0.2 — Mobile sync delta endpoint (~400 LOC, backend)

- `GET /api/v1/field/sites/{site_id}/sync?since=<cursor>` (field_tech must be
  assigned to the site — reuses `visible_site_ids`; 404 otherwise). Returns
  `{ site, inspections[], defects[], deleted_ids[], cursor }` where each list is
  rows with `updated_at > since` (cursor = a timestamp or opaque token).
  `deleted_ids` so the client can prune (tombstones — sub-decision D-b).
- Mutations reuse existing endpoints under the field_tech scope + rate limits:
  mark resolved = `PATCH /defects/{id}`; resolution photo = the existing defect
  photo upload. Confirm both accept `field_tech` (extend `require_role`).
- Tests: delta returns only changed rows; cursor advances; unassigned site 404;
  field_tech can PATCH a defect on an assigned site, 404 on an unassigned one.

### P0.3 — Web assignment UI (~250 LOC, frontend)

- Admin-only "Technicians" section on the site detail page: list assigned techs,
  assign (pick an org field_tech), unassign. Uses the P0.1 endpoints. Playwright.

## Open sub-decisions (resolve mid-phase)

- **D-a — enforcement surface.** Enforce `visible_site_ids` on **all** technician-
  reachable read paths (correct, bigger retrofit) vs **field/mobile endpoints
  only** for v1 (smaller, but a field_tech hitting the web API directly could see
  all org sites). **Lean: all read paths** — it's the security-correct choice and
  priority-3 (robust backend) argues against a half-measure; scope the retrofit
  to the site/inspection/defect/report/yoy read services via the one helper.
- **D-b — delete handling.** Include `deleted_ids` tombstones in the sync
  response (needs a soft-delete or a deletions log) vs full-resnapshot on a
  version bump. Lean: tombstones for defects (the mutable set); resolve in P0.2.
  **DONE (#286, migration 0015).** Chose a `defect_deletions` log (not soft-delete):
  `defect_service.delete` records a tombstone (defect_id, site_id, deleted_at)
  before deleting; sync returns tombstones with `deleted_at >= since` as
  `deleted_ids` and folds them into the cursor high-watermark. Limitation:
  only the explicit `DELETE /defects/{id}` path tombstones — inspection/site
  cascade deletes rely on re-sync (a deleted site 404s the sync).
- **D-c — cursor type.** Server `updated_at` high-watermark (simple; watch clock
  skew + same-timestamp ties) vs a monotonic sync sequence column. Lean:
  `updated_at` with a `>=` + client-side de-dup for v1; upgrade if ties bite.

## Strategic alignment

- **Priority 1 (solar):** enables the field O&M app. ✅
- **Priority 2 (fresh-hire UX):** the web assignment UI is admin-simple; the app
  it unlocks is the fresh-hire field surface. ✅
- **Priority 3 (robust backend):** per-site access control is a real multi-tenant
  refinement — one shared enforcement helper, org-isolation preserved, isolation
  drift-guard extended (not bypassed). ✅

## Recommended sequence

P0.1 (access model + enforcement) → P0.2 (sync endpoint) → P0.3 (web UI). P0.1
must land first — P0.2's scoping and every app phase depend on `visible_site_ids`.
