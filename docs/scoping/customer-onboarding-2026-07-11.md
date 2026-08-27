# Customer onboarding — from disconnected primitives to a real flow (2026-07-11)

**Status:** 🔨 **IN PROGRESS 2026-07-11.** Follow-on to the proprietary-
repositioning arc ([`proprietary-repositioning-2026-07-11.md`](proprietary-repositioning-2026-07-11.md)): now that self-
serve sign-up is gone, the ONLY way a customer gets portal access is Terranova
provisioning them — but that path is a set of disconnected primitives with a
black hole in it. This arc makes onboarding a real, in-app flow.

## Gaps found (Explore map, 2026-07-11)

1. **🕳️ Leads are write-only.** The "Request an inspection" form (`get-started`)
   POSTs to `/api/v1/leads/free-flight-request` → `lead_service.create_lead` →
   DB insert **only. No email, no notification, no admin UI.** `GET /api/v1/leads`
   (staff) exists but has no frontend page. The `Lead` model has
   `status`/`reviewed_by`/`reviewed_at`/`reviewer_note` but **no PATCH to write
   them.** If a real prospect submits the form today, the founder never finds out.
2. **🐛 `POST /api/v1/organizations` is mis-gated** — `get_current_user` only, so
   ANY authenticated user can create a top-level org (the service docstring admits
   it: organization_service.py:5-6). Should be platform-staff only.
3. **No in-app onboarding thread.** Creating a customer org + inviting their first
   user is Clerk-dashboard-only (via the `organization.created` /
   `organizationMembership.created` webhooks → `upsert_*_from_clerk`, matched by
   slug). No invite endpoint/model/UI. Attaching a quote to a new org is API-only
   (no button on the admin quote-detail page). Existing admin surface = Quotes +
   Invoices only.

Infra that already exists to build on: `app/services/mailer.py`
(`make_mailer_from_settings` + `EmailPayload`, best-effort pattern used by
managed-flight dispatch + weekly digest); `require_staff` dep; react-query
hooks convention (`use-*.ts`); `PageShell`/`PageHeader`/`Table` admin-page kit;
sidebar `staffOnly` gating.

## Load-bearing decisions (LOCKED via AskUserQuestion 2026-07-11)

- **D1 — Depth: FULL in-app onboarding.** Build the leads inbox + notifications
  + fix the org-gating bug AND a staff "onboard customer" flow that creates the
  customer org + invites the primary user via Clerk's Backend API (never leave
  the app). (Rejected: leads-inbox-only, keep org/user creation in Clerk.)
- **D2 — Lead notification: email the founder on every new lead** (best-effort,
  reuse `mailer.py`; a mail failure must never break the public submission).
  Recipient = a new `LEAD_NOTIFICATION_EMAIL` setting (prod → founder email
  `badwookie_208@hotmail.com`; blank in dev/CI → skip).
- **D3 — In-app onboarding mechanism (PROPOSED; confirm when PR 3 is built):**
  reuse the existing slug-keyed webhook architecture. Staff "onboard" endpoint
  → create our `Organization` (via the now-staff-gated create) → Clerk Backend
  API creates a Clerk Organization with the same slug → Clerk Backend API creates
  an organization invitation for the primary user (role `org:admin`). On accept,
  the existing `organizationMembership.created` webhook provisions the `User`.
  Needs `CLERK_SECRET_KEY` in the backend env (verify).

## Decomposition (small-bite PRs)

- **PR 1 — Leads inbox + email notification (this branch `feat/leads-inbox`).**
  Backend: `PATCH /api/v1/leads/{id}` (staff — set `status` + `reviewer_note`,
  stamp `reviewed_by`/`reviewed_at`); best-effort founder email on new lead in
  `create_lead` (new `LEAD_NOTIFICATION_EMAIL` setting, `run_in_threadpool`,
  never blocks). Frontend: staff `(app)/admin/leads` page (list + status filter
  + triage) + `use-leads.ts` + sidebar `staffOnly` entry. Tests: PATCH + email
  best-effort + Playwright.
- **PR 2 — Fix `POST /organizations` authz → platform-staff.** Small; add a
  staff gate + test. Prerequisite for PR 3 (staff-driven org creation).
- **PR 3 — In-app customer onboarding via Clerk Backend API** (create org +
  invite primary user; per D3). The big one; confirm D3 details first.
- **PR 4 (optional) — quote→org attach control on the admin quote-detail page**
  (backend already supports `PATCH /quotes/{id}` with `organization_id`; only the
  UI is missing). Ties lead → quote → org together.

## Open (business, not code)

Pricing for software/portal access (carried over from the repositioning arc) —
still unresolved; independent of this arc.
