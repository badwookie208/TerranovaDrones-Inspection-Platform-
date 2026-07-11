# Repositioning — proprietary managed service, not self-serve SaaS (2026-07-11)

**Status:** 🔨 **IN PROGRESS 2026-07-11.** Owner flagged that the web app reads
as a self-serve product anyone can sign up for and operate. Reality: **the
software is proprietary to Terranova. Terranova flies the drones and runs the
(desktop) operator app; customers only get a portal to view data Terranova
uploaded for them.** Access is provisioned by Terranova, never self-served.

## Why now

Reviewing the live app, the owner saw copy + flows written for the wrong
business model. Two problems, one of them a real security exposure:

1. **Security (live):** Clerk `user.created` webhook auto-attached ANY newly
   registered account to the oldest `Organization` as VIEWER
   (`clerk_webhook_service.upsert_user_from_clerk` → `_resolve_default_org`).
   Combined with open `/sign-up` (Clerk hosted registration) + the webhook being
   live in prod (`CLERK_WEBHOOK_SIGNING_SECRET` set — an unsigned probe to
   `POST /api/v1/clerk/webhook` returns 401), a stranger could self-register and
   land inside an existing org with read access to its sites/inspections/defects/
   reports. Blast radius = whatever is in the *oldest* org. Previously noted as
   "deferred, non-blocking at N=1" in the managed-services memo; owner has now
   decided to close it.
2. **Positioning (copy):** landing + pricing say *"your inspection crew flies
   with our desktop operator app,"* *"your plant data stays on your own
   machines,"* self-serve `/sign-up`, "no sales cycle," "Get started/buy" CTAs —
   all describing a customer-operated, self-purchased product. Inverts reality.

Note: `get_current_user` already 401s ("User not provisioned") any Clerk id with
no matching `User` row, so the JWT path alone was never a hole — the webhook was.
Also `/get-started` is already a lead-capture form (request-an-inspection), which
fits the managed-service model and stays.

## Load-bearing decisions (LOCKED via AskUserQuestion 2026-07-11)

- **D1 — Access:** *Close the self-provisioning path fully.* Remove public
  `/sign-up`; `user.created` must NOT auto-attach strangers to a default org.
  Access is granted only by explicit Terranova provisioning (an
  `organizationMembership.created` event carries a real org from Clerk, or an
  admin/seed action). (Rejected: "remove sign-up UI only" — leaves the webhook
  hole; "leave as-is".)
- **D2 — Positioning:** *Managed service, view-only portal.* Rewrite landing +
  pricing so it's clear Terranova flies + operates the proprietary operator app;
  customers get a portal to view their own data. Keep a real marketing site.
  (Rejected: login-first minimal splash; keep current framing.)
- **D3 — Pricing page:** *Public service pricing, reframed.* Keep transparent
  prices as what Terranova charges to fly + deliver reports + portal access; drop
  self-serve "get started/buy" CTAs, replace with "request an inspection." The
  actual $ and whether to add a separate software/portal-access line is an open
  business question to revisit — not settled here. (Rejected: contact-for-pricing;
  take pricing down.)

## Decomposition (small-bite PRs)

- **PR 1 — backend: close the webhook auto-provision (SECURITY, lands first,
  standalone).** `upsert_user_from_clerk` no longer creates a `User` in a default
  org on `user.created`/`user.updated`; it only links/updates a pre-existing row
  (by `clerk_user_id`, then email). No match ⇒ log + no-op (return None). Remove
  the now-unused `_resolve_default_org`. Membership + org events unchanged (that
  IS the legitimate provisioning path). Rewrite `test_user_created_with_fresh_
  identity_inserts_new_row` → asserts NO row is created. This alone closes the
  data exposure regardless of the frontend (a self-signup gets no `User` row →
  `get_current_user` 401). Recommended defense-in-depth (manual, Clerk dashboard):
  restrict/disable public sign-ups.
- **PR 2 — frontend: repositioning copy + remove self-serve sign-up.** Rewrite
  landing (`app/page.tsx`) + pricing (`app/pricing/page.tsx`) to managed-service
  framing (we fly / we operate the app / hosted view-only portal). Delete the
  `/sign-up` route; change "Get started"→`/sign-up` CTAs to "Request an
  inspection"→`/get-started` (and "Sign in"). Update `robots.ts` + the
  `landing-page` / `pricing-page` / `not-found-and-robots` Playwright specs.

## Open (business, not code)

Pricing strategy for software/portal access — bundle into inspection fees, or a
separate portal-access line? Owner to decide; PR 2 keeps the current numbers and
just reframes them, so this can change later without a rewrite.
