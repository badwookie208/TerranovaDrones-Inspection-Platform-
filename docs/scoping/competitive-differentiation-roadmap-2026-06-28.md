# Competitive Differentiation Roadmap — 2026-06-28

**Status:** SCOPED across 4 sibling memos. Entry-point index for the
competitive analysis run 2026-06-28 + the 4 moves it surfaced.

## Why this exists

Competitive landscape research session 2026-06-28 surveyed 5 direct
competitors in the solar PV drone thermal inspection space: Raptor
Maps, Sitemark, Zeitview (Heliolytics merge), DroneDeploy, Skycatch.
Identified TerranovaDrones's structural strengths (operator-side
GUI, operator-owned data, substation as 1st-class vertical, audit
+ multi-tenant by default, founder-direct support) and gaps (no
customer base, no proven scale, thermal-only, no pilot network, no
SOC2).

The 4 sibling memos scope ranked moves to close the gaps while
amplifying the strengths.

## The 6 moves (status UPDATED 2026-06-28 post-founder-context + Move #5 scoped + Move #6 deferred)

| # | Memo | Effort | Trigger | Strategic priorities |
|---|---|---|---|---|
| 1 | [Substation-first + operator-owned-data positioning](competitive-substation-positioning-2026-06-28.md) | **Small** (~150 LOC bundled with PR 1 of polish bundle) | Clerk-prod cutover lands → landing page exists to amplify positioning. **Founder bio is a 3rd structural moat** (10-year solar tech founder; competitors structurally can't match) | 1, 2, 3 |
| 2 | [Public flat-fee pricing + free-first-flight offer](competitive-pricing-transparency-2026-06-28.md) | **Medium** (~500 LOC / 3 PRs) | Clerk-prod cutover lands + owner decides pricing numbers. **Free-first-flight cost dropped** (founder flies it himself); qualification gate relaxed accordingly | 1, 2 |
| 3 | [Electroluminescence (EL) drone inspection arc](competitive-el-inspection-arc-2026-06-28.md) | **Large** (~1700 LOC / 5 PRs + hardware) — **Phase 1 handheld-EL trial ahead of full drone-payload integration** | **STATUS UPDATED: HELD → ACTIVE**. Founder confirms EL is real + customers in his network ask about it. Target on-platform within 12 months (Q2 2027). Hardware-partner conversations + blackbody-rig procurement on critical path NOW | 1 |
| 4 | [Curated pilot-network managed-services tier](competitive-managed-services-tier-2026-06-28.md) | **Medium** (~1050 LOC / 4 PRs + business work) — **Phase 1 launches with N=1** (founder is pilot #1) | **STATUS UPDATED: BLOCKED → READY**. Founder is Part 107 himself; PR α + β can ship day-one with founder as sole pilot. Phase 2 (recruit from his network) starts 3-6 months in | 1, 2, 3 |
| 5 | [Construction + commissioning lifecycle extension](competitive-construction-commissioning-extension-2026-06-28.md) | **Medium-Large** (~1700 LOC / 4 PRs across 2 phases) — **Phase 1 (commissioning thermal acceptance) ready post-cutover**; Phase 2 (construction monitoring) gated on validation | **PROMOTED FROM CANDIDATE → SCOPED** 2026-06-28 (founder direct experience across all 3 lifecycle stages). Extends customer LTV year-1 → year-30; captures EPC contractor channel; founder-bio leverage extends naturally | 1, 2, 3 |
| 6 | [Wind turbine vertical extension](competitive-wind-vertical-extension-2026-06-28.md) | N/A — **DEFERRED to Year-2** | 4 trigger conditions documented; near-term rejected (founder-bio doesn't extend, new detector family needed, established wind incumbent SkySpecs/Aero) | n/a |

## Suggested execution order (REVISED 2026-06-28 post-founder-context)

Pinned to readiness rather than priority. **Major change vs initial
scoping**: Move #3 (EL) is no longer held; Move #4's gate collapses
to N=1 day-1 launch. Net effect: all 4 moves are concurrent-eligible
once the cutover lands.

1. **Move #1** ships first — bundles into PR 1 (landing page) of the
   polish bundle, blocked only by Clerk-prod cutover. Net-new code
   is small; positioning lift is large. **Founder bio anchors the
   landing-page hero** (D5/D6 from the substation-positioning memo).

2. **Move #2** ships second — pairs naturally with Move #1's
   landing page. Owner-driven pricing decisions can be made async
   during cutover wait. **Free-first-flight offer is cheaper to honor
   than scoped** (founder flies it). Move #5's D5 commissioning pricing
   integration bundles here.

3. **Move #4 Phase 1** (N=1) ships in **parallel with Move #2** — no
   recruiting blocker; founder is pilot #1. ~500 LOC for PR α + β;
   Phase 2 (recruit) is a 3-6-month follow-on.

4. **Move #5 Phase 1** (commissioning thermal acceptance) ships in
   **parallel with Move #4** — reuses 80% of existing thermal pipeline
   + new IEC TS 62446-2 acceptance report template + customer-frontend
   stage filter. ~1000 LOC / 3 PRs. Phase 2 (construction monitoring)
   gated on ≥5 paid commissioning customers OR first EPC contractor
   deal.

5. **Move #3 Phase 1** (handheld EL) starts **in parallel with the
   above** — hardware procurement (~$5-15K handheld imager) + first
   dataset capture at a tolerant trial site from founder's network.
   Phase 2 (drone-payload integration) follows handheld validation.
   **Move #5 Phase 1 Q4 question**: should commissioning workflow
   integrate EL capture from day 1, or follow EL Move #3 separately?
   Recommend thermal-only commissioning Phase 1; EL integration as
   Move #3 closeout milestone.

6. **Move #6 (wind)** — held until trigger fires; not in execution
   queue.

## What changed from initial scoping (2026-06-28 same-day)

Initial scoping (pre-founder-context):
- Assumed software-founder-pivoting-into-solar background; competitor-
  parity positioning
- Move #3 held with 5 trigger conditions ("wait 12-18 months for
  signal")
- Move #4 blocked on ≥3 vetted pilots
- Sequential 1 → 2 → 4 → 3-reactively

Post-founder-context (after the founder shared his 10-year solar
field-service-tech + Part 107 pilot + industry-network background):
- Founder bio added as a 3rd structural moat in Move #1
- Free-first-flight in Move #2 made materially cheaper to honor →
  qualification gate relaxed
- Move #3 collapsed from HELD → ACTIVE 12-month arc; handheld-EL
  Phase 1 added as a fast-validation path
- Move #4 collapsed from BLOCKED → READY; N=1 day-1 launch viable
- Execution order shifted from sequential to concurrent-eligible
- Construction/commissioning REVISITED as anti-priority (see below)

## Anti-priorities (deliberately NOT scoping)

These came up in the analysis but were rejected:

- **Ground-robot integration** (DroneDeploy + Raptor Maps Sentry):
  hardware scope dwarfs the differentiation lift; doesn't address
  any customer signal we have today
- ~~**Construction/commissioning stage support** (Sitemark): pulls
  TerranovaDrones away from O&M-focus + strategic priority 1's
  solar+substation lens~~ **PROMOTED to scoped Move #5 on 2026-06-28**
  at [`competitive-construction-commissioning-extension-2026-06-28.md`](competitive-construction-commissioning-extension-2026-06-28.md).
  Founder direct experience across all 3 lifecycle stages (construction,
  commissioning, O&M) makes the original "scope creep" framing wrong.
  Phase 1 (commissioning thermal acceptance) reuses 80% of existing
  thermal pipeline + new IEC TS 62446-2 report template. Phase 2
  (construction RGB progress monitoring) gated on Phase 1 validation
  (≥5 paid commissioning customers OR first EPC contractor deal).
  In-scope: solar+substation only across all 3 stages. Out-of-scope:
  BIM integration, schedule management, financial gates, general-
  purpose progress monitoring.
- **Wind-turbine inspection vertical extension** — surfaced by founder
  question during this PR's review. **Candidate Move #6, deferred to
  Year-2 strategic review** with 4 trigger conditions documented at
  [`competitive-wind-vertical-extension-2026-06-28.md`](competitive-wind-vertical-extension-2026-06-28.md). Rejected for
  near-term execution because: founder-bio leverage doesn't extend to
  wind, different physics requires new detector model line (~2-3K LOC
  + 6-12 months), established wind incumbent (SkySpecs/Aero) has OEM
  channels, OEM-bundled customer relationships weaken pricing-
  transparency wedge, strategic-direction discipline cost is real.
  Three "yes today" adjacencies preserved without entering the vertical:
  (A) substation step-ups at wind farms fall under existing substation
  pricing; (B) hybrid solar+wind sites served via partnership referral
  fees; (C) wind transmission lines evaluated case-by-case under
  substation pricing. Trigger conditions: founder-network signal,
  bundled-utility prospect ask, competitor extension, wind-incumbent
  disruption.
- **Global geographic expansion** (Zeitview): premature; founder is
  US-based, first 10 customers will be US, internationalization is
  a Year-2+ concern
- **SOC2 pursuit ahead of customer demand:** Tier-C deferred in the
  pilot-readiness eval; revisit only when a customer cites it as a
  blocker
- **Naming-competitors comparison tables on the landing page:**
  defensive posture; industry convention is to lead with positioning
  rather than the comparison

## What this roadmap is NOT

- Not a commitment to ship all 4 moves; the trigger conditions for
  Move #3 may never fire
- Not a substitute for first-customer signal; if 5 paid customers
  collectively ask for a 5th thing not in this roadmap, that thing
  jumps the queue
- Not a sales / marketing plan; this is engineering-scoped only.
  The marketing positioning decisions in Move #1 + #2 need
  separate owner judgment on copy + brand voice

## Cross-references

- `docs/scoping/strategic-direction-2026-06-23.md` (priorities 1-3
  that these moves amplify)
- `docs/scoping/customer-onboarding-newcomer-assessment-2026-06-28.md`
  (S1.2 landing page that Move #1 + #2 bundle into; the Clerk
  cutover that blocks both)
- `docs/operator/runbooks/clerk-prod-cutover.md` (cutover runbook
  that gates Move #1 + #2)
- `docs/scoping/pilot-readiness-eval-2026-06-23.md` (Tier-C SOC2
  decision that this roadmap reaffirms as deferred)
