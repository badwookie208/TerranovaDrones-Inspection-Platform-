# Competitive Move #3 — Electroluminescence (EL) drone inspection arc (2026-06-28)

**Status:** SCOPED, LARGE arc, HARDWARE-DEPENDENT — **STATUS UPDATED
2026-06-28 POST-FOUNDER-CONTEXT FROM HELD → ACTIVE.** Original
scoping had this as "deliberately held with 5 trigger conditions
documented for future-us." Founder (10-year solar field service
tech with industry network) confirmed: **EL is real, customers in
his network already ask about it, and target is on-platform within
12 months.** That collapses the "wait-for-trigger" posture. Arc is
now ACTIVE with hardware-partner conversations and blackbody-rig
procurement on the critical path.

**Source analysis:** competitive-landscape research session 2026-06-28
— surfaced that Zeitview shipped the first inverter-fed autonomous
drone EL inspection on US soil at Acciona Energía's 458 MWp
Red-Tailed Hawk solar plant in early 2026.

## Why this exists (and why it can wait)

**The structural threat:** Thermal IR catches the *symptoms* of PV
module problems (hot cells, hot diodes, hot connections). EL catches
the *root cause* — micro-cracks, PID (potential-induced degradation),
LID (light-induced degradation), cell-level defects invisible to
thermal. EL has been the lab standard for years; until ~2024 it
required modules dismounted + lab-tested. Field-EL via drone is
new — Zeitview's June 2026 demo at Acciona is the first US
inverter-fed autonomous EL on a large plant.

**The 18-24 month risk:** Once EL becomes table-stakes for
high-end solar inspections (likely by 2028 at this rate),
thermal-IR-only platforms are positioned as "legacy" or "low-end."
TerranovaDrones doesn't have to be first to EL — but does need to
be on the path before that perception locks in.

**Why it can wait:**
- Hardware procurement is the long pole (specialty EL payload, OR
  partnership with a vendor like Quantified Energy)
- Night-flight permitting varies by FAA jurisdiction; EL requires
  darkness (modules forward-biased + photographing IR emission from
  silicon junction)
- Inverter-control integration is needed (forward-bias the strings
  during capture) — that's a per-customer scope item, not a
  general-platform capability
- No customer has asked for this yet
- Premature investment competes with PR 1 (landing page) which has
  immediate revenue-velocity payoff

