# Customer org hierarchy + Terranova staff oversight + customer portal (2026-07-09)

**Status:** SCOPED, load-bearing decisions D1–D3 resolved via
AskUserQuestion 2026-07-09. Not started. LARGE arc (7 PRs). PR 2 is
security-critical (rewrites the tenant-isolation read path) and MUST get
a `security-reviewer` pass before merge.

**Driver:** Founder-set requirement, 2026-07-09 session. Customers must
log in and see only their own company's data; a customer parent company
(e.g. **Orsted**) owns multiple **sub-orgs** (e.g. **Permian, Sparta,
Mockingbird**) that stay isolated from each other but roll up under the
parent; **Terranova staff** need a cross-org oversight role to manage
what each customer sees. Also: customers view + e-sign their own quotes;
introduce invoices.

## Current state (what exists today — verified 2026-07-09)

- **Flat tenancy.** Every table carries `organization_id`; reads are
  scoped `WHERE organization_id == caller.org`. No hierarchy: no
  `parent_org_id`, no site-groups. Guarded by the multi-tenant isolation
  test suite (`KNOWN_ISOLATION_COVERED` allowlist).
- **Roles** (`UserRole` in `terranova/backend/app/db/models.py`):
  `admin`, `analyst`, `viewer`, `field_tech`. No cross-org / staff role.
  Founder currently operates as `admin`.
- **Per-site scoping exists but only for `field_tech`.**
  `app/services/site_access.py::visible_site_ids` returns assigned sites
  for `field_tech`, `None` (org-wide) for everyone else. This is the
  pattern the org-subtree scoping generalises.
- **Quotes are pre-customer + org-less.** `quotes` table has NO
  `organization_id`, no customer linkage, no accept/signature fields;
  `status` is a VARCHAR an admin flips manually. All quote endpoints are
  `require_role("admin")` and deliberately cross-org (a documented
  isolation exemption because quotes predate customer orgs).
- **No invoices.** Zero invoice/billing/payment code anywhere.

## Load-bearing decisions

| # | Decision | Resolution (2026-07-09) |
|---|----------|-------------------------|
| D1 | Sub-org granularity | **A grouping of multiple sites** — a sub-org is a container; sites live under it (not 1:1 with a site). |
| D2 | Hierarchy model | **First-class sub-orgs** — `organizations.parent_org_id` self-FK. Permian/Sparta/Mockingbird are real Organizations with `parent_org_id = Orsted`. Reuses the existing per-org isolation unchanged *per sub-org*; parent + staff reads roll up across descendants. |
| D3 | Staff powers | **Full read/write across all customer orgs + control customer visibility** (publish/unpublish what each customer sees). Highest power → must be tightly gated + fully audited. |

### Open (resolve mid-arc, not blocking)

- **Q1 — Customer role.** Reuse existing roles (customer-org `admin`
  manages their users + signs quotes; `viewer` = read-only) vs a new
  `customer` role. **Recommend reuse** — a customer's own admin is just
  `admin` scoped to their org node; the new axis is staff, not customer.
- **Q2 — Hierarchy depth.** Enforce exactly 2 levels (parent → sub-org)
  for now vs arbitrary tree. **Recommend cap at 2** (validate on write),
  extensible later; keeps `accessible_org_ids` a single-hop descendant
  query.
- **Q3 — Sites at the parent level.** Allow sites directly on a parent
  org, or only on leaves? **Recommend allow any** — scope is always
  "org subtree", so a parent-level site is visible to parent+staff and
  simply has no sub-org. Existing standalone orgs stay valid unchanged.
- **Q4 — Multi-sub-org users.** One user = one org node today. A user
  who should see Permian + Sparta but NOT Mockingbird can't be expressed
  without either sitting at the Orsted parent (sees all 3) or a
  many-to-many membership table. **Recommend defer** — start 1-user /
  1-node; add `user_org_memberships` (M:N) only if a customer needs
  selective multi-unit access.
