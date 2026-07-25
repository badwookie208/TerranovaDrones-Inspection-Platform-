# Runbook — cut Clerk from `pk_test_` (dev tier) to `pk_live_` (prod tier)

**Audience:** founder, single-use (this rotation happens once per
deployed environment per Clerk-domain change).
**Drill cadence:** N/A — single cutover event per environment. Re-
read this runbook only if the custom domain itself ever changes, or
if a new prod environment (e.g. EU residency tier, staging-with-real-
data) is stood up.

**What this runbook does**: migrates the production frontend from
Clerk's development tier (`pk_test_...@equipped-wasp-22.clerk.accounts.dev`)
to Clerk's production tier under a custom domain you control.
Walks: domain procurement → Render custom-domain wiring → Clerk
prod-application setup → env-var swap → verification → rollback.

**What this runbook does NOT cover**:
- Migrating existing dev-tier users to the prod-tier instance. Clerk
  treats dev + prod as separate applications; users do not carry over
  automatically. Today this is a non-issue because **no real
  customers have signed up yet** — the dev-tier instance currently
  has only owner test accounts. If real users exist when the cutover
  happens, see "Migrating existing users" at the bottom.
- Email-DNS setup for branded `noreply@<your-domain>` sender (separate
  decision; Clerk prod tier supports it but it's an additional
  vendor + DNS chunk — defer unless the test-tier
  `noreply@clerk.accounts.dev` sender is rejected by a real
  customer's corp mail filter).
- Rotating any other vendor's prod-tier credentials (S3 / Sentry /
  Mapbox / SMTP / PostHog). See per-vendor runbooks (TODO; create
  as each rotation lands).

## Why this exists

Per `docs/scoping/customer-onboarding-newcomer-assessment-2026-06-28.md`
finding **S1.1**, the production frontend at
`https://terranova-frontend.onrender.com` is currently serving a
Clerk publishable key with the `pk_test_` prefix:

```
data-clerk-publishable-key="pk_test_ZXF1aXBwZWQtd2FzcC0yMi5jbGVyay5hY2NvdW50cy5kZXYk"
```

(the base64 segment decodes to `equipped-wasp-22.clerk.accounts.dev`).

That's Clerk's **development tier**. Real customer signups would land
in the dev-tier instance, which has:
- Dev-tier email branding (`@equipped-wasp-22.clerk.accounts.dev`
  sender — looks like a phishing domain to corp mail filters)
- A 100-user cap (verify current cap in Clerk dashboard; may have
  changed since this runbook was written)
- Dev-tier rate limits + no SLA
- The dev subdomain visible in OAuth consent screens + magic-link
  URLs

This is a downstream consequence of the **Phase 6 custom-domain
deferral** during the 2026-06-26 deploy (Clerk's prod tier requires
a custom domain — the `onrender.com` subdomain isn't accepted for
`pk_live_`). The cutover unblocks first paid customer signup.

## Surface map — what reads the Clerk publishable key + secret