**Decision posture (UPDATED 2026-06-28 post-founder-context):**
scope the memo now AND begin parallel work immediately on (a)
hardware-partner conversations (D1), (b) blackbody-rig procurement
(double-serves SDK-shim PR ε' and EL detector calibration), (c)
night-flight FAA waiver landscape research per founder's home
state + adjacent states. Goal: first paying customer with EL
capability within 12 months of 2026-06-28 (target 2027-06-30).

## Load-bearing decisions (AskUserQuestion when trigger fires)

| # | Decision | Options |
|---|---|---|
| D1 | Build vs partner on the EL payload | (a) Build (own EL payload integration, deep moat, expensive); (b) Partner with Quantified Energy or similar (faster to market, dependent on partner roadmap + revenue-share); (c) White-label a partner-captured workflow and process the data in-platform |
| D2 | Initial scope: single-string EL vs full-site inverter-fed EL | (a) Single-string handheld-EL workflow first (validates the detector model with low hardware cost); (b) Full-site inverter-fed (matches Zeitview's demo, much more capex) |
| D3 | Model card path | (a) New model line `el_detector-0.1.0-scaffold` (clean separation from thermal); (b) Extend `solar_thermal_detector` with EL channel (couples but reuses pipeline) — recommend (a) per the cv-ml hard rule on held-out data |
| D4 | IEC TS 60904-13 alignment timing | (a) Day 1 (compliance-first; slower); (b) Post-validation (capability-first, then certify) — recommend (b) given pre-customer state |
| D5 | Marketing claim posture | (a) Lead with EL once shipped ("the only platform with thermal + EL"); (b) Position as premium tier (separate pricing); (c) Bundle into base offering |
| D6 | Night-flight + permitting support tooling | (a) Build a preflight gate that checks FAA waiver requirements per site (b) Document in runbook only (c) Customer-handles |

## PR decomposition (when greenlit)

**Pre-arc memo: technical-feasibility study** (~80 LOC docs):
- Survey EL drone payload vendors (Quantified Energy, others) +
  inverter-control vendors (SMA, Sungrow, Power Electronics) for
  inverter-fed forward-bias support
- Document night-flight FAA Part 107 waiver landscape (Part 107.29)
- Recommend D1 + D2 + D6 with rationale

**PR α — EL data layer + ingestion** (~400 LOC):
- New `tnv/el_capture.py` for EL-format raw image ingestion (separate
  from thermal `tnv/ingest`)
- New `EL_FRAME` audit event family + `el_capture.processed` event
- Site config schema additions: `[el_capture]` block with inverter
  config + capture window timestamps
- 25-30 new tests including drift-guards

**PR β — EL ortho generation** (~300 LOC):
- New `tnv/el_ortho.py` invoking DJI Terra or Pix4D in EL mode (the
  photogrammetry stack is the same; the per-image processing differs
  for EL's narrow-band IR emission)
- Operator wizard `tnv wizard el-capture` for the capture workflow
- 15-20 new tests

**PR γ — `el_detector-0.1.0-scaffold` model + integration** (~600
LOC):
- Rule-based + classical-CV detector for the initial scaffold (matches
  the methane + substation patterns; no ML training needed for v0.1)
- Detection pipeline: micro-crack heuristics, PID detection,
  brightness-uniformity scoring
- Outputs into the existing `defect` table with new severity-band
  rationale for EL-class findings
- Model card authored per ADR-0007 governance pattern
- 30-40 new tests including detector-output drift-guards

**PR δ — Customer-facing EL surface** (~250 LOC):
- New sub-route `/inspections/<id>/el-results` for the EL-only view
  of defects (filterable by detection mode: thermal vs EL vs both)
- Updates to the inspection report template to include EL-found
  defects in a dedicated section
- 8-10 Playwright tests

**PR ε — IEC TS 60904-13 alignment + ADR** (~150 LOC):
- ADR documenting the detector's alignment with IEC TS 60904-13
  test-method coverage
- Validation methodology against published EL-defect reference
  imagery
- Promotion criteria for `0.2.0-candidate` (real-customer-site data
  per the cv-ml hard rule)

**Total arc: ~1700 LOC across 5 PRs + 1 pre-arc memo**, well outside
the [[feedback-small-bite-prs]] sweet spot for a single session.
Spread across multiple weeks; gated on hardware availability.

## Strategic-direction alignment

- **Priority 1 (solar + substation depth):** direct — EL is solar-
  specific; doesn't extend to substation (different physics)
- **Priority 2 (operator UX bar):** indirect — the night-flight
  capture workflow needs a CAREFULLY designed operator interface
  (it's complex; ops teams who haven't done EL before need handholding)
- **Priority 3 (robust backend):** indirect — new audit events +
  multi-tenant isolation of EL data + rate-limit on the new
  endpoints all follow established patterns

## Dependencies + blockers

- **Blackbody rig** (already noted blocked for SDK-shim PR ε'):
  EL detector validation likely also needs calibration imagery from
  a known-defect module set; partial blackbody-rig reuse possible
- **EL-capable drone payload:** procurement OR partner agreement —
  multi-month lead time
- **Customer with willing site for first real EL capture:** likely
  the 2nd or 3rd onboarded paying customer (asking customer #1 to
  trial bleeding-edge capability is a customer-trust risk)
- **FAA Part 107.29 night-flight waiver** or operating under the
  2024 standard rule update: per-customer geographic compliance

## Trigger conditions to start (SUPERSEDED 2026-06-28)

**RESOLVED — founder confirmation 2026-06-28** that EL is real and
customers in his industry network already ask about it satisfies
the conditions originally documented below. Retained for audit
history:

1. ~~A serious customer prospect explicitly asks for EL in their RFP~~
   — satisfied via founder's network
2. ~~A named deal is lost to Zeitview with "EL capability" cited as
   the deciding factor~~ — pre-empted by activating arc now
3. ~~2+ existing paying customers ask for EL as an upgrade~~ —
   pre-empted
4. ~~A second vendor (Sitemark / Raptor Maps) announces EL —
   indicates table-stakes timeline has accelerated~~ — risk
   internalized; we're now on path to be the second-mover
5. **Still tracking**: blackbody-rig procurement completes (double-
   serves SDK-shim PR ε' + EL calibration); this is the critical-
   path hardware blocker

## Open questions to resolve mid-arc

- Q1: Does the customer pay extra for EL-equipped inspections, or is
  it bundled into the same per-MW/yr subscription? (Recommend tiered
  pricing — EL is meaningful capex)
- Q2: How is the EL data archived? Same `customers/<tenant>/` model
  as thermal, or separate cold-storage tier? (Volume is similar to
  thermal; default to same model)
- Q3: Should the operator Qt app gain an "EL mode" UI panel, or is
  EL run entirely from the CLI given its complexity? (Recommend
  CLI-only for v1; GUI add in a follow-on once the workflow
  stabilizes)

## Effort estimate

- **Code:** ~1700 LOC across 5 PRs + 1 pre-arc memo (~3-4 weeks of
  engineering session time, spread across the 12-month window so
  it doesn't starve other work)
- **Hardware procurement / partnership:** 2-4 months critical path
  (D1 build-vs-partner decision drives this)
- **First real-customer trial:** founder's network supplies the
  trial site (likely a tolerant peer at his current employer or
  an adjacent solar IPP); target Q1-Q2 2027

## Recommended Phase 1 (founder-context addition)

Given founder is Part 107 + flies the drones himself + has network
access to a tolerant trial site, recommend a **handheld-EL Phase 1**
ahead of the full inverter-fed autonomous arc:

- Procure a single-string handheld EL imager (~$5-15K vs $50K+ for
  drone-payload integration)
- Founder + a string of modules at a trial site = first EL dataset
  in weeks, not quarters
- Validates the `el_detector` model (PR γ) against real defect
  imagery BEFORE the drone-payload integration (PR α + β) is
  hardware-blocked
- Builds the customer narrative ("we've done EL inspections; here's
  the report shape") for the sales conversation
- De-risks the "build vs partner" decision (D1) by getting hands-on
  with the data format first

Phase 1 effort: ~200 LOC pipeline + handheld imager procurement;
parallel to the polish bundle's PR 1 (landing page). Phase 2 (full
arc above) follows once handheld validates.

## Cross-references

- Zeitview EL announcement:
  https://www.zeitview.com/news/zeitview-helps-quantified-energy-complete-first-inverter-fed-autonomous-drone-el-inspection-on-us-soil-at-acciona-energas-458-mwp-red-tailed-hawk-solar-power-plant
- `docs/adr/ADR-0007-substation-component-classifier-first-real-data-adoption.md`
  (governance pattern for the new EL detector model card)
- `docs/scoping/sdk-shim-arc-2026-06-05.md` PR ε' (the blackbody rig
  procurement that double-serves EL calibration)
- IEC TS 60904-13 (EL test method standard; need verbatim license
  verification before publication)
- Sibling memos: competitive-substation-positioning-2026-06-28.md,
  competitive-pricing-transparency-2026-06-28.md,
  competitive-managed-services-tier-2026-06-28.md
