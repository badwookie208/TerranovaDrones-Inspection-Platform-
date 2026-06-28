# Competitive Move #2 — Public flat-fee pricing + free-first-flight pilot offer (2026-06-28)

**Status:** SCOPED, blocked behind Clerk-prod cutover (needs landing
page exposure) + needs owner decision on actual prices + free-flight
qualification criteria.

**Source analysis:** competitive-landscape research session 2026-06-28.

## Why this exists

Every one of the 5 surveyed competitors (Raptor Maps, Sitemark,
Zeitview, DroneDeploy enterprise, Skycatch) hides pricing behind
"contact sales." Their pricing model is enterprise-quote, scaling
with portfolio size. The unspoken cost: a sales cycle measured in
quarters, demos + RFPs + procurement-team back-and-forth, before a
serious customer can even know if the platform fits their budget.

A solo-founder platform can profitably **publish flat-fee tiers**
($X/MW/year + $Y/inspection, or a per-site monthly subscription)
because:
- No SDR / AE team to compensate
- No sales-engineering bandwidth to gate
- Customer self-serves the budget decision
- Founder's time is preserved for product + the 30-min
  founder-direct calls when a customer wants depth

Combined with a **free first inspection** for qualified leads
(narrowly defined to control the funnel), this turns the "we're
small" disadvantage into a sales velocity advantage:
- Cuts time-to-first-paying-customer from quarters → weeks
- Generates real signal data ahead of the Tier-B load test
- Validates pricing model before lock-in

The cost-of-customer-acquisition delta vs Raptor Maps / Sitemark is
real and large.

**Founder-context amendment 2026-06-28**: the platform owner is a
10-year solar field service technician + Part 107 drone pilot with a
substantial industry network. Two consequences for this move:

1. **Cost-to-honor free-first-flight is dramatically lower than
   originally scoped.** Original scoping assumed contractor day-rate
   + travel + drone-fleet capex. Reality: founder flies it himself
   with his own drone — cost reduces to his time + batteries + fuel.
   That means the qualification gate (D3) can be **more generous** than
   originally proposed (e.g., 5 MW floor instead of 10; broader
   geography; substation + solar both qualify).
2. **Lead-gen channel is warm intros, not paid acquisition.** Industry
   contacts from 10 years on the job are the funnel. The pricing page
   doesn't need to compete with Raptor Maps + Sitemark on Google Ads
   spend — it needs to be the page founder sends to a peer over text
   after a "what do you use for inspections these days?" conversation.
   Copy posture changes accordingly: written for a peer, not for
   anonymous-SEO traffic.

## Load-bearing decisions (AskUserQuestion before code)

| # | Decision | Options |
|---|---|---|
| D1 | Pricing model shape | (a) $/MW/year subscription (matches asset-manager budget cadence); (b) $/inspection (matches O&M project cadence); (c) hybrid base+per-inspection; (d) per-site/month (matches SaaS convention but doesn't reflect MW-density variance) |
| D2 | Actual flat-fee numbers (need owner judgment + competitor benchmarks) | $X/MW/yr range + $Y/inspection range — recommend market-comparison research before locking |
| D3 | Free-first-flight qualification gate (RELAXED post-founder-context-amendment given lower cost-to-honor) | (a) Geographic limit (founder's drivable region; e.g., his home state + adjacent); (b) capacity floor (recommend ≥5 MW now; was ≥10 MW pre-amendment); (c) vertical limit (solar + substation only); (d) warm-intro gate (must be a referral from someone in founder's existing network — eliminates SEO-bait noise + concentrates funnel on highest-quality leads); (e) all of the above combined — RECOMMEND (d)+(b)+(c) for first 10-20 leads, relax (d) once N>10 flights done |
| D4 | Pricing page location | (a) Public `/pricing` route accessible without auth; (b) link from landing page footer only; (c) hidden until customer requests it |
| D5 | Pricing transparency on the substation tier specifically? | (a) Same posture as solar (transparent); (b) "contact us for compliance-regulated workflows" (lets us hand-price NERC-CIP customers who pay more); (c) flat-fee with a footnote "compliance services billed separately" |

## PR decomposition

**PR α — public `/pricing` route** (~250 LOC):
- New `app/(marketing)/pricing/page.tsx` with the tier table
- Linkable from landing page hero CTA + footer
- NODE_ENV-gated copy (dev variant shows "[FILL IN]" placeholders;
  prod variant shows the actual prices once D2 resolves)
- Calculator widget: "your portfolio is X MW → annual subscription
  $Y + $Z/inspection assuming N flights/yr"
- 3-4 Playwright tests pinning the tier rendering + calculator math

**PR β — free-first-flight intake form** (~150 LOC):
- New `app/(marketing)/get-started/page.tsx` with a qualification form
  (capacity, vertical, geographic region per D3)
- Backend endpoint `POST /api/v1/leads/free-flight-request` that
  validates + stores the lead + emails the founder
- Rate-limited (using slowapi from Tier-S3 rate-limit work) to
  prevent form-spam from disqualifying real leads
- 4-5 backend tests + 2-3 Playwright tests

**PR γ — pricing-engine in the backend** (~100 LOC, optional):
- `app/services/pricing.py` with `compute_subscription(mw_total,
  inspections_per_year)` matching the public calculator
- Used both by the marketing-page calculator AND for future
  in-app upgrade flows
- 6-8 unit tests pinning the math

**Total arc: ~500 LOC across 3 PRs**, each in the
[[feedback-small-bite-prs]] sweet spot. PR α + β can ship together
if D2 is decided early; PR γ is an internalization PR for when
the marketing calculator outgrows the inline implementation.

## Strategic-direction alignment

- **Priority 1 (solar + substation focus):** D5 lets us differentiate
  pricing posture by vertical
- **Priority 2 (operator UX bar extended to customer transparency):**
  direct — transparent pricing IS a customer-UX item
- **Priority 3 (robust backend):** indirect — PR β reuses Tier-S3
  rate-limiting; the lead-capture endpoint follows the same
  multi-tenant + audit patterns

## Open questions to resolve mid-arc

- Q1: PostHog event taxonomy for the funnel? (`pricing_page_viewed`,
  `calculator_used`, `free_flight_requested`, etc.) — needed for
  the founder to measure CAC actually
- Q2: Does the free-flight lead go into the existing `feedback`
  table or a new `lead` table? Recommend new table for clean
  separation; lead → customer conversion is a separate object lifecycle
- Q3: Should the pricing page link to a sample report PDF? (yes,
  but waits on having a sanitized sample to publish)

## Effort estimate

- **Code:** ~500 LOC across 3 PRs (~3-5 hours total session time)
- **Owner-driven:** 1-2 hours for the 5 AskUserQuestion decisions +
  competitor pricing research for D2
- **Optional follow-on:** sample-report PDF curation (~1 hour)
- **Sequencing:** blocked behind Clerk-prod cutover (need landing
  page + custom domain to feel non-toy); pricing decisions can be
  finalized async during the cutover wait

## Cross-references

- `docs/scoping/customer-onboarding-newcomer-assessment-2026-06-28.md`
  S1.2 (landing page this attaches to)
- `terranova/backend/app/middleware/rate_limit.py` (Tier-S3 rate-limit
  middleware PR β reuses)
- `terranova/backend/app/middleware/audit.py` (audit middleware to
  emit `lead.created` events from PR β)
- Sibling memos: competitive-substation-positioning-2026-06-28.md,
  competitive-el-inspection-arc-2026-06-28.md,
  competitive-managed-services-tier-2026-06-28.md
