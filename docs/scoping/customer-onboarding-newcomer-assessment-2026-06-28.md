# Customer-onboarding newcomer assessment — 2026-06-28

**Persona**: solar PV asset manager at a 50-200 MW operator. Knows PV
ops (inverters, strings, IEC TS 62446-3, IEA PVPS T13 anomaly classes),
knows their portfolio's annual generation numbers cold, knows what a
"truck roll" costs. Does **not** know terminals, git, Python,
`python -m tnv`, Clerk, what "stewardship mode" means, what the
operator company looks like internally. Arrived via a referral from
the founder or a sales conversation; clicked a link to
`https://terranova-frontend.onrender.com` and is now sitting in front
of the URL with their portfolio's PowerPoint open in the next tab.

**Lens applied**: strategic-direction priority 2 (fresh-hire UX bar
extended to the customer surface) + priority 3 (robust backend — but
also robust customer-facing posture: no dev-tier auth, no leaked
OpenAPI, no fictitious URLs, no false-reassurance copy).

**Surface coverage**: this is the **first** newcomer assessment of
the customer SaaS surface run against the LIVE prod URLs. Prior
customer-frontend cycles (#148 / #149 / #156) ran against `npm run dev`
locally with mocked APIs; this cycle adds (a) actual Render-hosted
build inspection, (b) the operational layer (env vars, custom domain,
Clerk tier) that local dev can't surface, and (c) the post-deploy
attack surface (publicly-accessible backend endpoints).

**Approach**: cold walkthrough as the persona above. Hit the bare
URL with no cookies, watch what loads. Then `curl` the SSR'd HTML to
see what a screen reader / link preview / slow-network user would
get. Then code-read the authed surfaces (dashboard, /audit, /help,
/field/sites) and check whether the established #156 NODE_ENV-gating
pattern was actually applied uniformly. Then sweep the prod backend
for what's exposed unauthenticated.

---

## Findings, ranked

### Sev 1 — blocks customer trust on first impression

**S1.1 — Production frontend is running against a `pk_test_` Clerk
instance.** Hard signal from the prod SSR'd HTML:

```
data-clerk-publishable-key="pk_test_ZXF1aXBwZWQtd2FzcC0yMi5jbGVyay5hY2NvdW50cy5kZXYk"
```

The base64 segment decodes to `equipped-wasp-22.clerk.accounts.dev`
— that's the Clerk dev/test app subdomain, not a production Clerk
instance. Real customers signing up on the live frontend right now
are landing in Clerk's test tier. Consequences:

- Dev-tier email branding (`@equipped-wasp-22.clerk.accounts.dev` in
  verification emails reaches the customer's inbox; looks like a
  phishing domain to security-conscious asset managers).
- Dev-tier signing keys + rate limits + no SLA.
- The `.clerk.accounts.dev` subdomain may appear in OAuth consent
  screens, password-reset URLs, magic-link URLs.
- Clerk dev tier caps users at 100 (or similar — verify in Clerk
  dashboard) and may rate-limit signup attempts under load.

Likely caused by Phase 6 custom-domain deferral during the
2026-06-26 deploy (Clerk prod requires a custom domain — the
`onrender.com` subdomain isn't accepted for `pk_live_`). So this is
a downstream consequence of a *known* deferred decision, not a
missed step — but the customer-facing impact may not have been
fully internalized when the deferral was accepted.

Impact: **blocks first-customer signup as a viable real-customer
flow**. A serious asset manager at a real operator will not sign up
through a `.clerk.accounts.dev` flow. Even if they push through, the
emails-from-clerk-test will get marked as phishing by their corp
mail filter.

Fix scope: needs an AskUserQuestion on direction —
(a) accept the constraint and don't ship to a real customer until
the custom domain is provisioned + Clerk prod tier is set up;
(b) procure the custom domain THIS WEEK and re-do the Clerk
publishable key swap (estimated half-day owner-driven work);
(c) launch a "private preview" to a controlled customer set who's
been pre-briefed about the test-tier auth. Whichever path: the
project-state memo should reflect the choice and the deferred-
custom-domain risk should be elevated from "deferred by owner
choice" to "blocks first paid signup."

**S1.2 — Bare URL (`/`) has zero product context.** SSR'd response
to `https://terranova-frontend.onrender.com/` is `<p>Loading…</p>`
inside a Next.js SPA shell. The page redirects client-side based
on signed-in state — signed-out users land on `/sign-in`. There
is NO landing page, NO "what is Terranova," NO product description,
NO pricing, NO sample report, NO logo above the fold.

A real customer arriving via a referral link sees:
1. Browser tab title: "Terranova" (good)
2. Below the fold: blank background, "Loading…" gray text (bad)
3. ~300ms later: blank Clerk widget with email/password fields
4. Conclusion: "Was this the right link? Am I supposed to know what
   this is?"

This is the same anti-pattern as the operator README being CLI-only
(closed at #207's S2.1) — except for the customer surface. The
customer's first 1500ms decides whether they trust the platform
enough to type their work email into a signup form.

Strategic-direction priority 2 explicitly extends the fresh-hire UX
bar to the customer-facing frontend. A landing page is the entry-
point equivalent of the README rewrite from #207.

Fix scope: medium. Build a marketing landing page at `/` for
unauthenticated visitors (signed-in users redirect to /dashboard as
today). Minimal scope: hero (logo + 1-sentence positioning +
"sign in" / "sign up" buttons), 3-tile feature row (drone-based
thermal IR inspection / financial-impact ranking / DSO-grade
reporting), founder photo + 1-paragraph "why we built this" + book-
a-call CTA, footer with status / docs / contact email. ~250-400 LOC
new component file + 1 line change to `app/page.tsx`. AskUserQuestion
on copy direction (positioning statement + which features to lead
with) before any code.

**S1.3 — Dashboard zero-state is a false-reassurance trap.** Hard
issue in `terranova/frontend/src/components/dashboard/needs-attention.tsx:180`
(`EmptyAllClean` function): when the portfolio API returns
`needs_attention: []` (which it WILL for a brand-new account with
zero sites and zero inspections), the panel renders:

> ✓ All sites in good condition.
> No open defects with measurable financial impact. Browse all sites
> for last-inspection dates.

Coupled with the KPI row showing four zeros (Sites monitored: 0,
Annual loss exposure: $0.00, Open critical defects: 0, Inspections
(30d): 0), a brand-new customer sees a polished green-check screen
that says everything is fine. **It's not — they just don't have any
sites set up yet.**

This is the precise anti-pattern that #156's NODE_ENV-gating closed
for `/sites`, `/inspections`, and `/reports` — but the dashboard
component was missed by that sweep because it has its OWN empty-
state branch (`EmptyAllClean`) that assumes "empty = healthy."

The fix needs a third state: `items.length === 0 && data.total_sites === 0`
→ "Zero-state customer" (your inspection coordinator hasn't onboarded
your portfolio yet); separate from the existing `items.length === 0 &&
data.total_sites > 0` → "Empty-because-all-clean" (genuine all-clear
state for a real customer with no current open defects).

Impact: first-impression confusion at exactly the worst moment.
Customer either (a) thinks the platform is showing their old
account's last-known state, (b) thinks the inspections finished and
showed zero issues (a great outcome they didn't know they were
getting), or (c) closes the tab assuming the platform is empty
and forgets to follow up. None of those are the actual situation.

Fix scope: small. Add a `total_sites === 0` branch in
`NeedsAttentionPanel` that renders a "Welcome — your inspection
coordinator hasn't onboarded sites for your account yet" panel +
links to /help. Same NODE_ENV-gating pattern as `InspectionsEmptyState`.
Mirror the KpiRow with a "Setup in progress" overlay or compact
banner when `total_sites === 0`. ~80 LOC + 2 Playwright tests.

### Sev 2 — real friction, doesn't block but bleeds wrong-audience signals

**S2.1 — `/sign-in` + `/sign-up` are bare Clerk widgets with no
Terranova chrome.** Both pages just center a Clerk component in a
blank background. No logo, no product name above the form, no
tagline, no "back to landing page" link, no trust signal (privacy
policy / terms link / "your data is X").

A serious enterprise customer typing their corp email into a form
that has zero brand markings hesitates. The Clerk widget itself
shows the product name and logo if you configure them in the Clerk
dashboard — but that's tied to the Clerk instance, which (per
S1.1) is currently the test tier. Even after S1.1 is fixed, the
surrounding page should carry the brand.

Fix scope: small. Wrap both pages in a shared `AuthLayout` that
renders Terranova logo + 1-sentence tagline + privacy/terms links
+ "← back to home" link above the Clerk widget. ~60 LOC. Best
shipped *with* the S1.2 landing-page work since they share the
brand-chrome components.

**S2.2 — Backend `/docs` (Swagger UI) and `/openapi.json` are
publicly accessible on prod.** Direct fetch:

```
$ curl https://terranova-backend-bbqs.onrender.com/openapi.json
{... 27 paths exposed ...}
```

All 27 `/api/v1/*` paths are enumerable to any anonymous visitor,
including high-value endpoints (`/api/v1/audit-log`,
`/api/v1/users/me`, `/api/v1/organizations/{id}`, the Clerk
webhook URL). The data behind them is auth-gated, so this is not
a data leak — but it is a **recon vector** for any attacker
probing the surface. A typical SaaS practice is to disable FastAPI's
auto-generated docs in production or gate them behind a basic-auth
layer / internal-only path.

Also exposes implementation details (FastAPI is the framework,
SQLAlchemy field names, Pydantic schema shapes) that a hardened
prod surface usually doesn't volunteer.

Fix scope: small. In `app/main.py`, set `docs_url=None,
redoc_url=None, openapi_url=None` when `settings.env == "production"`.
Provide an override env var `EXPOSE_OPENAPI_DOCS=true` for staging
+ for the internal-integrator workflow. ~10 LOC + 2 tests
(prod-disabled + override-enabled). Backend-shard CI from #162
catches regressions.

**S2.3 — Help-page default URLs point to fictitious GitHub +
status domains.** `terranova/frontend/src/app/(app)/help/page.tsx`:

- `DOCS_LINK` default: `https://github.com/terranova/terranova-inspection-platform/tree/main/docs` — the real repo is at `https://github.com/badwookie208/TerranovaDrones-Inspection-Platform-` (per [[reference-terranova-platform]]).
- `STATUS_LINK` default: `https://status.terranova.dev` — that domain doesn't exist yet (no custom domain procured per S1.1 family).
- `CAL_LINK` default: `https://cal.com/terranova/feedback` — needs verification this Cal.com handle exists; if not, customers click → 404.

`render.yaml` lines 156-161 mark all three as `sync: false` (manually
set per environment). I can't tell from code alone whether the owner
set them during the deploy — but if they DIDN'T, customers clicking
Help → Documentation get a 404 and assume the platform is broken /
abandoned.

Also: the default GitHub URL points the customer at the **public
source repo**. For a SaaS customer, sending them to GitHub to read
ingestion-CLI docs is wrong audience. The doc target should be a
customer-facing docs site (Mintlify, Docusaurus, even a docs/
folder on Notion).

Fix scope: small. Step 1 (today): verify what's set in Render
dashboard for the 3 env vars — if blank, set them OR remove the
defaults and have the cards omit gracefully when unset. Step 2
(separate small arc): scope a customer-facing docs site.

**S2.4 — Help-page "Documentation" copy leaks dev-speak.** Card
description: *"Architecture, ingestion CLI, correlation rules, and
the inspection report template are all in the repo's /docs folder."*
A customer doesn't know what "ingestion CLI" or "correlation rules"
mean — those are operator-internal vocabulary. A customer wants to
read about: "how to read your portfolio dashboard," "what each KPI
means," "what the severity-1-through-5 defect classes are," "how to
contact your inspection coordinator."

Fix scope: tiny. Rewrite the card description for customer
vocabulary. ~20 LOC. Best paired with S2.3.

### Sev 3 — polish; doesn't block but dings professionalism

**S3.1 — No favicon.** `curl /favicon.ico` returns 404. Browser
tabs show a generic browser-default icon. Tiny but persistent.
Fix scope: add `terranova/frontend/public/favicon.ico` (and
referenced sizes in `<head>` via Next.js metadata API).
~5 min including an actual icon file from assets/terranova.ico
(present in repo root per `git status`).

**S3.2 — No `/robots.txt`.** `curl /robots.txt` 404s into the
SPA's _not-found page. No `User-agent: * / Disallow:` declaration.
Google could theoretically crawl the SPA root (currently shows
nothing useful since it's just a loading state). After S1.2 ships
a landing page, the lack of robots.txt becomes a SEO miss —
should at minimum `Disallow: /api/`, `/dashboard/`, `/audit/`,
`/sites/`, `/inspections/`, `/reports/` (all auth-gated; no value
in indexing) while letting the landing page get indexed.
Fix scope: `app/robots.ts` per Next.js docs. ~20 LOC.

**S3.3 — 404 page is bare Next.js default.** Hitting any
unknown URL (e.g. `/nonexistent-path`) shows the black-on-white
generic "404. This page could not be found." with no Terranova
branding, no navigation back, no "did you mean: /dashboard"
suggestion. Customer who bookmarks an old URL has no recovery
path.
Fix scope: small. Add `terranova/frontend/src/app/not-found.tsx`
with PageShell + "Page not found" header + buttons to /dashboard
+ /help. ~50 LOC.

**S3.4 — Dashboard "Recent activity" empty state copy is too
terse.** `recent-activity.tsx:49`: `<p>No recent activity.</p>` —
no NODE_ENV gating, no zero-state branch for brand-new accounts.
Lower-severity than S1.3 because the copy isn't actively
misleading (the panel doesn't pretend the absence is *good*), but
it's the same overall gap. Could be folded into the same fix as
S1.3 since both live in `components/dashboard/`.

---

## What this assessment doesn't cover

- **Actual signup flow on prod**: didn't create a real Clerk test
  account because (a) the prod is running on `pk_test_` so the
  signup would land in a test-tier instance that the owner
  is presumably about to abandon when the custom domain ships,
  and (b) creating real accounts on someone else's deploy without
  explicit instruction crosses an action boundary. The signup-
  flow specifics (form validation, error messages, post-signup
  redirect, welcome email content) would need either owner-driven
  walkthrough or a Playwright probe against a staging env.
- **Authenticated dashboard / sites / inspections / reports
  rendering with real data**: same auth gate; code-read only.
- **Mobile viewport** of the customer surface: not exercised. The
  field-tablet flow at `/field/sites/[siteId]` is built for mobile
  but is outside the asset-manager persona.
- **PDF report rendering on prod**: WeasyPrint behaviour on Render's
  Docker image is plausibly different from local. Not exercised.
- **First-customer onboarding-coordinator UX**: there's no in-app
  flow that gates / explains "your sites will be onboarded by your
  inspection coordinator." The phrase appears in 3 empty-state
  copies but no flow surfaces *who* the coordinator is, how to
  contact them, when to expect first inspection. This is bigger
  than a polish PR — it's a scoped arc on first-customer onboarding.

## Recommendation

**Three-PR bundle**, in priority order:

**PR 1 — Customer landing page + brand chrome on auth pages**
(S1.2 + S2.1). New `app/(marketing)/page.tsx` (or new route-group)
+ shared `AuthLayout` wrapping `/sign-in` and `/sign-up`. Requires
upfront AskUserQuestion on positioning copy + which features to
lead with. ~300-400 LOC + Playwright tests for landing-page CTAs.
Fits [[feedback-small-bite-prs]] sweet spot.

**PR 2 — Dashboard zero-state + recent-activity polish + help-
page customer copy** (S1.3 + S2.4 + S3.4). All in
`terranova/frontend/src/components/dashboard/` + the help-page
documentation card. Extends the established #156 NODE_ENV-gating
pattern to the previously-missed dashboard panel. ~120 LOC + 3-4
Playwright tests.

**PR 3 — Backend `/docs` gating + favicon + robots.txt + 404
page** (S2.2 + S3.1 + S3.2 + S3.3). Mixed front + back. ~150 LOC
+ 2-3 tests. Splittable into a frontend-only and backend-only
PR if either CI shard backs up.

**Out of scope for these polish PRs, escalated to project-state:**

- **S1.1 (`pk_test_` in prod)** — operational, not code. Needs
  owner-driven AskUserQuestion on custom-domain timing + which
  early-customer launch strategy to pick (defer-pilot vs procure-
  domain-this-week vs accept-test-tier-for-private-preview). The
  outcome should be reflected in the project-state memo's "Live
  prod URLs" section + a follow-up runbook entry under
  `docs/operator/runbooks/clerk-prod-cutover.md` once the cutover
  approach is decided.
- **S2.3 (help-page env vars)** — operational verify-then-fix; if
  Render env vars are set, only the in-code defaults need to
  change (small PR bundlable with PR 2). If they're not set,
  separate operator action item.
- **First-customer onboarding-coordinator flow** — separate arc;
  needs scoping memo of its own. Promoted as the highest-value
  net-new arc candidate once the polish PRs are in.

**The biggest reframe from this assessment**: prior customer-frontend
cycles (#148/#149/#156) all ran against local dev with mocked APIs.
That paradigm CAN'T surface the operational layer — the Clerk tier,
the env-var gaps, the publicly-accessible backend docs, the
fictitious default URLs, the test-vs-prod auth posture. Running
against the LIVE prod URLs found 3 items that local dev could
never surface (S1.1, S2.2, S2.3). The pattern to internalize:
**post-deploy assessments need to hit the actual prod URL, not
just `npm run dev`**. Future post-deploy cycles should make this
explicit.
