# Competitive Move #5 — Construction + commissioning lifecycle extension (2026-06-28)

**Status:** SCOPED — founder greenlit during PR #228 review. **⚠️ PHASE 1
SUPERSEDED 2026-07-12** by `docs/scoping/commissioning-acceptance-phase1-2026-07-12.md`
— the `post-commissioning-inspection-arc-2026-07-02` shipped most of Phase 1's
customer surface (IEC **62446-1** acceptance grading/banner/report, `InspectionType`
enum) AFTER this memo was written. Reconciled plan: keep 62446-1 (not the 62446-2
below — a scoping-stage error), reuse `inspection_type` (no site `stage` tag), and
build only the real gap (ingestion `--commissioning` flag → operator wizard →
customer list-filter + dashboard KPI). Phase 2 (construction) unchanged.
Promoted from "candidate Move #5" to scoped move. Phase 1 (commissioning
thermal acceptance) can ship in parallel with Moves #1/#2/#4 once
Clerk-prod cutover lands. Phase 2 (construction progress monitoring)
follows Phase 1 validation.

**Source analysis:** founder-context amendment 2026-06-28 to the
competitive roadmap — founder has 10 years of solar field service
experience covering construction + commissioning + O&M. Original
scoping had construction/commissioning rejected as anti-priority
("pulls TerranovaDrones away from O&M-focus"). That framing was
wrong given founder's direct hands-on experience across all three
lifecycle stages. He IS the customer the platform should serve at
every stage, not just O&M.

## Why this exists

**The structural opportunity Sitemark already proves is real**:
"the only platform that combines AI-powered drone thermography,
full asset lifecycle management (from construction through
operations), and rapid on-site results in a single tool." That
lifecycle posture is real customer pull — solar IPPs increasingly
want one inspection vendor relationship from COD (commercial
operation date) through 30-year asset life.

TerranovaDrones today serves only the O&M stage. Adding
**commissioning** + **construction** lifecycle support:

**(a) Extends customer LTV from year-1 → year-30.** A customer
who hires TerranovaDrones for commissioning thermal acceptance
naturally rolls into the O&M subscription post-COD. Switching cost
+ vendor-trust + workflow-familiarity all compound. Per-customer
revenue +30-50% over the lifecycle vs O&M-only.

**(b) Captures the EPC contractor channel.** Construction-stage
inspection customers are often the EPC contractors, NOT the asset
owner. EPCs (Mortenson, Blattner, Primoris, Signal Energy, Swinerton
Renewable, RES, McCarthy, Sun Tribe, etc.) run multiple concurrent
projects + value vendor-relationship leverage. Land one EPC channel
relationship and the platform sees 5-15 sites/year from that EPC
alone — and most of those sites convert to the EPC's asset-owner
customer post-COD.

**(c) Pricing wedge: commissioning catches pay for themselves.**
A single commissioning thermal scan catching string-level installer
defects before warranty handover saves the asset owner $X,000s in
warranty-claim friction + module replacement coordination. The
ROI math for a $5K acceptance scan is 50-200× — and the founder
knows this from being on the receiving end of warranty claims as
a field tech.

**(d) Founder-bio leverage extends naturally.** "Built by a 10-year
solar field service tech for solar field service teams" already
extends to "your construction site, your commissioning event, AND
your O&M flights — same platform, same operator, same data." No
positioning gymnastics needed.

**(e) Why not just refer commissioning to a partner?** Because the
detector pipeline is largely reusable from the O&M arc — the
incremental engineering cost is modest (~1500-2000 LOC) and the
customer-lifecycle lock-in benefit is large. Referral leaves
LTV on the table.

## What's actually different stage-to-stage

| Stage | Primary capture | Primary detection | Customer | Cadence | Standard |
|---|---|---|---|---|---|
| **Construction** | RGB orthomosaic (progress + installer-defect visual) | BOM verification, tilt/misalignment, civil-quality, % installed | EPC contractor | Weekly-to-monthly over 6-12 months | IEC TS 62446-1 §6 install verification (informative) |
| **Commissioning** | High-quality thermal (first-energized acceptance scan) + RGB | Hot-cell baseline, string-level connector check, performance ratio validation | Asset owner OR EPC (per contract) | Single event ~1-2 weeks post-energization | **IEC TS 62446-2** (separate standard from 62446-3 O&M) |
| **O&M (today)** | Thermal periodic | Anomaly detection across thermal/IV-correlated/visual | Asset owner / asset manager | Annual / quarterly | **IEC TS 62446-3** (already implemented) |

Critical: **IEC TS 62446-2 is a separate standard from IEC TS
62446-3**. The acceptance criteria, reporting requirements, and
defect-classification are different. Need to verify license
verbatim per the cv-ml hard rule before publication; commissioning
report template needs its own ADR.

## Load-bearing decisions (AskUserQuestion before code)

