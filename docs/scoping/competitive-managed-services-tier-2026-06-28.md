# Competitive Move #4 — Curated pilot-network managed-services tier (2026-06-28)

**Status:** SCOPED, ready when owner has 3+ vetted pilots recruited.
Code work is small; business work (pilot recruiting, vetting,
revenue-share contracts) is the bulk and is owner-driven.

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

## Load-bearing decisions (AskUserQuestion before code)

| # | Decision | Options |
|---|---|---|
| D1 | Revenue model | (a) Revenue-share on pilot fee (e.g., platform takes 15-25% markup); (b) flat referral fee per intro (e.g., $200/lead); (c) marketplace listing fee (pilot pays $X/mo to be visible); (d) hybrid |
| D2 | Quality bar for "vetted" status | (a) Part 107 + insurance floor (e.g., $1M liability) only — broad funnel; (b) Part 107 + thermal-IR-specific training (ITC Level I or II) + insurance — narrower, higher quality; (c) full ITC Level II + 50+ documented solar inspections — narrowest, most defensible quality claim |
| D3 | Geographic launch sequence | (a) Phase 1 = founder's home region only (small, controllable); (b) Phase 1 = top-5 US solar markets (TX/CA/AZ/NC/FL); (c) Phase 1 = "wherever the first 3 vetted pilots happen to be located" — let the network shape come from supply |
| D4 | Onboarding / vetting workflow | (a) Founder-vetted (founder personally interviews + reviews credentials); (b) Platform-vetted (intake form + automated background check + reference check); (c) Hybrid (platform intake + founder final approval) |
| D5 | Customer presentation | (a) "Bring your own pilot OR pick from our network" (transparent, lets us pivot if marketplace under-performs); (b) "Managed flight service available" (opaque, hides the marketplace mechanic from the customer); (c) Two-tier offering (BYO is the default; managed is a paid upgrade) |
| D6 | Pilot identity disclosure to the customer | (a) Pilot name + photo + credentials visible to the customer in the platform; (b) Anonymous ("certified pilot dispatched"); (c) Customer-choice (some customers want a relationship; some want a service) |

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

**PR β — operator GUI: "Use platform pilot" intake option** (~200 LOC):
- New radio control on the AcquisitionPanel: "Self-pilot" (default)
  / "Request platform pilot"
- "Request platform pilot" branches to a pilot-picker dialog showing
  available pilots in range with name / credentials / service-area
  (matches D2 + D6 choices)
- New audit event: `inspection.managed_flight_requested`
- 12-15 Qt tests

**PR γ — Customer-facing pilot visibility** (~150 LOC):
- Inspection detail page gains a "Pilot" row (matches D6 choice) +
  the pilot's credential summary
- 5-7 Playwright tests

**PR δ — Pilot self-service portal** (~400 LOC, can defer):
- New `/pilots/` route group (separate from `/(app)/` customer +
  `/field/` field-tech)
- Pilots log in (Clerk role: `pilot`) + see assigned dispatch
  requests, accept/decline, mark complete
- Avoids the founder being the manual dispatch router after the
  network grows past 5 pilots
- 15-20 Playwright tests + 8-10 backend tests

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

## Dependencies + blockers

- **≥3 vetted pilots recruited** before launching the surface
  (avoid empty-marketplace bad-first-impression)
- **Insurance + liability framework** for the platform's role as a
  marketplace (legal review — this is the highest-friction non-code
  item; recommend consulting an insurance broker familiar with
  drone-services marketplaces before signing the first pilot)
- **1099 contractor agreements** drafted (template; reusable across
  pilots)
- **Tax + W-9 collection workflow** (de minimis until pilots earn
  >$600/yr via the platform; defer until then)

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
