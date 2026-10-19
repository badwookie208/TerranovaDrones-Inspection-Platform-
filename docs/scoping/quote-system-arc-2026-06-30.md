# Quote system arc — sales-team-on-site PDF quoting (2026-06-30)

**Status:** ✅ **SHIPPED — arc complete, and then some.** PR α (this memo) + PR β
(backend engine, `app/services/pricing.py` matching D9/D10 exactly, `quote_service.py`,
`quote_pdf.py`, `api/v1/quotes.py`, migration `0010_quotes_tables`) + PR γ
(`/admin/quotes/new`) + PR δ (`/admin/quotes`, `/admin/quotes/[id]`) all built. **Beyond
the original scope:** a customer-facing `/quotes` surface, `use-my-quotes`, a
`/mine/{id}/accept` endpoint and **e-signing** (#361, #382). Backend tests:
`test_quote_service`, `test_quotes_endpoint`, `test_quote_pdf`, `test_quote_esign`.

⚠️ **This status line said "SCOPED … PR β can start immediately" until 2026-08-03** —
long after the code shipped. A stale status line on a merged memo is actively
misleading: the 2026-08-03 platform walkthrough read it, grepped the wrong package
(`tnv/`, the desktop app, rather than `terranova/backend/`), and wrongly reported "there
is no quoting surface at all" as a top-priority gap. **Update the status line when an arc
ships, not later.**

## Why this exists

The competitive-roadmap memo (#228) Move #2 originally scoped PR γ
as an optional "backend pricing engine" — a small internalization of
the public `/pricing` calculator. The field-sales pivot reshapes
PR γ into a **multi-PR arc** with its own lifecycle:

- Sales rep visits the site, gathers vertical-specific data (acreage,
  panel count, vendor mix for solar; bay count, voltage class, NERC CIP
  scope for substation)
- Rep enters data on a tablet-friendly form at `/admin/quotes/new`
- Backend auto-fills a tier-base price from the formula + the rep
  edits line items + can override the total to reflect negotiated
  discounts
- System renders a branded PDF + persists the quote
- Rep downloads the PDF + hands or forwards it to the customer
- Customer receives a professional artifact same-day instead of
  waiting 1-2 days for a back-office quote
- Quote status transitions through `draft → sent → accepted /
  declined / expired` for follow-up tracking

This is **not** the public `/pricing` page (which stays as-is for
peer-of-founder browsing). It is an internal-tool surface for the
sales team. The two surfaces share the pricing formula but serve
different audiences:

- `/pricing` → peer over text after a "what do you use these days?"
  conversation → public, founder-led-discovery posture
- `/admin/quotes/new` → on-site sales artifact → admin-gated,
  negotiation-flexible, persisted

**Founder-context applies:** the platform owner is a 10-year solar
field service technician + Part 107 pilot with a substantial industry
network (per #228 amendment). The "sales team" today is N=1 (founder
himself); future hires come from his network. The form must work on
a tablet because that's what one person can carry to a site.

## Load-bearing decisions (RESOLVED 2026-06-30)

| # | Decision | Resolution |
|---|---|---|
| D1 | Quote creator + surface | **Sales team on-site, mobile/tablet-friendly.** `/admin/quotes/new` is responsive; works on phone + tablet + desktop. Admin role required. |
| D2 | Delivery to customer | **Download-and-hand-off / forward manually.** Sales rep downloads PDF from the admin UI; emails or hands it off themselves. **Zero outbound email infrastructure needed for v1** — eliminates the biggest external-dep risk. Future arc can add automated email delivery once volume warrants. |
| D3 | Pricing inputs scope | **Full estimator** (vertical-specific multi-field forms — see "Quote inputs" below). Out-of-scope-for-v1-tier-pricing was rejected; full estimator is the v1 target. |
| D4 | Persistence | **Yes — `quotes` table with status + expiry.** Status enum (`draft / sent / accepted / declined / expired`); `expires_at` default +60 days. Pairs with future status-transition workflow. |
| D5 | Pricing formula structure | **Hybrid: auto tier-base + editable line items + manual override total.** `quote_line_items` table for the variable part. Tier base is auto-calculated from form inputs; rep can add line items (travel surcharge, multi-year discount, etc.) and override the final total. Matches on-site negotiation reality. |
| D6 | Solar quote inputs | **7 fields:** MW + inspection frequency + travel distance (formula drivers); acreage + panel count + array type + vendor mix (descriptive metadata for PDF, NOT formula drivers). Payload type dropped — see D9. |
| D7 | Substation quote inputs | **6 fields:** substation count + inspection frequency + travel distance (formula drivers); bay count + voltage class + NERC CIP scope (descriptive metadata for PDF, NOT formula drivers — see D10). |
| D8 | Quote expiry default | **60 days.** Configurable per-quote via the form; covers enterprise procurement cycles without being absurdly long. |
| D9 | Solar tier-base formula | 🔴 **SUPERSEDED 2026-08-09 — see D9-B below. The banded `tier_rate(MW)` in this row is no longer the formula.** ~~REVISED 2026-06-30 evening~~ after a Raptor-Maps-CEO-perspective competitive-pricing review. **`tier_base = (MW × $6 × years) + (inspections × tier_rate(MW)) + travel_surcharge`** where `tier_rate(MW)` = `$2,800` (<10 MW) / `$2,200` (10-50) / `$1,800` (50-100) / `$1,500` (100-250) / `$1,200` (250+); and `travel_surcharge` = `$0` (<50 mi) / `$500` (50-200) / `$1,000` (200-500) / `$1,000 + $0.50/mi over 500` (long-haul). **Original D9 (flat $4/MW/yr + $1,500/inspection) was leaving real money on big sites** (100MW+ customer paid the same as a 5MW rooftop) **and barely covering mobilization on small ones**. Volume discount on big sites + small-site premium reflect that flight-day + analysis cost is mostly fixed. ⚠️ **CORRECTION 2026-08-09:** this row previously claimed the result was *"still 50-70% under Raptor Maps' implied $/MW platform fee and well under Heliolytics' premium tier"*. **Raptor Maps publishes no pricing at all** (enterprise custom quote — verified against their own site and third-party reviews), so there was no implied fee to be under; the sibling claim in `app/services/pricing.py` cited "~$1.50-3.00/MW", roughly **100× below** the only public datapoint found (a 2022 forum post: $300 minimum on a 2 MWdc array ≈ $150/MW one-time). Published industry surveys — vendor content marketing, so directional only — put utility-scale full-service aerial thermal at **~$300-500/MW**, with ~$150/MW as the floor for large repeat contracts. 🔴 **Consequence, still OPEN:** because the per-inspection fee is flat per SITE, effective price is ~$566/MW at 5 MW but ~$21/MW at 100 MW and ~$8/MW at 500 MW (1 inspection/yr) — above ~25 MW that is under every published floor. The discount depth was set against the bad anchor and **has not been re-decided by the owner**. Payload type, array type, vendor mix do NOT enter the formula — handled as descriptive metadata + optional line items (special payload becomes a quick-add line-item template). |
| D10 | Substation tier-base formula | **`tier_base = $2,400 (annual platform fee) + (substations × inspections × $3,500) + travel_surcharge`** with the same travel-surcharge brackets as solar (including the long-haul tail added in the 2026-06-30 evening revision). Matches the public `/pricing` tier exactly. Bay count, voltage class, NERC CIP scope, UV corona do NOT enter the formula — all handled as descriptive metadata + quick-add line-item templates rep adds per-quote. Rationale: founder doesn't have firm pricing for voltage tiers / NERC CIP brackets / per-bay multipliers yet; line-item flexibility lets reps quote each deal appropriately while quote-list data (PR δ) accumulates pricing signal. **Confirmed unchanged in the 2026-06-30 evening pricing revision** (Raptor Maps doesn't have a real substation product so there's no competitive anchor to design against; stay flat until customer feedback shapes the formula). Tighten formula in a future arc once patterns emerge. |
| D9-B | **Solar formula, 2026-08-09 revision** (CURRENT shape; ⚠️ the 250+ bracket is **$60** since 2026-10-19 — see [`screening-price-2026-10-19.md`](screening-price-2026-10-19.md); the `$30/MW (250+)` below is the 2026-08-09 value) | **`tier_base = (MW × $6 × years) + (inspections × per_inspection(MW)) + travel_surcharge`** where **`per_inspection(MW) = max($2,800, $1,200 + marginal_mw_charge(MW))`** and `marginal_mw_charge` uses **MARGINAL** brackets — each rate applies only to the MW *inside* its band, like tax brackets: `$160/MW` (first 10) / `$100/MW` (10-50) / `$70/MW` (50-100) / `$45/MW` (100-250) / `$30/MW` (250+). Travel brackets and D10 (substation) unchanged. 🔴 **Two problems fixed at once.** (1) **The banded model was NON-MONOTONIC** — because the fee was flat per SITE and stepped DOWN at each boundary, a 10.1 MW site billed **$599 less** than a 9.9 MW one, and likewise at 50/100/250 MW. Growth reduced the bill, and the public `/pricing` table advertised it. Marginal brackets are monotonic *by construction*, not by picking agreeable numbers. (2) **Effective $/MW collapsed with size** (~$566/MW at 5 MW → ~$21 at 100 MW → ~$8 at 500 MW), far under every published floor. Now ~$406 / ~$109 / ~$55. **Owner decision 2026-08-09** — scenario B of three modelled options (A conservative / B moderate / C market-floor). Chosen because it leaves the existing small-mid book near-unchanged (~1.4×) while roughly 6× on utility-scale, so it does not require renegotiating current customers. ⚠️ **The $2,800 minimum is load-bearing**: without it the marginal build-up would have made sub-10 MW sites *cheaper* (a 2 MW site $2,812 → ~$1,532), cutting the price of the one segment already inside the published band. It binds only under 10 MW and joins continuously there (`$1,200 + 10 × $160 = $2,800`), so it does not reintroduce a step. **Volume discount survives** — 250 MW+ still prices under the published floor. |
| D11 | Legal posture on the quote document | **Path A: lean quote + separate MSA.** Quote terms section carries one line referencing a Master Services Agreement to be signed pre-first-inspection. MSA template is a separate future arc — covers limitation of liability cap, inspection-completeness disclaimer, payment terms, cancellation/reschedule policy, data ownership, insurance reference, force majeure, mutual indemnification, governing law. Resolved 2026-06-30 evening via legal-rep-perspective review. Rationale: quotes are sales documents — should sell. Packing legalese into the quote scares peer-of-founder leads. Sign MSA once per customer at onboarding; quote stays clean. |

## Quote workflow (sales-rep lifecycle)

```
1. Sales rep visits site
2. Rep opens /admin/quotes/new on tablet
3. Rep picks vertical → form shows solar OR substation inputs
4. Rep fills required inputs
5. System auto-computes tier-base price from formula (PR β logic)
6. Rep reviews + edits/adds line items (e.g. "$400 travel", "-10% multi-year")
7. Rep overrides total if negotiated
8. Rep adds customer info (name, email, company, location)
9. Rep clicks "Save & generate PDF"
10. Backend persists quote (status=draft) + renders PDF + uploads to S3
11. Rep downloads PDF from quote detail page
12. Rep hands or emails PDF to customer manually
13. Rep marks quote sent (status=draft → sent)
14. Later: rep marks accepted/declined when customer responds
```

## Data model (PR β)

**Migration 0010** adds two tables:

### `quotes`
- `id` BIGSERIAL primary key
- `created_at`, `updated_at` (timezone-aware)
- `created_by` FK `users.id` ON DELETE SET NULL (sales rep)
- `customer_name` TEXT
- `customer_email` TEXT (no FK — customer may not be an Organization yet)
- `customer_company` TEXT NULL
- `customer_location` TEXT
- `vertical` TEXT (`solar` / `substation`)
- `inputs` JSONB (vertical-specific input snapshot per D6/D7)
- `tier_base_amount_usd` NUMERIC(12,2) (auto-computed; immutable record of what the formula said)
- `total_amount_usd` NUMERIC(12,2) (final negotiated total; may differ from tier_base + line_items if rep overrode)
- `status` ENUM (`draft` / `sent` / `accepted` / `declined` / `expired`) default `draft`
- `expires_at` TIMESTAMPTZ (default `created_at` + 60 days; configurable per-quote)
- `pdf_s3_key` TEXT NULL (populated post-render)
- `notes` TEXT NULL (internal sales notes; not in PDF)

Indexes: `(status, created_at DESC)`, `(customer_email)`, `(expires_at)` for the soon-to-expire query.

### `quote_line_items`
- `id` BIGSERIAL primary key
- `quote_id` FK `quotes.id` ON DELETE CASCADE
- `position` INT (display order)
- `label` TEXT (e.g. "Travel surcharge", "Multi-year discount")
- `amount_usd` NUMERIC(12,2) (positive for charges, negative for discounts)
- `created_at`

Index: `(quote_id, position)`.

## Pricing formula structure (PR β)

Hybrid per D5. Two layers:

### Layer 1: tier-base auto-calculation (immutable per quote)

`compute_tier_base(vertical, inputs) → Decimal`

Formulas locked per D9 (solar) + D10 (substation):

**Solar (REVISED 2026-06-30 evening):**
```python
tier_base = (mw * 6 * years) + (inspections * tier_rate(mw)) + travel_surcharge(miles)

def tier_rate(mw: float) -> int:
    if mw < 10:    return 2800   # < 10 MW
    if mw < 50:    return 2200   # 10-50 MW
    if mw < 100:   return 1800   # 50-100 MW
    if mw < 250:   return 1500   # 100-250 MW
    return 1200                  # 250+ MW (utility-scale floor)

def travel_surcharge(miles: int) -> int:
    if miles < 50:   return 0
    if miles <= 200: return 500
    if miles <= 500: return 1000
    return 1000 + (miles - 500) * 0.5   # long-haul tail
```

**Substation:**
```python
tier_base = 2400 + (substations * inspections * 3500) + travel_surcharge(miles)
# travel_surcharge() same as solar
```

Both formulas match the public `/pricing` page tiers — internal
quotes are not more expensive than the public anchor for the
formula portion (line items + overrides may diverge per deal).

### Layer 2: line items + override (rep-driven)

Rep adds zero-or-more `quote_line_items` (positive charges, negative
discounts). Final `total_amount_usd` field is independently editable
— the system does NOT enforce `total = tier_base + sum(line_items)`.
This gives the rep room to negotiate without fighting the formula.
PDF shows the breakdown (tier base + each line item + override
delta if any) so the customer sees what they're getting.

### Quick-add line-item templates (PR γ)

The form's line-item editor surfaces these as one-tap shortcuts so
the rep doesn't retype the label every time:

**Solar:**
- Special payload (UV / multispectral / LIDAR) — $ entered per-quote
- Multi-year discount — % or $ entered per-quote
- Expedited turnaround — $ entered per-quote

**Substation:**
- NERC CIP compliance overhead (any classification) — $ per-quote
- UV corona inspection add-on — $ per-quote
- HV / EHV voltage premium — $ per-quote
- Per-bay multiplier (when >N bays warrant) — $ per-quote
- Multi-year discount — % or $ per-quote
- Expedited turnaround — $ per-quote

Labels are pinned in `app/services/pricing.py::QUICK_ADD_TEMPLATES`
so PR γ frontend reads them via an endpoint or constant; future
adjustments touch one file.

## PR decomposition

**Total arc ~2400-3100 LOC across 4 PRs**, each in the
[[feedback-small-bite-prs]] sweet spot.

**PR α (this memo) — scoping** (~300 LOC docs):
- This file
- No code; docs-only via the `docs-only.yml` workflow
- Merges immediately after owner sign-off

**PR β — backend quotes engine + PDF render** (~700-900 LOC):
- Migration 0010 (`quotes` + `quote_line_items`)
- `Quote` + `QuoteLineItem` SQLAlchemy models
- `QuoteCreate` / `QuoteRead` / `QuoteList` / `QuoteUpdate` schemas
- `app/services/quote_service.py` — CRUD + status transitions + expiry check
- `app/services/pricing.py` — `compute_tier_base()` per-vertical formula
- `app/services/quote_pdf.py` — WeasyPrint render reusing
  `inspection_report.html` infra (new `quote.html` template + CSS)
- S3 upload of rendered PDF
- New router `app/api/v1/quotes.py`:
  - `POST /api/v1/quotes` (admin role)
  - `GET /api/v1/quotes` (admin role; paginated; filter by status)
  - `GET /api/v1/quotes/{id}` (admin role)
  - `GET /api/v1/quotes/{id}/pdf` (admin role; signed S3 URL or stream)
  - `PATCH /api/v1/quotes/{id}` (admin role; status / line items / notes)
- `KNOWN_ISOLATION_COVERED` extended (quotes are admin-cross-org-by-design like `/leads`)
- ~20-25 backend tests (service + endpoint + PDF render smoke)

**PR γ — tablet-friendly quote creation form** (~600-800 LOC):
- `/admin/quotes/new` page (responsive: phone / tablet / desktop)
- Vertical picker → swaps between solar form (8 fields per D6) and substation form (6 fields per D7)
- Line-item editor (add / edit / delete / reorder rows)
- Live preview of tier-base + sum + override delta
- Customer-info section
- Submit → save quote + render PDF + redirect to detail page
- New `useCreateQuoteMutation` + supporting hooks
- 5-7 Playwright tests covering vertical-swap, line-item edit, total-override, submit-and-render

**PR δ — admin quote list + status workflow** (~500-700 LOC):
- `/admin/quotes` list view (table: customer, vertical, total, status, expires_at, created_by)
- Status filter (dropdown matching the enum)
- Sort by created_at desc default
- Per-row actions: view detail, download PDF, mark sent/accepted/declined
- `/admin/quotes/[id]` detail view (full quote breakdown + PDF download)
- Expiry warning badge for quotes within 7 days of expiry
- Sidebar "Quotes" entry (admin-only via the `roles: ['admin']` pattern from #176)
- 4-5 Playwright tests

## Strategic-direction alignment (per [`strategic-direction-2026-06-23.md`](strategic-direction-2026-06-23.md))

- **Priority 1 (solar + substation focus):** direct — vertical-specific input forms (D6 + D7) make the form actively better for the two focus verticals; methane / agriculture not represented
- **Priority 2 (fresh-hire operator UX bar):** direct — D1's tablet-friendly form means a sales hire with zero CLI experience can produce a quote on-site; the alternative (operator-Qt-app quote tool) would have violated this priority
- **Priority 3 (robust backend):** direct — full multi-tenant + audit + admin-role gating; reuses existing patterns from leads (#235), audit-arc (#168), users/me (#176)

**Anti-priority check:**
- No new methane/agriculture surfaces ✅
- No CLI-only surface ✅ (no operator Qt app or `tnv` CLI involvement)
- No env-var burden on operator ✅
- No deferred backend invariants ✅

## Open questions to resolve mid-arc

**Q1 ✅ RESOLVED:** Solar tier-base formula locked in D9.

**Q2 ✅ RESOLVED:** Substation tier-base formula locked in D10
(simplified to match public `/pricing` tier; surcharges handled as
quick-add line items until real pricing data accumulates).

**Q3 (BLOCKS PR γ): customer-info field set.** Strawman: name + email
+ company + location. Need anything else for v1? (phone, billing
address, PO number, accounting contact?) Cheap to add later.

**Q4 (defers to PR δ): expiry-warning threshold.** 7 days is a
strawman; founder may want different cadence (3-day urgent vs 14-day
proactive). Cheap to change.

**Q5 (defers post-arc): quote → contract → invoice handoff.** Once
a customer says "accepted," what's next? Manual contract / Stripe
invoice / handshake-and-fly? Out of arc scope but worth flagging
now so PR δ's accepted-state UX leaves room. **D11 partially closes
the contract half**: the MSA arc (separate, future) standardizes
the contract step. Invoice flow remains open.

**Q6 (defers post-arc): /get-started form disposition.** Now that
field-sales is the primary funnel, is the web form
(a) kept as inbound backup,
(b) routed to "request a site visit" instead of "request free flight,"
(c) deprecated entirely?
Default in this arc: leave as-is. Decide post-arc once first quotes
flow through.

**Q7 (defers post-arc): substation pricing-formula tightening.**
D10 deliberately keeps substation simple (matching public tier) with
voltage / NERC CIP / per-bay surcharges as line items rather than
formula. Once 10-20 substation quotes have flowed through PR δ's
list view, patterns should emerge — at that point a follow-up arc
can lock in per-voltage-band tiers + NERC CIP brackets + bay
multipliers with real data anchors.

## Effort estimate

- **Code:** ~2400-3100 LOC across 4 PRs (~12-20 hours session time depending on PDF template polish)
- **Owner-driven:** ✅ Q1+Q2 resolved this session; no further input needed to start PR β
- **Owner-driven (one-time):** PDF template visual review on first PR β draft (logo placement, line-item formatting, footer disclaimer — same review surface as inspection-report.html)
- **Sequencing:** PR α merges standalone (this memo); PR β starts once Q1+Q2 answered; PR γ depends on PR β endpoints; PR δ depends on PR γ for the create flow but PR δ list view could ship parallel to γ if needed

## Cross-references

- `docs/scoping/competitive-pricing-transparency-2026-06-28.md` —
  Move #2 parent memo; this arc supersedes its PR γ (optional pricing
  engine) with a full multi-PR arc
- `docs/scoping/competitive-differentiation-roadmap-2026-06-28.md` —
  needs update post-arc to reflect funnel pivot (field-sales primary,
  web-form secondary)
- `terranova/backend/app/services/pdf_renderer.py` +
  `terranova/backend/app/templates/inspection_report.html` —
  WeasyPrint infra PR β reuses
- `terranova/backend/app/api/v1/leads.py` — admin-cross-org-by-design
  precedent PR β mirrors
- `terranova/frontend/src/components/sidebar.tsx` —
  `roles: ['admin']` pattern PR δ reuses for the Quotes nav entry
- `terranova/backend/tests/test_multi_tenant_isolation.py` —
  `KNOWN_ISOLATION_COVERED` precedent PR β extends
