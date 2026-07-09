# Competitive Move #1 — Substation-first + operator-owned-data positioning (2026-06-28)

**Status:** SHIPPED 2026-07-09. Clerk-prod cutover long since done and
the landing page (`terranova/frontend/src/app/page.tsx`) already existed
(PR 1 of the polish bundle, Jun 29) with D2/D3/D4 baked in — dedicated
operator-owned-data pillar, explicit "NERC CIP-aware substation
inspections", and the operator Qt app named in the data pillar. So this
arc collapsed to a hero-copy sharpening, NOT a build.

**As-shipped decisions (owner, 2026-07-09 via AskUserQuestion):**
- **D1 = solar-LED, substation-STRONG** (owner refined my "substation-led"
  proposal → *solar*-led). Hero headline now leads solar ("Solar drone
  inspections, built by field techs") — solar is near-term revenue — while
  substation keeps a prominent hero **wedge callout** ("Substations too":
  NERC CIP-aware + plant-data-stays-with-you + "no vendor-cloud legal
  review to get started"), so substation reads as a deliberate strong
  differentiator, not a co-listed afterthought. NOT co-equal (prior state),
  NOT substation-first (memo D1-a).
- **D5/D6 = keep just the founder chip.** No bio section, no photo/name
  block. The existing hero chip ("Built by a 10-year solar field service
  tech · Part 107 pilot") + "Talk to the founder" CTA stand as-is.
- **No corona/UV claim** on the landing page — corona is scaffold-stage
  (see `ml/cards/substation/corona_detector.md`, `thermography/extract/
  substation/uv_corona.py` — vendor SDK stubbed, `NotImplementedError`),
  explicitly barred from customer deliverables; overclaiming to NERC-CIP
  utilities is exactly the wrong audience. Revisit corona as its own build
  target later (sibling of the Move #3 EL arc — both hardware-dependent).

Tests: `terranova/frontend/e2e/landing-page.spec.ts` updated — solar-led
headline assertion + new substation owned-data wedge assertion (8 pass
locally). tsc + eslint clean.

**Source analysis:** competitive-landscape research session 2026-06-28
(memory + chat history). 5 competitors surveyed: Raptor Maps,
Sitemark, Zeitview (Heliolytics merge), DroneDeploy, Skycatch.

## Why this exists

**Founder-context amendment 2026-06-28 (added post-initial-scoping):**
The platform owner is a 10-year solar field service technician
(construction + commissioning + O&M) and Part 107 drone pilot,
running TerranovaDrones as his business. He IS the target customer
the platform is being built for. This adds a third structural
moat the original scoping missed:

**(c) The founder is the user.** Every competitor on the surveyed
list (Raptor Maps, Sitemark, Zeitview, DroneDeploy, Skycatch) was
founded by ex-aerospace / ex-software / ex-management-consulting
operators pivoting *into* solar. TerranovaDrones is the inverse: a
solar field-service veteran who built the tool he wished he had on
the job. That's a hiring-reference-grade trust signal competitors
**structurally cannot replicate** — they would need to fire their
existing founders. For the substation + utility-O&M target
customer, "built by a 10-year tech for solar field service teams"
is the single highest-conviction trust signal available.

Two additional structural moats that none of the 5 competitors lead with:

**(a) Substation as a 1st-class vertical**, not a sub-mention.
Sitemark says "solar + BESS + grid infra" — grid is third in the
list. Raptor Maps + Zeitview + DroneDeploy + Skycatch are solar-only
(or solar-primary with general drone tooling underneath).
TerranovaDrones already shipped the G1 substation arc end-to-end —
the operator workflow + customer SaaS surface + ingestion + report
template + correlation rules + NERC-CIP / ADR-0007 governance — and
nobody else leads with this. Window to claim "substation-first solar-
also" positioning is open but probably 12-18 months before Sitemark
fully extends.

**(b) Operator-owned-data architecture.** The Qt operator app owns
`customers/<tenant>/` on the operator's own machine. The SaaS layer
serves the *customer's* dashboard + reports, not the operator's
working data. Every competitor is full SaaS-lockin: customer data
lives on Raptor Maps's / Sitemark's / Zeitview's servers. For NERC-
CIP-regulated utility-asset operators (the substation customer
segment), this is **structurally load-bearing** — they often can't
put plant data in a vendor cloud without legal review that takes
quarters. TerranovaDrones's architecture sidesteps that gate.

Combining (a) + (b) addresses a specific customer the field has
under-served: the utility-substation asset manager who can't use
Sitemark/Zeitview for compliance/jurisdictional reasons. That's the
sharpest wedge available with near-zero new build.

## Load-bearing decisions (AskUserQuestion before code)

| # | Decision | Options |
|---|---|---|
| D1 | Marketing primacy: substation-first solar-also, OR solar+substation co-equal? | (a) Substation-first (sharper wedge, narrower TAM); (b) co-equal (broader funnel, less differentiation) |
| D2 | Operator-owned-data positioning placement | (a) Landing-page hero sub-bullet; (b) dedicated `/architecture` page; (c) buried in docs |
| D3 | NERC-CIP-aware claim on the landing page itself? | (a) Explicit ("NERC CIP-aware substation inspections"); (b) implied ("compliance-aware substation workflows"); (c) defer to a separate compliance page |
| D4 | Reference to the operator-side Qt app on the customer-facing landing page? | (a) Mention ("your operator team uses our desktop app; you see your dashboard here"); (b) hide (customer doesn't need to know); (c) link to a separate "for operators" page |
| D5 | Founder bio / "about" placement on the landing page | (a) Hero ("Built by a 10-year solar field service tech for solar field service teams" as the primary tagline); (b) Dedicated "About" section below the fold; (c) Separate `/about` page linked from footer; (d) Don't surface (founder bio doesn't matter to enterprise asset-managers) — RECOMMEND (a) given the field tells the customer he's been in their boots |
| D6 | Photo + name on the landing page | (a) Yes — high-trust signal; (b) Initials + role only; (c) No (avoid personal-brand association with the platform that might complicate future hire/exit) — RECOMMEND (a) for first-50-customer phase; revisit if/when the company hires |

## PR decomposition

Single PR. Bundles naturally with PR 1 (landing page) of the polish
bundle blocked behind Clerk-prod cutover — should NOT ship as
standalone since the landing page doesn't exist yet.

**PR shape:** ~150 LOC additions to PR 1's landing page:
- Hero copy variant (depends on D1)
- Operator-owned-data section (depends on D2 — either inline or
  separate page)
- NERC-CIP claim block (depends on D3)
- "How it works" architecture diagram (operator Qt app ↔ SaaS
  customer surface) — depends on D4

**Tests:** 2 Playwright tests pinning the substation-claim text +
the architecture section visibility. Lower test count because most
of this is content; behavior is light.

## Strategic-direction alignment

- **Priority 1 (solar + substation vertical focus):** direct amplifier
- **Priority 2 (operator UX bar):** indirect — positioning the operator
  Qt app + GUI-first stack as a competitive differentiator instead
  of an implementation detail
- **Priority 3 (robust backend):** indirect — the
  multi-tenant + audit + rate-limit + ENV=prod /docs-gating posture
  becomes a sale-cycle accelerator when surfaced as "compliance-aware"

## Open questions to resolve mid-arc

- Q1: ADR for the substation-first positioning? Codifies the
  strategic-direction priority more precisely than the existing
  strategic-direction memo (which says "solar + substation" co-equal).
  Probably yes if D1 resolves to substation-first.
- Q2: Should we publish a comparison table on the landing page
  ("how we're different from Raptor Maps / Sitemark / Zeitview")?
  Industry convention is to NOT name competitors on the landing page
  (looks defensive); rather, lead with the positioning + let the
  comparison speak for itself.

## Effort estimate

- **Code:** 1 PR (~150 LOC), bundles with PR 1 of the polish bundle
- **Owner-driven:** 30-60 min for the 4 AskUserQuestion decisions
- **Optional follow-on:** ADR for the substation-first positioning
  (~150 LOC docs PR)
- **Sequencing:** must come AFTER Clerk-prod cutover unblocks PR 1
  (landing page exists)

## Cross-references

- `docs/scoping/strategic-direction-2026-06-23.md` (current
  positioning that this would sharpen)
- `docs/scoping/solar-substation-feature-stocktake-2026-06-24.md`
  (the G1-G7 arcs that delivered the substation capability)
- `docs/adr/ADR-0007-substation-component-classifier-first-real-data-adoption.md`
  (NERC-CIP / governance context for the compliance claim)
- `docs/scoping/customer-onboarding-newcomer-assessment-2026-06-28.md`
  S1.2 (the landing-page item this bundles with)
- Sibling memos: competitive-pricing-transparency-2026-06-28.md,
  competitive-el-inspection-arc-2026-06-28.md,
  competitive-managed-services-tier-2026-06-28.md
