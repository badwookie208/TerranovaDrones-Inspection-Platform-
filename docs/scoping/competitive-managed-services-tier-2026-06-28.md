# Competitive Move #4 — Curated pilot-network managed-services tier (2026-06-28)

**Status:** 🔨 **PHASE 2 IN PROGRESS 2026-07-10 — PR δ (pilot self-service
portal) picked up.** Building ahead of recruitment: the portal is table-stakes
to onboard pilot #2, and the dispatch email already says "Log in to accept or
decline" (a link with no destination until δ ships). **δ auth model LOCKED =
Option A** (AskUserQuestion 2026-07-10): add `pilots.clerk_user_id` + a separate
`get_current_pilot` dependency + `/pilot/*` endpoints — clean separation, pilots
never leak into org-member queries; the founder's one Clerk account maps to both
his staff `User` and his `Pilot` row. (Option B — a `pilot` UserRole + synthetic
org — rejected: bends the org model, more isolation surface.) **δ decomposed
into 3 stacked PRs** (small-bite): **δ.1 SHIPPED (#333, in CI 2026-07-10)** —
backend auth foundation (migration 0023 `pilots.clerk_user_id` nullable+unique;
`get_current_pilot` dep w/ `dev-pilot-<email>` bypass + active-only gate;
`GET /pilot/me` + `GET /pilot/requests` scoped to caller's `pilot_id`, newest-
first + `?status=` filter; isolation drift-guard entries; **security-reviewer
gate PASSED no findings**; migration round-trips on scratch PostGIS; full suite
556 green) → **δ.2 SHIPPED (#334, stacked on #333, 2026-07-10)** — backend
actions: `POST /pilot/requests/{id}/accept|decline|complete` state machine
(accept/decline from `requested`; complete from `accepted`; illegal transition
→ 409; other-pilot/unknown → 404), row-locked (`with_for_update`) so a
double-click can't double-transition; explicit **pilot audit row** per action
(`actor_type='pilot'`, `organization_id`=request's customer org so the customer
sees the pilot's response in their own audit feed, `user_id=None`); 12 action
tests + isolation drift-guard entries; **security-reviewer PASSED** (no
blockers; the flagged self-race TOCTOU was then closed by the row lock); full
suite 568 green → **δ.3 SHIPPED (#335, stacked on #334, 2026-07-10)** — frontend
`/pilots/` portal: new route group (own auth-gate layout, no customer chrome) +
`use-pilot-portal.ts` hooks + `usePilotApiClient` (rewrites the dev token
`dev-<email>`→`dev-pilot-<email>`; Clerk-mode JWT passes through). Queue page
lists the pilot's requests with status-gated Accept/Decline (from `requested`)
and Mark-complete (from `accepted`); terminal states show no actions. `/pilots`
added to the middleware protected routes. 9 Playwright tests (mocked endpoints,
mutable state so an action refetches into the new status) + tsc + eslint clean.
**ARC δ COMPLETE — pilot self-service portal shipped end-to-end (δ.1 auth +
δ.2 actions + δ.3 portal).** NOTE (deferred, non-blocking): a pilot signing in
via Clerk could trip the clerk webhook that provisions a customer `User` row —
irrelevant at N=1 (founder's one Clerk id already maps to both his staff User
and his Pilot), revisit when recruiting real pilots. Prior: ✅ **LBDs LOCKED 2026-07-08 — Phase 1 request loop
COMPLETE** (D1–D6 resolved via AskUserQuestion, see table below). Shipped:
**α.1 pilots directory + PostGIS geo-availability + seed (#310, MERGED)** ·
**α.2 org-scoped dispatch + pilot email + audit + rate-limit (#311, MERGED)** ·
**β web "Request a managed flight" on the inspection page (#312, MERGED — moved
from operator Qt to web, see β entry)** · **γ customer-facing pilot row + GET
read endpoint (#313, MERGED)**. Prior: **STATUS UPDATED 2026-06-28 POST-FOUNDER-CONTEXT
FROM "WAIT FOR 3 PILOTS" → "N=1 DAY-1 LAUNCH VIABLE."** Founder is
himself a Part 107 drone pilot with 10 years in solar field service
+ substantial industry contacts. He IS pilot #1; marketplace
launches day-one with N=1 (him) handling all dispatch requests
manually; network grows from recruiting his industry network as
he closes the first paying customers.

**Source analysis:** competitive-landscape research session 2026-06-28.

## Why this exists

The unspoken question every prospect asks before signing: **"do you
also supply the pilots, or do we need to bring our own?"**

Zeitview's wedge is their 70+ country drone pilot network — they
sell to operators who explicitly *don't want* to build an internal
drone capability. Raptor Maps + Sitemark are more "you bring the
drone team; we provide the SaaS"; Zeitview is "we bring the team
+ the SaaS." Both serve real customer needs.

TerranovaDrones today is firmly in the "bring your own pilot"
camp — by design (operator-owned data architecture) and by founder
bandwidth (no recruiting network). The risk: every prospect who
wants outsourced inspection routes to Zeitview by default; the
customer-owned-pilot prospects are a smaller addressable market.

**The asymmetric move:** TerranovaDrones doesn't need to *own* a
pilot network to *appear* to offer one. By curating a network of
3-5 vetted independent Part 107 pilots in target geographies +
exposing them through the platform intake (operator picks "managed
flight" at site setup, platform routes to nearest curated pilot,
who uses the SAME existing operator Qt app + delivers data through
the SAME existing pipeline), we close the "do you supply pilots?"
objection without:
- Hiring W2 drone employees
- Building 70-country logistics
- Maintaining drone equipment fleet
- Carrying inspection insurance directly (each independent pilot
  carries their own per Part 107)

The platform becomes a **marketplace** rather than a service
provider. Revenue model is a markup on the pilot's per-flight fee
+ the standard SaaS subscription. Pilot is a 1099 contractor with
revenue-share, not an employee.

Compared to Zeitview: a fraction of the operational cost, slower
geographic ramp, but real positioning parity for the customer ask.

## Load-bearing decisions — ✅ LOCKED 2026-07-08 (AskUserQuestion)

| # | Decision | **Chosen** | Rationale |
|---|---|---|---|
| D1 | Revenue model | **(a) Revenue-share markup 15–25%** | Standard marketplace; scales with volume; schema stores `pilot_fee` + `platform_markup_pct`. Moot at N=1 (founder keeps all) but modeled for Phase 2. |
| D2 | Quality bar for "vetted" | **(b) Part 107 + thermal-IR (ITC L1/L2) + insurance** | Defensible quality claim without an impossibly narrow funnel; fits founder's 10-yr solar/thermal background as pilot #1. Substation is a separate track (Q3). |
| D3 | Geographic launch | **(a) Founder's home region only (Phase 1)** | Small, controllable; copy = "expanding nationally as the network grows." |
| D4 | Onboarding / vetting | **(a) Founder-vetted** | Founder is the only pilot at N=1; personal review. Platform-intake vetting is a Phase-2/PR δ concern. |
| D5 | Customer presentation | **(a) "BYO pilot OR pick from our network"** | Transparent (fits operator-owned-data ethos); managed flight is an equal, visible intake option; lets us pivot if the marketplace underperforms. |
| D6 | Pilot identity disclosure | **(a) Name + photo + credentials visible** | Customer sees who's flying their site — trust + differentiation vs a faceless service; leans on founder's credentials as pilot #1. |

## PR decomposition

**PR α — pilot directory + intake routing** (~300 LOC):
- New `pilots` table in the SaaS backend (Alembic migration)
- Schema: `id, name, email, credential_level, certifications,
  service_radius_km, home_lat, home_lng, accepts_substation, status`
- New `GET /api/v1/pilots/available?site_lat=&site_lng=` endpoint
  returning pilots within service-radius of the site (PostGIS distance
  query — reuses the geometry infrastructure from #161)
- New `POST /api/v1/inspections/<id>/request-managed-flight` endpoint
  that creates a "pilot dispatch request" record + emails the
  matched pilot
- Multi-tenant isolation pattern from #159 applies (pilot records
  are platform-scoped, not org-scoped; dispatch requests are
  org-scoped)
- Rate-limited (Tier-S3 pattern) since this is a write endpoint
- 18-25 backend tests

**PR β — web frontend: "Request a managed flight" on the inspection
detail page** (~200 LOC) — **SURFACE CHANGED 2026-07-08 from operator Qt
GUI → web frontend.** Why: the operator Qt app is local-first and has NO
SaaS backend client / Clerk auth / backend-inspection awareness, so the
memo's original "operator GUI calls the API" plan would require building
a whole SaaS HTTP+auth layer into the operator app (big, on the flaky Qt
shard, arguably wrong persona — the operator flies, the customer/admin
schedules). The web frontend already carries Clerk auth + the API client
+ the inspection detail page (where PR γ's pilot row also lands) and the
endpoint I built is admin-role + org-scoped + Clerk-authed — inherently a
web consumer. Decided via AskUserQuestion.
- "Request a managed flight" action on the web inspection detail page
- Pilot-picker dialog: `GET /pilots/available` (site centroid) showing
  name / credentials / distance (matches D2 + D6), then
  `POST /inspections/{id}/managed-flight-request`
- Admin-only affordance (mirrors the backend `require_role("admin")`)
- Playwright tests (mock the two endpoints)

**PR γ — Customer-facing pilot visibility** (~150 LOC):
- Inspection detail page gains a "Pilot" row (matches D6 choice) +
  the pilot's credential summary
- 5-7 Playwright tests

**PR δ — Pilot self-service portal** — ⏸ **HELD (founder decision
2026-07-08)**: zero value at N=1 (founder is the only pilot + routes
requests by email); revisit once the network exceeds ~5 pilots.
- New `/pilots/` route group (separate from `/(app)/` customer +
  `/field/` field-tech)
- Pilots log in + see assigned dispatch requests, accept/decline,
  mark complete
- Avoids the founder being the manual dispatch router after the
  network grows past 5 pilots
- 15-20 Playwright tests + 8-10 backend tests
- **OPEN LOAD-BEARING DECISION when picked up — pilot auth model:**
  pilots are platform-scoped (no `organization_id`) so they CAN'T use
  the existing `get_current_user` (which requires an org). Two paths:
  (A, recommended) add `clerk_user_id` to the `pilots` table + a
  `get_current_pilot` dependency + `/pilot/*` endpoints — clean
  separation; (B) add a `pilot` `UserRole` + a synthetic platform org
  + User↔Pilot link — reuses auth but bends the org model (pilots leak
  into org-member queries). Decide via AskUserQuestion before building.

**Total arc: ~1050 LOC across 4 PRs**, each (except δ) in
[[feedback-small-bite-prs]] sweet spot. PR α + β can ship before
the network is fully recruited (manual founder routing in the
interim); PR γ once first customer engagement happens; PR δ once
network grows beyond 5 pilots.

## Strategic-direction alignment

- **Priority 1 (solar + substation):** D2 affects whether substation
  pilots are a separate vetting track (NERC CIP CIP-014 facility
  awareness + escort requirements differ for substation)
- **Priority 2 (operator UX bar):** indirect — PR β extends the
  GUI's role from "drive the inspection" to "schedule the inspection
  team"
- **Priority 3 (robust backend):** direct — new endpoints follow
  the established multi-tenant + audit + rate-limit patterns; new
  Clerk role `pilot` extends the role-gate pattern from #176

## Dependencies + blockers (UPDATED 2026-06-28 post-founder-context)

- ~~**≥3 vetted pilots recruited** before launching the surface~~ —
  SUPERSEDED. Founder is pilot #1; N=1 day-1 launch viable. The
  marketplace can present as "Currently serving \[founder's home
  region]; expanding nationally as our pilot network grows." Honest
  framing, no empty-marketplace risk.
- **Insurance + liability framework** for the platform's role as a
  marketplace — still required, but **Phase 1 (N=1) operates under
  founder's existing Part 107 commercial drone insurance**. Phase 2
  (recruiting pilots beyond #1) is when the marketplace-liability
  framework needs to land. Buys 3-6 months of runway to get the legal
  + insurance broker conversations right.
- **1099 contractor agreements** drafted — Phase 2 work; not Phase 1.
- **Tax + W-9 collection workflow** — Phase 2 work; not Phase 1.

## Phased rollout (founder-context addition)

**Phase 1 — N=1, founder is the pilot** (day-one launch viable):
- PR α (pilot directory + intake routing) ships with the `pilots`
  table seeded with founder as the only row
- PR β (operator GUI: "Use platform pilot" option) ships fully
  functional — operator picks "Request platform pilot," request
  routes to founder
- Founder accepts/declines via email (no portal needed yet)
- No marketplace-liability framework needed; founder's existing
  Part 107 insurance covers
- No 1099/W-9 workflow needed; founder is sole proprietor
- Customer-facing copy: "Currently serving \[home region]; pilot
  network expanding nationally as we onboard partners"
- **Effort: PR α + β only, ~500 LOC** (PR γ + δ deferred to Phase 2)

**Phase 2 — recruit pilots from founder's industry network** (3-6
months after Phase 1):
- Founder uses his 10-year network to recruit 2-5 vetted pilots in
  target geographies (likely top-5 US solar markets: TX, CA, AZ,
  NC, FL)
- Marketplace-liability framework + 1099 contracts + insurance
  broker engagement lands here
- PR γ (customer-facing pilot visibility) ships once N≥3 pilots
- PR δ (pilot self-service portal) ships once N≥5 pilots
- **Effort: PR γ + δ, ~550 LOC + business/legal work**

**Phase 3 — scale to regional coverage** (12+ months):
- Marketplace mechanics from PR δ enable founder to step back from
  dispatch
- Quality / rating system (Q1 from open questions) ships if N≥10
- Geographic gaps closed by targeted recruitment

## Open questions to resolve mid-arc

- Q1: Pilot rating / review system? Customer rates the pilot
  post-inspection; pilot can see their rating in the portal. Useful
  for quality control but adds scope. Recommend defer to PR δ.
- Q2: Pilot insurance verification — manual founder check OR
  integrated with an insurtech API (e.g., Skyward, Drone Insurance
  HQ)? Recommend manual for first 5 pilots; integrate when
  marketplace exceeds 10.
- Q3: Cross-vertical pilot capability — can a solar-credentialed
  pilot also do substation inspections, or are those separate
  vetting tracks? Recommend separate tracks (D2 carries through);
  substation flights require NERC CIP CIP-014 facility awareness.

## Effort estimate

- **Code:** ~1050 LOC across 4 PRs (~1-2 weeks if pilots are ready)
- **Owner-driven:** weeks-to-quarter for pilot recruitment + legal +
  insurance framework
- **Sequencing:** PR α + β can ship in parallel with pilot
  recruitment (the manual-routing fallback covers the network gap);
  PR γ + δ as the network matures

## Cross-references

- Zeitview pilot network reference:
  https://www.zeitview.com/
- `docs/scoping/strategic-direction-2026-06-23.md` (priority 1
  vertical focus that D2's substation-track decision serves)
- `terranova/backend/app/services/sites.py` (PostGIS distance pattern
  PR α reuses for pilot-to-site matching)
- `terranova/backend/app/middleware/audit.py` (new
  `inspection.managed_flight_requested` event family)
- `terranova/frontend/src/hooks/use-current-user.ts` (PR δ extends
  the role gate with a new `pilot` role)
- ADR-0007 / NERC CIP CIP-014 (substation-specific pilot vetting
  rationale for Q3)
- Sibling memos: competitive-substation-positioning-2026-06-28.md,
  competitive-pricing-transparency-2026-06-28.md,
  competitive-el-inspection-arc-2026-06-28.md