- **Q5 — Invoice placement.** Line items at sub-org (where the work
  happened) with optional consolidated billing roll-up at the parent.
  Resolve in PR 7.
- **Q6 — Staff storage.** `users.is_platform_staff` boolean (orthogonal
  to `role`) vs a separate `platform_staff` table vs a Terranova-owned
  org. **Recommend boolean flag + audit-every-action**; simplest, and
  staff act *on* a specific target org so `audit_log.organization_id`
  (NOT NULL) is satisfied by the target.

## Data-model design

- **`organizations.parent_org_id`** — nullable self-FK
  (`ON DELETE RESTRICT`; deleting a parent with children is a 409).
  Write-time validation: no cycles, depth ≤ 2 (Q2).
- **`accessible_org_ids(session, user) -> set[UUID]`** — the new shared
  enforcement helper (sibling of `visible_site_ids`):
  - platform staff → ALL org ids (bypass);
  - otherwise → `{user.org} ∪ {children of user.org}`.
  Every org-scoped **read** switches from `== org` to
  `IN accessible_org_ids`. This is the security-critical change.
- **`users.is_platform_staff`** boolean (default False) + a
  `require_staff` FastAPI dependency; staff writes audited.
- **`visible_to_customer`** flag on customer-facing records
  (defects / inspections / reports / quotes). Staff toggle; customer
  reads filter `visible_to_customer = True`. The SaaS analog of the
  operator app's NERC-CIP deliverable/deliverable_unpublishable gate.
- **Quotes:** add `organization_id` (sub-org) + `accepted_at`,
  `accepted_by`, `signature_name` (typed-signature e-sign; not a
  cryptographic signature in v1). Migrate quote endpoints
  `require_role("admin")` → `require_staff`.
- **Invoices:** new `invoices` + `invoice_line_items`, org-scoped,
  generated from an accepted quote (PR 7).

## PR decomposition (small-bite; ~300–450 LOC each)

1. **PR 1 — Hierarchy data model (no behavior change).** Migration
   `parent_org_id` + cycle/depth validation + `accessible_org_ids`
   helper + unit tests. Helper unused by endpoints yet. Backfill: all
   existing orgs → `parent_org_id = NULL` (valid standalone/leaf).