| # | Decision | Options |
|---|---|---|
| D1 | Arc shape: bundled or split? | (a) Bundled construction+commissioning in one arc; (b) Split — commissioning first (Phase 1), construction second (Phase 2) — RECOMMEND (b) given commissioning reuses 80% of existing thermal pipeline + construction needs a new RGB detector family |
| D2 | EPC contractor customer type | (a) New customer-vertical with separate workflow; (b) Piggyback on existing "customer" type with stage tag (`stage: construction \| commissioning \| operations`); (c) Separate `epc_contractor` org type with multi-asset-owner relationships — RECOMMEND (b) for Phase 1 (simplest); revisit if EPC channel scales |
| D3 | Acceptance report template | (a) IEC TS 62446-2 verbatim (compliance-strict); (b) IEC TS 62446-2 base + customer-customizable; (c) Customer-specified template per contract — RECOMMEND (b) for first 5 deals; pattern emerges |
| D4 | Construction RGB-only OR also thermal? | (a) RGB only (BOM verify, installer defects, civil); (b) RGB + thermal (extra catches but doubles capture cost); (c) RGB primary + thermal optional flag — RECOMMEND (c); thermal at construction stage catches some pre-energization issues but mostly redundant with commissioning |
| D5 | Pricing model integration with Move #2 | (a) Commissioning bundled with year-1 O&M subscription as "free with COD signup"; (b) Standalone commissioning-only flat fee ($X per site); (c) Construction monitoring as monthly subscription, commissioning as flat fee, O&M as MW-subscription — RECOMMEND (c) — three pricing levers match three customer cadences |
| D6 | Phase 1 commissioning workflow: founder-flown or pilot-network? | (a) Founder flies first 5 acceptance scans personally (validates the workflow); (b) Available through pilot-network from day 1 (Move #4 dependency) — RECOMMEND (a); commissioning is high-stakes, founder should own the first batch |
| D7 | Construction-stage workflow gating | (a) Available immediately as Phase 2; (b) Gated until ≥5 paid commissioning customers (validates lifecycle pull); (c) Gated until first EPC contractor channel deal — RECOMMEND (b) — validates the lifecycle thesis before construction-detector investment |

## PR decomposition

### Phase 1 — Commissioning thermal acceptance (~1000 LOC, 3 PRs)

**PR α — site-config + workflow scaffolding for commissioning** (~250 LOC):
- `site.toml` schema gains `[commissioning]` block (acceptance-test
  date, energization date, EPC contractor, acceptance criteria
  variant)
- New `tnv wizard commissioning-acceptance` CLI flow analogous to
  the existing `tnv wizard preflight` (IEC TS 62446-2 gate
  enforcement vs IEC TS 62446-3 for O&M)
- New audit events: `commissioning.acceptance_started`,
  `commissioning.acceptance_signed_off`,
  `commissioning.defects_categorized`
- Site stage-tag added (`stage: commissioning | operations`); existing
  O&M flow defaults to `stage: operations` (backwards-compatible)
- 25-30 new tests including drift-guards

**PR β — IEC TS 62446-2 acceptance report template** (~400 LOC):
- New `tnv/reports/commissioning_acceptance.html` Jinja template
  + matching data-shape module
- New ADR documenting IEC TS 62446-2 alignment (per the
  cv-ml hard rule on standard-license verbatim verification)
- Acceptance report includes: site capacity, energization date,
  ambient conditions at acceptance scan, thermal anomaly list per
  IEC TS 62446-2 §6.4 (severity buckets differ from §6.4 in -3),
  performance-ratio statement, sign-off block
- 15-20 new tests + drift-guards on the report template

**PR γ — customer SaaS surface: commissioning view** (~350 LOC):
- New `/inspections/<id>?stage=commissioning` view on the customer
  frontend filters defects by acceptance criteria (vs O&M criteria)
- Inspection list page gains a stage filter (commissioning vs
  operations)
- New "Acceptance status" KPI on the dashboard for sites where
  any inspection has `stage: commissioning`
- 12-15 Playwright tests

### Phase 2 — Construction progress monitoring (~700 LOC, 1 PR + scoping memo)

**Phase 2 pre-arc memo** — recommend authoring after 5 paid Phase 1
commissioning customers (per D7); skip if EPC channel deal lands
first.

**PR δ — construction-stage RGB detector + workflow** (~700 LOC):
- New `wind_blade_detector`-style model line:
  `solar_construction_detector-0.1.0-scaffold` — rule-based +
  classical-CV for module-tilt, alignment-gap, civil-quality
  detection from RGB orthomosaic
- New `tnv wizard construction-capture` for weekly progress flights
- `site.toml` `[construction]` block: planned completion date,
  EPC contractor, BOM checklist
- Customer-frontend construction-progress view (% installed,
  installer-defect count, latest progress imagery)
- 30-40 new tests

**Total arc: ~1700 LOC across 4 PRs + 1 phase-2 pre-arc memo**,
each in the [[feedback-small-bite-prs]] sweet spot. Phase 1 alone
is ~1000 LOC / 3 PRs.

## Strategic-direction alignment

- **Priority 1 (solar + substation focus):** direct amplifier —
  same vertical, deeper lifecycle. Doesn't open new verticals (which
  Move #6 wind explicitly defers)
- **Priority 2 (operator UX bar):** indirect — same operator team
  uses platform across all three stages; no new GUI patterns needed
  (just stage-filter affordances)
- **Priority 3 (robust backend):** direct — new audit events +
  customer-stage tagging + multi-tenant patterns all follow
  established conventions

## Dependencies + blockers

- **Move #1 (positioning)** ships first so customer-facing landing
  page can say "from commissioning through 30-year O&M" credibly
- **Move #2 (pricing)** ships in parallel — D5 pricing decisions
  bundle naturally with Move #2's overall pricing tier work
- **IEC TS 62446-2 license verbatim verification** before publication
  (per cv-ml hard rule on standards licensing) — ~1 hour owner-driven
- **EPC contractor sales motion** (Phase 2 only) — different procurement
  pattern than asset-owner sales; needs founder's judgment on whether
  to pursue or stick with asset-owner direct

## Open questions to resolve mid-arc

- Q1: Does the commissioning acceptance report need a digital
  signature (e.g., DocuSign or platform-native sign-off)? Some EPC
  contracts require it. Recommend defer to first customer-driven ask
- Q2: Multi-substation commissioning — if a site has multiple
  substations + multiple solar arrays, does one acceptance event
  cover all, or per-substring? Recommend defer to first multi-array
  customer ask
- Q3: Construction progress monitoring scoped for solar only, or
  also substation? Substation construction is much shorter (~3-6
  months) + lower-cadence; probably solar-only Phase 2; substation
  commissioning still covered by Phase 1
- Q4: How does this interact with Move #3 (EL)? Commissioning is
  the IDEAL stage to capture baseline EL imagery (modules are pristine,
  pre-degradation). Should Phase 1 commissioning workflow integrate
  EL capture from day 1, or follow-on after EL Move #3 ships? Recommend
  thermal-only Phase 1, EL integration as Move #3 closeout milestone
- Q5: Customer notification when commissioning → operations stage
  transition happens? (e.g., a "Welcome to ongoing monitoring" email
  + dashboard banner). Likely yes; defer to first transition

## Effort estimate

- **Code:** ~1000 LOC / 3 PRs Phase 1; ~700 LOC / 1 PR Phase 2;
  total ~1700 LOC
- **Engineering time:** Phase 1 = 1-2 sessions of focused arc work;
  Phase 2 = 1 session post-validation
- **Owner-driven:** D1-D7 decisions (~1 hour) + IEC TS 62446-2 license
  verification (~1 hour) + EPC channel-relationship work (Phase 2
  only; weeks of warm-intro conversations)
- **Sequencing:** Phase 1 ready post-cutover; Phase 2 gated on
  5 paid Phase 1 customers OR first EPC contractor deal

## Trigger conditions for Phase 1 → Phase 2 transition

The first of these to fire promotes Phase 2 from gated to active:

1. ≥5 paid commissioning customers complete acceptance scans
   (validates the lifecycle-pull thesis)
2. First EPC contractor signs a multi-site commissioning agreement
   (validates the channel + economically justifies construction
   detector investment)
3. An existing O&M customer asks for construction-monitoring on
   a new build (lower bar; validates same-customer lifecycle pull)

## Anti-priorities within Move #5

- **NOT** extending to non-solar/non-substation construction (no
  residential, no infrastructure, no civil-only sites)
- **NOT** competing with Sitemark on the FULL EPC lifecycle —
  no BIM integration, no schedule management, no financial gates.
  Stay in the inspection-shaped slice of construction + commissioning
- **NOT** building general-purpose progress-monitoring tooling (e.g.,
  earthworks-stage monitoring). Solar-PV-modules-installed-percentage
  is in scope; earthworks-completion percentage is not

## Cross-references

- `docs/scoping/strategic-direction-2026-06-23.md` (vertical focus
  that this move respects)
- `docs/scoping/competitive-differentiation-roadmap-2026-06-28.md`
  (parent roadmap; Move #5 promoted from candidate to scoped)
- IEC TS 62446-1 §6 install verification (construction-stage reference)
- IEC TS 62446-2 commissioning thermography standard (needs verbatim
  license verification before PR β template publication)
- IEC TS 62446-3 O&M thermography (already implemented; commissioning
  template diverges from this)
- ADR-0001 (solar hotspot dataset adoption pattern — construction-RGB
  detector model card follows the same ADR pattern)
- Sibling memos: competitive-substation-positioning-2026-06-28.md
  (Move #1; founder bio extends across all 3 stages),
  competitive-pricing-transparency-2026-06-28.md (Move #2; D5
  pricing integration), competitive-el-inspection-arc-2026-06-28.md
  (Move #3; Q4 EL-at-commissioning integration question),
  competitive-managed-services-tier-2026-06-28.md (Move #4; D6
  founder-flies-first integration),
  competitive-wind-vertical-extension-2026-06-28.md (Move #6
  contrast: this is lifecycle deepening within solar+substation;
  Move #6 is vertical expansion to wind which is rejected)
