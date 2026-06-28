# Candidate Move #6 — Wind turbine drone inspection vertical extension (2026-06-28)

**Status:** **DEFERRED to Year-2 strategic review.** NOT scoped for
near-term execution. This memo exists so the analysis isn't lost +
so future-us doesn't re-derive it. Picked up only when one of the
4 trigger conditions below fires.

**Source analysis:** founder ↔ AI discussion 2026-06-28 during the
competitive-roadmap PR #228 review. Surfaced by founder asking
"would including wind turbine drone inspection [be] worth adding"
mid-review.

## Why deferred (not rejected)

The wind-inspection question is a strategic-direction-altering
decision — not a roadmap amendment. The 2026-06-23 strategic-
direction memo explicitly tightens focus to "solar + substation
ONLY" and ADR-0025 locks out methane + agriculture extensions.
Adding wind would re-open the "every vertical" trap that ADR-0025
was set up to prevent. Six structural reasons make near-term
addition a poor return:

**1. Founder-bio leverage evaporates.** The 10-year solar field
service tech background is the structural moat in Move #1 ("built
by a tech for techs"). 0 years in wind = generic-startup credibility.
The "trust me, I've been in your boots" positioning collapses for
wind asset managers.

**2. Different physics → new detector model line.** Solar PV thermal
IR detects electrical anomalies (hot cells, hot diodes, hot
connections). Wind blades are thermal-IR-uninteresting; value is
RGB visual inspection of leading-edge erosion, lightning damage,
cracks, bird strikes. Need `wind_blade_detector-0.1.0-scaffold`,
new training data, new IEC alignment (IEC 61400-13 +
DNV-RP-0573), new ADR. Estimated ~2,000-3,000 LOC + 6-12 months
of engineering.

**3. Different operational context.** Solar = 40m AGL ortho-style
captures + IEC TS 62446-3 acquisition rules. Wind = towers 80-200m
tall, often BVLOS-permitting required, blade-rotation freeze coord
with the turbine controller, planned-maintenance-window scheduling
cadence. Different operator workflow, planning, liability.

**4. Established wind incumbent.** **SkySpecs** (now Aero, acquired
by ONYX Insight 2024) inspects ~10 GW/yr with GE / Vestas / Siemens
Gamesa channel relationships. Walking in fresh against a vertical-
specialist with OEM channels is harder than solar where TerranovaDrones
is outflanking generalists.

**5. OEM-bundled customer relationships.** Vestas / GE / Siemens
Gamesa offer O&M packages including inspection. Breaking that bundle
is procurement-heavy + multi-quarter sales cycle. Pricing-transparency
wedge from Move #2 is much weaker here.

**6. Strategic discipline cost.** Re-opening verticals — even with
solid reasoning — communicates to the founder's future self (and
to future contributors) that the strategic-direction memo is
negotiable. That weakens every prioritization call going forward.
Better to defer with a documented re-evaluation gate than to amend
mid-flight.

## Adjacencies that DO make sense today (no vertical addition)

**Angle A — Substation step-ups at wind farms.** Wind farms have
step-up substations. A utility customer who owns a wind farm likely
has substations already in scope for TerranovaDrones's substation
vertical. Serves those substations without entering "wind." Frame
as substation expansion, not vertical addition. **No new code**;
fits inside existing substation pricing.

**Angle B — Hybrid solar+wind sites as customer segment.**
Increasingly common in TX / IA / KS / OK. A customer wanting one
inspection vendor for both is a real ask. Serve via *informal
partnership* with a wind inspection specialist (refer them, take a
referral fee). Maintains strategic-direction discipline without
losing the deal. **No new code; needs 1-2 partnership conversations.**

**Angle C — Wind farm transmission lines.** Transmission inspection
overlaps substation thermography skills. If a customer asks, evaluate
on a case-by-case basis under existing substation pricing.

These are the "yes today" answers when a prospect asks about wind.

## Trigger conditions to revisit (in priority order)

The first of these to occur should trigger a fresh strategic-
direction memo + this memo's promotion to active scoping:

1. **Founder's network signals**: ≥2 wind asset management contacts
   in founder's network explicitly ask for inspection capability
   (analogous to how the EL question flipped on customer signal)
2. **Bundled-utility prospect**: a serious utility prospect asks
   for solar + wind + substation bundled inspection in an early
   sales conversation — they want one vendor, will pay premium for it
3. **Competitive landscape shift**: Raptor Maps or Sitemark announces
   wind extension, forcing the question. Indicates the cross-vertical
   bundle is the table-stakes direction
4. **Wind incumbent disruption**: SkySpecs/Aero gets acquired (again)
   or pivots, creating channel-relationship instability that opens
   the market

**Anti-trigger** (would NOT justify revisit): generic "more verticals
= more revenue" thinking. The discipline cost is real; only
customer-pull or competitive-forcing-function should re-open.

## When this memo would activate

Year-2 strategic review (target 2027-06-28; or sooner if a trigger
fires). At that point:

1. Re-validate the deferral by re-running the 6 deferral reasons
   above against current state — any of them softened?
2. If trigger 1 (network signal): scope a 2-3 week customer
   discovery sprint to validate the ask
3. If trigger 2 (bundled prospect): consider a partnership-led
   path (refer wind to SkySpecs/Aero or successor; take referral
   fee) BEFORE committing to build
4. If trigger 3 (competitor extension): treat as table-stakes
   competitive defense; scope a 5-6 PR arc analogous to G1
   substation arc
5. If trigger 4 (wind incumbent disruption): opportunity-driven;
   scope partnership acquisition possibility ahead of detector
   build

## What this memo is NOT

- Not a commitment to ever build wind capability
- Not a rejection (vs. methane/agriculture which ADR-0025 affirmatively
  rejects); "defer" preserves the option
- Not a substitute for the strategic-direction memo; if any trigger
  fires, the strategic-direction memo gets a successor, not just
  a one-line amendment

## Cross-references

- `docs/scoping/strategic-direction-2026-06-23.md` (current
  solar+substation-only posture this memo respects)
- `docs/adr/ADR-0025-strategic-focus-pivot.md` (the lockout pattern
  for methane + agriculture; wind would need analogous ADR if added)
- `docs/scoping/competitive-differentiation-roadmap-2026-06-28.md`
  (the parent roadmap; candidate Move #6 noted there)
- Wind inspection incumbent reference: SkySpecs / Aero (ONYX Insight
  acquisition 2024); DNV-RP-0573; IEC 61400-13
