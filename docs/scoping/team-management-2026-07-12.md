# Team Management (customer self-service)

**Status:** Feature-complete — PR 1 (backend) merged; PR 2 (Settings Team card)
open 2026-07-12.
**Started:** 2026-07-12. Fourth "portal depth" arc.

## Why

A customer org today can't manage its own people. The onboarding flow (staff)
seeds ONE primary admin; after that there's no in-app way for that admin to
invite teammates, change their roles, or offboard them. `/settings` only shows
read-only account facts. `GET /api/v1/users` (admin, org-scoped) lists members
but nothing mutates them.

## Load-bearing decisions (locked via AskUserQuestion 2026-07-12)

- **Removal = soft deactivate.** Add `users.is_active` (migration);
  `get_current_user` rejects an inactive user (403, mirrors how pilot auth
  rejects inactive pilots). Reversible (reactivate), preserves history/
  attribution. No hard deletes.
- **Full role management for the customer admin.** An org admin may invite/set
  ANY role (viewer / analyst / admin) within their OWN org and change roles.
  Guardrails: can't remove/demote/deactivate the LAST active admin (org-lockout
  prevention); can't touch platform staff or other orgs.

## Key facts

- Invite reuses the onboarding primitives: create a *pending* `User`
  (`clerk_user_id=NULL`, linked on first verified sign-in by the #343 webhook
  path) + `clerk_admin.send_customer_invitation(email, settings)`.
- No `is_active` concept exists anywhere today — this arc introduces it.
- `get_current_user` loads the `User` row (auth.py:150-156); the inactive check
  goes right after the `user_row is None` guard.
- Team endpoints are gated `require_role("admin")` and scoped to the caller's
  own org (`user.organization_id`) — a customer-admin self-service feature (not
  a staff cross-org tool; matches the existing admin-gated `GET /users`).
  `PATCH /users/me` (self prefs) must stay registered BEFORE `PATCH
  /users/{user_id}` so "me" isn't parsed as a UUID.

## Decomposition

- **PR 1 — backend (this PR).**
  - Migration **0027** `users.is_active` (bool, server_default true).
  - `get_current_user` → 403 for inactive users.
  - `POST /api/v1/users/invite` (admin, own org): create pending user + role +
    Clerk invite; 409 on duplicate email.
  - `PATCH /api/v1/users/{user_id}` (admin, own org): change `role` and/or
    `is_active`; guardrails (own org only, not staff, not last-admin, 404
    cross-org).
  - `UserRead` exposes `is_active`. Both new routes in the isolation drift-guard.
  - Tests: `test_team_management.py`.
- **PR 2 — frontend.** A "Team" card in `/settings` (admin-only): member list
  (name/email/role/status), invite form (email + name + role), per-member role
  dropdown + deactivate/reactivate. Playwright.

## Notes

- `GET /users` already lists all org members (incl. inactive once the column
  exists) — the card reuses it; add `is_active` to the read model so the UI can
  show status + offer reactivate.
- Last-admin guard counts ACTIVE admins in the org before any demote/deactivate.
