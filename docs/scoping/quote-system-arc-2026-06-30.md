# Quote system arc — sales-team-on-site PDF quoting (2026-06-30)

**Status:** SCOPED. 4 load-bearing decisions resolved via AskUserQuestion;
pricing-formula specifics deferred to PR β. PR α (this memo) ready to
merge; PR β unblocked once founder fills the pricing-formula stubs in
the open-questions section.

**Source analysis:** session-level pivot 2026-06-30. Move #2 PR β
(`/get-started` lead-intake form at #235) shipped on the assumption
that the funnel was inbound-web. Founder reframed: **leads and sales
are acquired by team on the ground during site visits**, not via the
web form. The `/get-started` form becomes a secondary backup channel
for inbound web traffic; the primary funnel is now field-sales.

A quoting workflow is the missing piece. Without it the sales team
returns from a site visit with notes but no professional artifact to
hand the customer. PDF-quote-on-tablet closes that gap.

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
| D6 | Solar quote inputs | **Standard set (8 fields):** acreage, panel count, MW, inspection frequency, payload type (M3T / H30T), travel distance (miles), array type (tracker / fixed), vendor mix (single / multi). |
| D7 | Substation quote inputs | **Standard set (6 fields):** bay count, voltage class, inspection frequency, NERC CIP scope (none / CEII / BCSI), UV corona add-on (yes / no), travel distance (miles). |
| D8 | Quote expiry default | **60 days.** Configurable per-quote via the form; covers enterprise procurement cycles without being absurdly long. |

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

Inputs per D6 (solar) or D7 (substation). Formula stubs **OPEN
QUESTIONS** below — founder fills before PR β starts implementation.

### Layer 2: line items + override (rep-driven)

Rep adds zero-or-more `quote_line_items` (positive charges, negative
discounts). Final `total_amount_usd` field is independently editable
— the system does NOT enforce `total = tier_base + sum(line_items)`.
This gives the rep room to negotiate without fighting the formula.
PDF shows the breakdown (tier base + each line item + override
delta if any) so the customer sees what they're getting.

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

## Strategic-direction alignment (per `strategic-direction-2026-06-23.md`)

- **Priority 1 (solar + substation focus):** direct — vertical-specific input forms (D6 + D7) make the form actively better for the two focus verticals; methane / agriculture not represented
- **Priority 2 (fresh-hire operator UX bar):** direct — D1's tablet-friendly form means a sales hire with zero CLI experience can produce a quote on-site; the alternative (operator-Qt-app quote tool) would have violated this priority
- **Priority 3 (robust backend):** direct — full multi-tenant + audit + admin-role gating; reuses existing patterns from leads (#235), audit-arc (#168), users/me (#176)

**Anti-priority check:**
- No new methane/agriculture surfaces ✅
- No CLI-only surface ✅ (no operator Qt app or `tnv` CLI involvement)
- No env-var burden on operator ✅
- No deferred backend invariants ✅

## Open questions to resolve mid-arc

**Q1 (BLOCKS PR β): Solar tier-base formula.** What's the formula?
Founder input needed. Strawman starting point from #234's public
tiers ($4/MW/yr + $1500/inspection) is just two of the 8 inputs;
need to know how the other 6 affect price:

- **Payload type (M3T vs H30T):** flat $X premium for H30T? Or %?
- **Travel distance:** $/mile beyond X-mile free zone? Tiered?
- **Tracker vs fixed:** flight-time multiplier (e.g. tracker × 1.2)?
- **Vendor mix (single vs multi):** QC-overhead surcharge?
- **Acreage vs panel count:** which one drives the tier band (or both)?

Recommend: founder pastes his actual current pricing thinking; I
translate to formula + add unit tests during PR β.

**Q2 (BLOCKS PR β): Substation tier-base formula.** Same shape:

- **Bay count:** $/bay base?
- **Voltage class:** transmission-HV multiplier vs distribution-MV?
- **NERC CIP scope:** none / CEII / BCSI surcharge brackets?
- **UV corona add-on:** flat $X per inspection?
- **Travel distance:** same as solar?

**Q3 (BLOCKS PR γ): customer-info field set.** Strawman: name + email
+ company + location. Need anything else for v1? (phone, billing
address, PO number, accounting contact?)

**Q4 (defers to PR δ): expiry-warning threshold.** 7 days is a
strawman; founder may want different cadence (3-day urgent vs 14-day
proactive). Cheap to change.

**Q5 (defers post-arc): quote → contract → invoice handoff.** Once
a customer says "accepted," what's next? Manual contract / Stripe
invoice / handshake-and-fly? Out of arc scope but worth flagging
now so PR δ's accepted-state UX leaves room.

**Q6 (defers post-arc): /get-started form disposition.** Now that
field-sales is the primary funnel, is the web form
(a) kept as inbound backup,
(b) routed to "request a site visit" instead of "request free flight,"
(c) deprecated entirely?
Default in this arc: leave as-is. Decide post-arc once first quotes
flow through.

## Effort estimate

- **Code:** ~2400-3100 LOC across 4 PRs (~12-20 hours session time depending on PDF template polish)
- **Owner-driven:** ~1-2 hours for Q1+Q2 pricing-formula answers (the only PR-β blocker); the form-shape decisions are locked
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