2. **PR 2 — Enforce subtree scoping on reads.** ⚠️ security-critical.
   Switch org-scoped read services from `== org` to
   `IN accessible_org_ids`. Extend the isolation suite hard: parent sees
   children; **sibling CANNOT see sibling**; leaf sees only itself;
   staff sees all. `security-reviewer` pass required.
   **As shipped (2026-07-09):** scoped to the CORE customer surfaces —
   `site` / `inspection` / `defect` / `report` / `report_job` /
   `dashboard` read services + routes — plus the API-level isolation
   suite (`tests/test_org_hierarchy_isolation.py`). Reads take
   `org_ids: set[UUID]` and filter `.organization_id.in_(org_ids)`;
   the route computes `accessible_org_ids`. **Writes stay own-org**
   (`_load(session, {org_id}, …)`) — a parent admin reads but can't
   mutate a child (test-pinned). Key safety property: the change only
   ever EXPANDS a caller's scope to their own descendants, so it cannot
   create a sibling/cross-tenant leak.
   **PR 2b (SHIPPED 2026-07-09) — finished the roll-up:** converted the
   remaining peripheral read paths from `== org` to `.in_(accessible_org_ids)`
   so a parent rolls up children on EVERY read surface: `contractor_service`
   (list/get), `asset_service` (list/get), `audit_log_service` (list + get),
   `site_yoy_service`, `acceptance_service`, `punch_list_service` /
   `punch_list_pdf`, `managed_flight_service.get_for_inspection`. Writes stay
   own-org (`_load(session, {org_id}, …)` / `request_flight` verifies `{org_id}`).
   Internal caller `report_service` (post-commissioning acceptance grade) passes
   `{org_id}` (write path). Test: `test_org_hierarchy_isolation.py::test_parent_rolls_up_child_contractor`
   (parent sees child's contractor; sibling + unrelated 404). Same safe-expansion
   property as PR 2. `list_recent_jobs_for_org` (unrouted) was already converted.
3. **PR 3 — Terranova staff role.** `is_platform_staff` + `require_staff`
   + staff bypass in `accessible_org_ids` + audit every staff mutation +
   migrate the admin-cross-org endpoints (quotes, leads) to
   `require_staff`. Seed the founder as staff.
   **As shipped (2026-07-09):** migration `0019` (`users.is_platform_staff`
   default false) + `User` model + `CurrentUser.is_platform_staff` +
   `require_staff` dependency (auth.py). `accessible_org_ids` staff bypass
   = ALL org ids (staff read every tenant). Migrated all 5 quote endpoints
   + `GET /leads` from `require_role("admin")` → `require_staff` — this
   **closes a latent cross-org leak**: once customers get their own
   `admin` users, `require_role("admin")` on those cross-org endpoints
   would have exposed every tenant's quotes/leads to any customer admin.
   Founder seed: `scripts/seed_platform_staff.py` (fail-loud if email not
   found). Audit: the existing generic AuditMiddleware already logs staff
   mutations (no change needed). Tests: `test_platform_staff.py` (staff
   reads across unrelated tenants; non-staff admin still blocked) +
   regression guards in `test_quotes_endpoint.py` / `test_leads.py` that a
   plain admin now gets 403. Also added an autouse `_reset_rate_limiter`
   conftest fixture (fixes cross-test slowapi 429 pollution the new
   site-creating tests exposed). **Deferred:** staff *write*-across-orgs on
   customer records (sites/defects) — arrives with the PR 4/5 write
   surfaces; PR 3 gives staff read-all + the cross-org sales endpoints.
4. **PR 4 — Sub-org management.** Create/list sub-orgs under a parent,
   move sites between sub-orgs, assign users to a node (staff +
   customer-admin gated). Web UI for the org tree.
   **As shipped (2026-07-09) — backend:** `POST /organizations/{parent}/sub-orgs`
   (create; gated `_authorize_manage_hierarchy` = staff OR the parent-org's
   own admin; `ensure_valid_parent` enforces depth<=2, unique slug → 409),
   `GET /organizations/{id}/sub-orgs` (list; 404 if the org isn't in the
   caller's `accessible_org_ids`), `POST /sites/{id}/move`
   (`site_service.move_to_org` — both the site's current org and the target
   must be in the caller's accessible set: 404 non-accessible site / 422
   non-accessible target / 403 non-admin). `OrganizationRead` now exposes
   `parent_org_id`. Drift-guard (`test_every_authenticated_route_has_isolation_coverage`)
   updated with the 3 new routes. Tests: `test_suborg_management.py`.
   Split into follow-ups: **PR 4b** (assign-user-to-node backend) + **PR 4c**
   (org-tree web UI).
   **PR 4b as shipped (2026-07-09):** `POST /users/{user_id}/move`
   (`UserMove` schema) — assign a user to another org node in the caller's
   accessible tree. Gated staff-or-admin; both the user's current org and
   the target must be accessible (404 non-accessible user / 422
   non-accessible target / 403 non-admin). Drift-guard + `test_user_assignment.py`.
   **PR 4c as shipped (2026-07-09) — frontend:** an "Organization structure"
   card on `/settings` (`components/org-structure-card.tsx` +
   `hooks/use-org-hierarchy.ts`) — lists the sub-org tree and, for admins,
   an inline create-sub-org form (name → client-slugified). Playwright
   `e2e/org-structure.spec.ts` (create flow + non-admin form hidden).
   **PR 8 (follow-up, 2026-07-09) shipped the move-site / move-user UI:** an
   "Assign to a sub-organization" card on `/settings`
   (`components/assign-to-suborg-card.tsx` + `useMoveSiteMutation` /
   `useMoveUserMutation` / `useOrgUsersQuery` in `use-org-hierarchy.ts`) —
   admin-only, shown once a sub-org exists; pick a site/person + a target
   sub-org → `POST /sites|users/{id}/move`. Playwright
   `e2e/assign-to-suborg.spec.ts`. (Moving items already IN a sub-org needs
   subtree-aware `GET /users`/`/sites` list pickers — the current pickers
   list the parent org's own items, which covers the primary "move down into
   a sub-org" flow.)

   **Subtree-aware move pickers SHIPPED (follow-up, 2026-07-09):** the move
   pickers now span the whole accessible tree, so an item already in a
   sub-org can be moved up to the parent or across to a sibling. Backend:
   `GET /users` gained `scope: Literal["own","subtree"] = "own"` (own-org
   default preserves the site-technicians picker; `scope=subtree` lists
   `accessible_org_ids` — security-reviewed clean, still bounded, never
   another tenant). `GET /sites` already subtree-scoped (PR 2), so no site
   backend change. Frontend (`assign-to-suborg-card.tsx`): `useOrgUsersQuery`
   passes `scope=subtree`; each source option is labeled with its current
   org (`Name — OrgName`); the target dropdown offers `{parent org} ∪
   sub-orgs` minus the item's current org ("Orsted (parent)" tagged), so a
   move is always a real relocation. Selecting a source resets the target.
   Tests: `test_user_list_scope.py` (own vs subtree, no cross-tenant leak,
   invalid-scope 422) + rewritten `e2e/assign-to-suborg.spec.ts` (down /
   up-to-parent / labels / sibling-target-excludes-self). No migration; no
   new route (drift-guard unchanged). Also corrected a stale PR-1-era
   docstring in `org_access.py` (claimed the staff bypass was future work).
5. **PR 5 — Customer visibility gating.** `visible_to_customer` flag +
   staff publish/unpublish controls + customer reads filtered. May split
   per record type.
   **As shipped (2026-07-09) — defects:** owner decision = **visible by
   default** (`defects.visible_to_customer` migration `0020` default `true`
   — no data blackout on deploy) + staff can hide. `POST /defects/{id}/visibility`
   (`require_staff`, `DefectVisibilityUpdate {visible}`) publishes/unpublishes;
   loads with `is_staff=True` so a hidden defect can be re-shown. Reads
   (`list_for_org` / `get` / `_load` / `get_asset_path`) gain `is_staff` —
   non-staff filter `visible_to_customer=True` (hidden → 404 / excluded
   from lists, same info-theoretic isolation as the org & NERC-CIP gates);
   staff see all so they can curate. `DefectRead` exposes the flag.
   **⚠️ Security review caught that the gate was applied only in
   `defect_service` — hidden defects still leaked through ~10 OTHER
   customer-facing defect read paths** (report PDF, punch-list CSV/PDF,
   mobile field-sync, dashboard KPIs + recent-critical, inspection
   `defect_count`, acceptance grade, YoY, weekly digest, correlation view).
   Fixed by an **unconditional** `visible_to_customer=True` filter on every
   one of those aggregate/deliverable/analytics queries (a hidden defect is
   a customer-artifact exclusion regardless of viewer; staff curate via the
   direct defect list). Uniform filter → grep-auditable. Regression guard:
   `test_defect_visibility.py` asserts inspection `defect_count` + dashboard
   `open_critical` drop when a defect is hidden.
   **Deferred:** the flag on inspections / reports / quotes as first-class
   records (defects is the primary customer finding) + a staff UI
   for the toggle (API-only for now).
6. **PR 6 — Quotes: org-attach + customer view/e-sign.** `organization_id`
   on quotes; customer-scoped GET; accept/sign endpoint
   (`accepted_at`/`accepted_by`/`signature_name`) + status transition +
   audit; web customer quote-view + sign UI.
   **Decisions (owner, 2026-07-09):** logged-in portal flow (not magic-link);
   staff explicitly attaches a quote to a customer org (not email auto-match).
   **PR 6 as shipped (2026-07-09) — backend:** migration `0021` adds
   `quotes.organization_id` (nullable, staff-attached) + `accepted_at` /
   `accepted_by` / `signature_name` (typed-signature e-sign, not cryptographic).
   Staff attach via `QuoteCreate`/`QuoteUpdate.organization_id`. Customer
   endpoints (org-scoped, registered before `/{quote_id}` so the literal
   `mine` isn't parsed as an int): `GET /quotes/mine` (list attached quotes
   in `accessible_org_ids`), `GET /quotes/mine/{id}` (404 outside the tree),
   `POST /quotes/mine/{id}/accept` (**admin-only**; quote must be attached +
   `sent` + unexpired → 404/409; records signature + accepted_at/by,
   status→accepted). Audited by the generic middleware. Drift-guard (org-scoped)
   + `test_quote_esign.py`.
   **PR 6b as shipped (2026-07-09) — frontend:** a customer `/quotes`
   ("My quotes") page (`hooks/use-my-quotes.ts` + `app/(app)/quotes/page.tsx`
   + sidebar entry) — lists attached quotes with status/total; for a `sent`
   quote an **admin** gets a "Review & sign" sheet (typed-name signature →
   `POST /quotes/mine/{id}/accept`), then the row shows "Signed by …".
   Viewers see no accept button. Playwright `e2e/customer-quotes.spec.ts`.
   **Follow-up FIXED (PR 9, 2026-07-09):** the staff `/admin/quotes` nav
   entry was `role=admin`-gated, so a customer-org admin saw it + 403'd on
   click. PR 9 adds read-only `is_platform_staff` to `UserRead` (safe — the
   flag is never settable via a request body, only read) + `CurrentUser`
   (frontend) + a `staffOnly` NavItem gate; `/admin/quotes` now hides unless
   `is_platform_staff`. Tests: `test_users_list.py::test_users_me_exposes_platform_staff_flag`
   + `sidebar-role-gate.spec.ts` (staff sees it; non-staff admin doesn't).
7. **PR 7 — Invoices.** `invoices` + line items (org-scoped),
   generate-from-accepted-quote, customer view, staff manage,
   paid/unpaid status. Resolve Q5 here.
   **Q5 resolved:** invoices live at the **sub-org** level
   (`invoices.organization_id`); a parent sees children's invoices via the
   subtree read (`accessible_org_ids`) — no separate consolidated entity.
   **PR 7 as shipped (2026-07-09) — backend:** migration `0022` adds
   `invoices` + `invoice_line_items` (org-scoped; `quote_id` nullable; manual
   `draft/sent/paid/void` status — no payment processor v1; number derived
   from `id` = `INV-000NN`). Staff (`require_staff`, cross-org): `POST
   /invoices`, `POST /invoices/from-quote/{id}` (copies an accepted+attached
   quote → 409 otherwise), `GET /invoices`, `PATCH /invoices/{id}` (status;
   stamps issued_at/paid_at). Customer (org-scoped): `GET /invoices/mine`,
   `GET /invoices/mine/{id}` (404 outside tree). Drift-guard + `test_invoices.py`.
   **Deferred to PR 7b:** the customer invoice-view web UI (shipped #325).
   **Invoice PDF SHIPPED (PR 10, 2026-07-09):** `app/services/invoice_pdf.py`
   (mirrors quote_pdf — WeasyPrint lazy, injectable `writer` for CI) +
   `app/reporting/templates/invoice.html` (reuses quote.css) +
   `GET /invoices/mine/{id}/pdf` (org-scoped via `get_for_org` → 404 outside
   tree; bill-to = the invoice's org name) + a "PDF" download button on the
   customer `/invoices` page (blob-download w/ Bearer, mirrors admin quotes).
   Tests: `test_invoice_pdf.py` (HTML content + endpoint 200 application/pdf +
   cross-org 404) + `customer-invoices.spec.ts` (PDF button fires the fetch).
   **Staff invoice-management UI SHIPPED (PR 11, 2026-07-09):** `/admin/invoices`
   (staffOnly nav, `Billing`) — lists all invoices (staff cross-org) with a
   per-row status control (draft/sent/paid/void → `PATCH /invoices/{id}`) and
   an "accepted quotes to invoice" section that generates an invoice from an
   accepted quote (`POST /invoices/from-quote/{id}`). Hooks in
   `use-admin-invoices.ts` (reuses `useQuotesListQuery({status:'accepted'})`).
   Backend enrichment: `InvoiceRead.organization_name` (populated only on the
   staff `list_all` via a bulk org-name lookup — no relationship/lazy-load;
   customer own-org views leave it None). Tests: `test_invoices.py::test_staff_list_includes_org_name`
   + `admin-invoices.spec.ts` (generate-from-quote + status change).

   **Staff defect-visibility toggle UI SHIPPED (PR 12, 2026-07-09):** the
   defect detail page (`/defects/[id]`) now carries a staff-only hide/show
   control in the header, gated on `useCurrentUser().is_platform_staff`. It
   calls the existing `POST /defects/{id}/visibility` (require_staff, from
   PR 5) via `useSetDefectVisibilityMutation(defectId)` in `use-site-detail.ts`
   (plain `useApiClient` — no offline queue; desktop staff surface). Button
   reads "Hide from customer" when visible / "Show to customer" when hidden;
   a "Hidden from customer" outline badge renders next to the severity chip
   while a defect is hidden (staff-only). `DefectRead.visible_to_customer?`
   added to the shared interface. Non-staff never receive the control (and
   never receive hidden defects anyway — the PR 5 read-path filter). No
   backend change. Tests: `defect-visibility.spec.ts` (hide → POST
   {visible:false}; hidden-state badge + Show label; non-staff sees no
   control). FE-only PR; verified via tsc + eslint + playwright locally.

**Sequencing:** 1 → 2 → 3 are the tenancy foundation and must land in
order. 4/5 depend on 3. 6 depends on 2 (+3 for the staff-side). 7
depends on 6. Frontend work rides PRs 4–7.

## Risks / notes

- **PR 2 is the blast-radius PR.** A missed query left on `== org`
  silently over- or under-exposes data. Inventory every org-scoped read
  first; the isolation suite is the safety net; get the security review.
- **Breaking semantics change:** `admin` stops meaning "cross-org
  founder" and becomes "customer-org admin." The cross-org power moves to
  `is_platform_staff`. Migrate the founder + the quote/lead endpoints in
  the same PR (3) so there's never a window where nobody can reach them.
- **Prod backfill is a no-op** (all existing orgs become standalone
  leaves) — safe, but exercise `scripts/migrate.py` observability.
- Mobile app (`field_tech`) already subtree-agnostic (its own
  `visible_site_ids`); confirm PR 2 composes the two filters (a
  field_tech in a sub-org sees assigned sites within that sub-org).

## Cross-references

- `terranova/backend/app/db/models.py` — Organization, User, UserRole,
  Site, Quote, QuoteLineItem
- `terranova/backend/app/services/site_access.py` — the
  `visible_site_ids` pattern `accessible_org_ids` generalises
- `terranova/backend/app/api/v1/quotes.py` — admin-cross-org endpoints to
  migrate to `require_staff` (PR 3) + extend for customer e-sign (PR 6)
- multi-tenant isolation test suite (`KNOWN_ISOLATION_COVERED`) — the
  drift-guard PR 2 must extend
- `docs/scoping/mobile-app-phase0-access-sync-2026-07-02.md` — the
  per-site access precedent this arc mirrors at the org level