| Consumer | How it gets the key | Action needed on cutover |
|---|---|---|
| **Frontend service `terranova-frontend`** on Render | `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` env (`sync: false` in `render.yaml`) — manual per environment | **Manual update** in Render dashboard from `pk_test_...` → `pk_live_...`; triggers redeploy. |
| **Backend service `terranova-backend`** on Render | `CLERK_SECRET_KEY` env (`sync: false`) | **Manual update** from `sk_test_...` → `sk_live_...`; triggers redeploy. Required for the Clerk webhook signing verification + JWT validation in `app/middleware/auth.py`. |
| **Clerk webhook endpoint** `/api/v1/clerk/webhook` | `CLERK_WEBHOOK_SIGNING_SECRET` env (`sync: false`) | **Manual update** from dev-instance signing secret → prod-instance signing secret (a different value from `CLERK_SECRET_KEY`; lives under the prod app's Webhooks tab in Clerk). |
| **Local `.env.local`** for `npm run dev` | `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` + `CLERK_SECRET_KEY` | **DO NOT update** — local dev should stay on the dev-tier Clerk instance so local testing doesn't pollute prod user counts. |
| **GitHub Actions CI** | Currently no Clerk-dependent CI (auth bypass via `AUTH_DEV_BYPASS=true`) | n/a. |

If you add a fourth Clerk-credential consumer in the future, **update
this table FIRST** before shipping the consumer. The runbook is the
source of truth.

## Pre-cutover checklist

- [ ] You are the platform owner (or have explicit owner approval) — Clerk-tier change touches billing + customer-visible domain
- [ ] You have admin access to the Render dashboard (terranova-drones-llc org)
- [ ] You have / can create a Clerk account that will own the prod application
- [ ] You have decided on a **custom domain** for the platform (see Phase 1 below)
- [ ] You have a payment method ready for both the domain registrar and Clerk prod tier (see "Costs you'll incur" below)
- [ ] The platform is **not** in the middle of a deploy (check Render dashboard)
- [ ] No real customer signups have happened yet (run a Clerk dashboard user-list check; if real users exist, see "Migrating existing users" at the bottom BEFORE proceeding)

## Costs you'll incur

| Vendor | Item | Recurring cost (USD) | One-time cost (USD) |
|---|---|---|---|
| Domain registrar (Namecheap / Cloudflare / Porkbun) | Domain registration | ~$12-15/yr for `.com`, ~$25/yr for `.app` (HTTPS-only TLD; recommended for SaaS) | $0 |
| Clerk | Prod tier (Pro plan or Production-only addon) | **Verify current pricing** at clerk.com/pricing; was $25/mo + per-MAU at runbook-write time, may have changed | $0 |
| Render | Custom domain (free on all tiers including basic) | $0 | $0 |
| (optional) Email DNS | SPF / DKIM / DMARC records | $0 (DNS-only) | 1 hour setup time |

**Total recurring cost adder**: ~$25-40/mo + ~$25/yr. Verify both
vendor prices before committing — pricing pages drift.

## The procedure

### Phase 1 — Pick + register the custom domain

> **⚠ Decision landmine #1:** The domain choice is **load-bearing** —
> it's what customers will see in emails, OAuth screens, and the
> address bar forever. Pick a domain that won't need to change in
> 12 months. Once Clerk prod is wired to a domain, swapping domains
> means another full cutover.

#### 1a. Pick a domain

Options to consider (run `whois <candidate>` or check availability at
your chosen registrar):

| Candidate shape | Pros | Cons |
|---|---|---|
| `terranova.app` (or `.energy`, `.dev`) | Brandable; clean | `.app` TLD enforces HTTPS-only (fine for us); `.energy` reads industry-specific (good for solar+substation positioning); availability varies |
| `terranovadrones.com` | Matches company name; `.com` is highest-trust TLD | Long; some asset managers will mistype |
| `terranova-platform.com` | Descriptive | Hyphens are a friction signal; less brandable |
| `<3-letter-acronym>.app` | Punchy | Most 3-letter combos are taken; need to check |

**Owner picks the domain.** This runbook proceeds with the placeholder
`<DOMAIN>` — substitute your actual choice every place you see it.

#### 1b. Register the domain

Use your preferred registrar (Cloudflare Registrar, Namecheap, Porkbun
all work). Recommended:
- Cloudflare Registrar charges at-cost (no markup); free DNS + free
  TLS proxy is a bonus
- Namecheap charges slightly above cost but has the most-familiar UI

Buy at least 1 year; auto-renewal ON. Add the registrar's
2FA / domain-lock features (prevents transfer-out attacks).

#### 1c. Verify the domain resolves

After registration + DNS propagation (typically 10-30 min for a new
domain; up to 24h worst case):

```bash
dig <DOMAIN> @1.1.1.1
# Should return either NXDOMAIN (no records yet — fine) or your
# registrar's parking-page IP. Either is OK; we'll point it at
# Render next.
```

### Phase 2 — Wire the custom domain to Render

Render supports custom domains free on every tier (including the
`basic-256mb` Postgres tier per the surface map; this is the frontend
service, which is on Render's free web-service tier).

#### 2a. Decide the subdomain structure

Recommended (single-tenant SaaS shape):
- `<DOMAIN>` itself → marketing landing page (will be the new `/`
  after PR 1 of the polish bundle lands per the assessment memo)
- `app.<DOMAIN>` → frontend service (where customers log in + see
  their dashboard)
- `api.<DOMAIN>` → backend service (FastAPI; CORS + Clerk JWT
  verification target)
- `accounts.<DOMAIN>` → Clerk-managed subdomain (Phase 3 sets this up)
- `clkmail.<DOMAIN>` (or vendor-specified) → Clerk-managed email
  CNAME (Phase 3)

**Owner picks the subdomain structure.** This runbook proceeds with
the above defaults — substitute your actual choices if you diverge.

#### 2b. Add custom domain to Render frontend service

1. Render dashboard → `terranova-frontend` service → **Settings** →
   **Custom Domains** → **Add Custom Domain**
2. Enter `app.<DOMAIN>` → Save
3. Render shows the DNS record you need to add (typically a CNAME
   `app.<DOMAIN>` → `terranova-frontend.onrender.com`)
4. Add that record at your registrar's DNS panel (TTL: 300 or 600)
5. Back in Render, click **Verify** — TLS cert provisions
   automatically via Let's Encrypt; takes ~5-10 min
6. Once green, `https://app.<DOMAIN>` serves the same content as
   `https://terranova-frontend.onrender.com`

#### 2c. Add custom domain to Render backend service

Same steps for `api.<DOMAIN>` → `terranova-backend-bbqs.onrender.com`.
Once green, `https://api.<DOMAIN>/health` should return `{"status":"ok"}`.

#### 2d. Verify both subdomains

```bash
curl -sS https://app.<DOMAIN>/ | head -5
# Expect: Next.js SPA shell (same as terranova-frontend.onrender.com)

curl -sS https://api.<DOMAIN>/health
# Expect: {"status":"ok"}
```

### Phase 3 — Set up Clerk production application

#### 3a. Create the prod Clerk application

1. Clerk dashboard → org → **+ Create application** (NOT "switch
   instance" on the existing dev app — prod tier is a separate
   application object, not a tier flip)
2. Name: `Terranova Production` (or whatever's unambiguous vs the
   existing `equipped-wasp-22` dev app)
3. Sign-in methods: enable the same set as the dev app (email +
   password is the minimum; add Google OAuth if dev had it)
4. Plan: **Production / Pro** (verify current naming; was "Pro"
   at runbook-write time)
5. Confirm payment method

After creation, Clerk takes you to the new app's dashboard. **You are
now in a NEW application** — the dev app at `equipped-wasp-22` is
unchanged.

#### 3b. Configure the production domain in Clerk

1. New prod app → **Domains** → **Add production domain**
2. Enter `app.<DOMAIN>` (the customer-facing frontend subdomain from
   Phase 2)
3. Clerk gives you DNS records to add (typically 2-4 CNAMEs covering
   `accounts.<DOMAIN>`, `clkmail.<DOMAIN>`, and DKIM/SPF for the
   email subdomain)
4. Add ALL the records at your registrar (TTL 300; copy exactly)
5. Back in Clerk, click **Verify** for each record — takes 5-30 min
   per record depending on DNS propagation
6. Once all green, Clerk's prod tier is wired to your custom domain

#### 3c. Capture the prod publishable key + secret + webhook secret

In the new prod app dashboard:
- **API Keys** → copy the **Publishable key** (starts with `pk_live_...`)
- **API Keys** → copy the **Secret key** (starts with `sk_live_...`)
- **Webhooks** → click **+ Add Endpoint** (if not already there) →
  URL = `https://api.<DOMAIN>/api/v1/clerk/webhook` → select the
  same event types the dev webhook listens for (typically `user.*`
  and `organization.*` — confirm in `app/api/v1/clerk_webhook.py`)
  → Save → copy the **Signing Secret** (starts with `whsec_...`)

Save all three to your password manager. **DO NOT paste any of them
into chat / email / file you'd commit.**

### Phase 4 — Swap the env vars in Render

#### 4a. Update frontend env vars

Render dashboard → `terranova-frontend` → **Environment** → for each:

| Env var | Old value | New value |
|---|---|---|
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | `pk_test_...` | `pk_live_...` (from Phase 3c) |
| `NEXT_PUBLIC_CLERK_SIGN_IN_URL` | `/sign-in` | unchanged |
| `NEXT_PUBLIC_CLERK_SIGN_UP_URL` | `/sign-up` | unchanged |
| `NEXT_PUBLIC_CLERK_AFTER_SIGN_IN_URL` | `/dashboard` | unchanged |
| `NEXT_PUBLIC_CLERK_AFTER_SIGN_UP_URL` | `/dashboard` | unchanged |
| `NEXT_PUBLIC_API_URL` (verify name in `render.yaml`) | `https://terranova-backend-bbqs.onrender.com` | `https://api.<DOMAIN>` |

After saving, Render auto-redeploys the frontend (~3-5 min).

#### 4b. Update backend env vars

Render dashboard → `terranova-backend` → **Environment** → for each:

| Env var | Old value | New value |
|---|---|---|
| `CLERK_SECRET_KEY` | `sk_test_...` | `sk_live_...` (from Phase 3c) |
| `CLERK_WEBHOOK_SIGNING_SECRET` | `whsec_...` (dev) | `whsec_...` (prod, from Phase 3c) |
| `CORS_ORIGINS` | Includes `https://terranova-frontend.onrender.com` | Add `https://app.<DOMAIN>` (keep the onrender.com entry temporarily for rollback). Comma-separated, no spaces around the comma. |

After saving, Render auto-redeploys the backend (~3-5 min).

> **⚠ Verify landmine:** Render's "Save Changes" button does not always
> persist the new value on the first click — saw this 2026-06-29 where
> the CORS_ORIGINS edit appeared to save in the UI but the redeployed
> service still served the old value, blocking every request from the
> new app subdomain. **Don't trust the UI confirmation alone** — after
> the redeploy banner clears, run the CORS preflight probe in Phase 5a
> below before moving on.

#### 4c. Update Render service `Custom Domains` settings

If you used Render's "Custom Domain" feature for `app.<DOMAIN>` in
Phase 2b but the frontend's `NEXT_PUBLIC_FRONTEND_URL` env var
(if any) still references the `onrender.com` URL, update that too.
Grep `render.yaml` for any `terranova-frontend.onrender.com`
hardcoded strings and either env-var them or update them.

### Phase 5 — Verify

#### 5a. Health checks pass on the new domain

```bash
curl -sS https://api.<DOMAIN>/health
# Expect: {"status":"ok"}

curl -sS https://app.<DOMAIN>/ | grep -o 'pk_[a-z]*' | head -1
# Expect: pk_live
# If you see pk_test, the env-var update didn't trigger a rebuild —
# manually trigger a Deploy in Render's UI
```

**CORS preflight from the new app subdomain.** Pins the Phase 4b
`CORS_ORIGINS` edit — UI-only confirmation has been seen to lie
(see the verify-landmine in Phase 4b). This is the cheapest probe
that catches the failure mode without needing a logged-in browser.

```bash
curl -sS -X OPTIONS "https://api.<DOMAIN>/api/v1/dashboard/portfolio" \
  -H "Origin: https://app.<DOMAIN>" \
  -H "Access-Control-Request-Method: GET" \
  -H "Access-Control-Request-Headers: authorization,content-type" \
  -D - -o /dev/null -w "HTTP:%{http_code}\n"
# Expect: HTTP:200 AND a response header line:
#   access-control-allow-origin: https://app.<DOMAIN>
#
# If you see HTTP:400 with NO `access-control-allow-origin` header,
# the CORS_ORIGINS env var did NOT persist. Re-edit it in the Render
# UI, wait for redeploy, re-probe. Don't proceed to 5b until this
# probe returns the allow-origin header for the new subdomain —
# every authenticated `/api/v1/*` call from the live frontend will
# fail otherwise, and the symptom (`Failed to fetch` / portfolio
# error copy on the dashboard) is easy to mis-attribute to webhook
# or auth bugs.
```

#### 5b. Sign up cold as a fresh customer

> **⚠ Verify landmine:** sign up using an email address that does
> NOT already exist in either the dev OR prod Clerk app. If you
> reuse an existing dev-app email, you'll be confused about whether
> the signup hit the right app.

1. Open an incognito browser window
2. Visit `https://app.<DOMAIN>` → should redirect to `/sign-in`
3. Click "Sign up" → enter the fresh email
4. Verify the email goes to your inbox + the **sender domain is
   yours** (e.g. `noreply@<DOMAIN>` or Clerk's branded sender for
   prod tier) — NOT `equipped-wasp-22.clerk.accounts.dev`
5. Complete signup → land on `/dashboard`
6. Check the dashboard rendered (data will be empty per S1.3 — that's
   a separate polish PR, not a Clerk issue)
7. In a NEW tab, open Clerk dashboard → prod app → **Users** →
   confirm the new signup appears in the **prod** app's user list
   (NOT the dev app)

#### 5c. Webhook integration works

After Phase 5b's signup completes, the prod backend should have
received a `user.created` webhook + persisted an organization +
user row. Verify:

```bash
# Replace <ADMIN_TOKEN> with a prod-tier admin JWT
# (or use AUTH_DEV_BYPASS=true with the new admin email in dev)
curl -sS -H "Authorization: Bearer <ADMIN_TOKEN>" \
  https://api.<DOMAIN>/api/v1/users/me
# Expect: JSON with the new user's email + role
```

If the webhook didn't fire (no user row in prod DB after signup):
- Check Clerk prod dashboard → Webhooks → Endpoint → **Logs**
- 401 = signing secret mismatch; re-check `CLERK_WEBHOOK_SIGNING_SECRET` in
  Render
- 404 = backend not deployed or webhook URL wrong; re-check the Endpoint URL in Clerk dashboard → Webhooks (NOT `CORS_ORIGINS` — that's the browser-CORS env var, unrelated to webhook delivery)
- Timeout = backend cold-start; Render free tier sleeps after 15 min
  inactivity — confirm + see follow-up about $7/mo always-on tier

#### 5d. Update memory + project state

Update `docs/scoping/customer-onboarding-newcomer-assessment-2026-06-28.md`
S1.1 status from `IDENTIFIED` → `RESOLVED` with the cutover date +
commit hash. Update the project-state memo's "Live prod URLs"
section to use `https://app.<DOMAIN>` + `https://api.<DOMAIN>` (and
note both old onrender.com URLs are now stale / rollback-only).

### Phase 6 — Rollback path (if cutover surfaces a blocking issue)

If Phase 5 verification fails OR a real customer signup breaks
mid-cutover, rollback steps:

1. Render frontend → Environment → revert
   `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` to the `pk_test_...` value
   (you saved it before swapping, right? — if not, fetch from the
   dev app's API Keys page)
2. Render backend → Environment → revert `CLERK_SECRET_KEY` +
   `CLERK_WEBHOOK_SIGNING_SECRET` to the dev values
3. Both services auto-redeploy
4. Verify `https://terranova-frontend.onrender.com` (the original
   URL, still resolves) serves `pk_test_...` again
5. **The new custom domain `app.<DOMAIN>` will be broken** until the
   prod Clerk app is fixed — but that's expected during rollback
6. Investigate the failure mode in Clerk dashboard logs + Render
   logs; re-attempt cutover when the issue is isolated

> Rollback preserves the dev Clerk app + its existing users. Users
> who signed up against the prod app DURING the cutover window are
> stranded in the prod app — they cannot log in via the dev tier.
> Mitigation: hold cutover during a window when no real signups are
> expected (e.g. weekend evening); broadcast to any active pilot
> customers before starting.

## Migrating existing users (if real customers signed up before cutover)

**Today (2026-06-28): not applicable** — the dev Clerk instance has
only owner test accounts.

**If it becomes applicable**: Clerk does NOT provide an in-dashboard
"migrate users from dev to prod" button. Options:
1. **Manual recreate** — for ≤5 users, email each customer asking
   them to re-sign-up at the new domain. Owner manually re-creates
   their organization + permissions on the prod side. Best for
   tiny pilot.
2. **Bulk export + import via Clerk API** — Clerk's Backend API
   supports `POST /v1/users` with `password_hashes` for migration.
   Requires the original password hashes from the dev app's
   export — Clerk exposes these on request via support ticket.
   Customers can keep their existing passwords. Best for ≥10 users.
3. **Magic-link reset flow** — recreate user records without
   passwords; trigger Clerk's "set a password" magic link to each
   customer's email. Customers set a new password on first login.
   Best when password-hash export is unavailable.

Pick based on user count + acceptable customer friction at cutover
time. Document the chosen approach as a new sub-runbook here when
the migration actually happens.

## What broke last time

(empty — first cutover; populate after Phase 5 completes with any
gotchas worth baking in for future cutovers)

---

**Last verified end-to-end:** [TBD — fill in after first successful
run]
**Last drilled:** [TBD]
**Cross-references:** `docs/scoping/customer-onboarding-newcomer-assessment-2026-06-28.md`
(S1.1) · `docs/operator/runbooks/render-deploy.md` (initial deploy
that left the dev-tier Clerk in place) · `docs/operator/runbooks/secrets-rotation.md`
(Phase 1 process landmines apply here too — never paste secrets into
chat during verification)
