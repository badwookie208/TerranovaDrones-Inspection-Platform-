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

## The 4 moves

| # | Memo | Effort | Trigger | Strategic priorities |
|---|---|---|---|---|
| 1 | [Substation-first + operator-owned-data positioning](competitive-substation-positioning-2026-06-28.md) | **Small** (~150 LOC bundled with PR 1 of polish bundle) | Clerk-prod cutover lands → landing page exists to amplify positioning | 1, 2, 3 |
| 2 | [Public flat-fee pricing + free-first-flight offer](competitive-pricing-transparency-2026-06-28.md) | **Medium** (~500 LOC / 3 PRs) | Clerk-prod cutover lands + owner decides pricing numbers | 1, 2 |
| 3 | [Electroluminescence (EL) drone inspection arc](competitive-el-inspection-arc-2026-06-28.md) | **Large** (~1700 LOC / 5 PRs + hardware) | First of: (a) customer asks for EL in RFP, (b) named-deal-loss citing EL, (c) ≥2 customers ask, (d) 2nd vendor announces EL, (e) blackbody rig procured | 1 |
| 4 | [Curated pilot-network managed-services tier](competitive-managed-services-tier-2026-06-28.md) | **Medium** (~1050 LOC / 4 PRs + business work) | ≥3 vetted pilots recruited + insurance framework in place | 1, 2, 3 |

## Suggested execution order

Pinned to readiness rather than priority:

1. **Move #1** ships first — bundles into PR 1 (landing page) of the
   polish bundle, blocked only by Clerk-prod cutover. Net-new code
   is small; positioning lift is large.

2. **Move #2** ships second — pairs naturally with Move #1's
   landing page. Owner-driven pricing decisions can be made async
   during cutover wait.

3. **Move #4** ships third — code work is small but business work
   (pilot recruitment + legal + insurance) is the long pole. Owner
   can start recruiting in parallel with Moves #1 + #2.

4. **Move #3 (EL)** is **deliberately held**, not next-up. Triggered
   reactively. Memo exists so future-us can pick up quickly when the
   trigger fires (likely 12-18 months out).

## Anti-priorities (deliberately NOT scoping)

These came up in the analysis but were rejected:

- **Ground-robot integration** (DroneDeploy + Raptor Maps Sentry):
  hardware scope dwarfs the differentiation lift; doesn't address
  any customer signal we have today
- **Construction/commissioning stage support** (Sitemark): pulls
  TerranovaDrones away from O&M-focus + strategic priority 1's
  solar+substation lens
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
