# MSA template arc — signed Master Services Agreement before first inspection (2026-06-30 evening)

**Status:** SCOPED. 4 load-bearing decisions resolved via AskUserQuestion.
PR α (this memo) ready to merge. **PR β.1 BLOCKED on Q1**: founder
needs to provide the v1 MSA legal text (attorney-reviewed) before
backend can store + render it. PR β.2 / β.3 / γ unblocked after β.1.

**Source:** legal-rep-perspective review during the 2026-06-30 evening
roleplay session that produced PR #242 (D11 Path A — quote terms grew
a single-line MSA reference: *"This quote is subject to the terms of
our Master Services Agreement, which will be sent for signature prior
to first inspection."*). That reference points at an MSA that doesn't
exist yet. This arc builds it.

## Why this exists

D11 in the quote arc memo locked **Path A: lean quote + separate MSA**
on the rationale that quotes are sales documents (should sell, not
scare peer-of-founder leads with legalese). The MSA is where the real
legal terms live:

- **Limitation of liability cap** (without this, a customer could sue
  for consequential damages on a missed-defect claim — "you missed a
  hotspot that caused a fire, pay us $5M")
- **Disclaimer of inspection completeness** (aerial thermal imaging
  is point-in-time + not exhaustive of all defects)
- **Payment terms** (Net 30 / Net 60 / pre-pay split — TBD by founder)
- **Cancellation / reschedule policy** (customer cancels day-of after
  mobilization; what fee applies)
- **Data ownership** (Terranova retains license to anonymized imagery
  for ML / model improvement; customer owns the raw data)
- **Insurance reference** (Terranova carries $X commercial drone
  liability — proof on request)
- **Force majeure** (weather, TFR, customer site-access delays — no
  Terranova liability)
- **Mutual indemnification** (each party for own negligence; customer
  for undisclosed site hazards)
- **Governing law + venue** (founder's home state — TBD)
- **Confidentiality** (load-bearing for NERC CIP substation work
  where BCSI requires it regardless)
- **Independent contractor language** (Terranova is contractor;
  customer is principal; no employment relationship)

Without a signed MSA, the founder is one missed-defect insurance
claim away from losing the company. With it, liability is capped at
the fees paid + the relationship is on a defensible footing.

## Workflow

```
1. Customer signs up (Organization created in SaaS)
2. OR: rep creates quote for new customer (Organization exists but
       MSA not signed)
3. Customer wants to accept a quote → backend blocks the
   draft→sent→accepted transition
4. Admin clicks "Send MSA for signature" on the customer's org page
5. Backend renders MSA PDF (current canonical version) + admin emails
   it to the customer (manually for v1; automation later)
6. Customer prints / signs / scans / emails back
7. Admin clicks "Mark MSA signed" on the customer's org page +
   uploads the signed PDF
8. Backend writes Organization.signed_msa_at + signed_msa_version +
   signed_msa_pdf_s3_key
9. Quote can now transition draft → sent → accepted; first inspection
   can be scheduled
10. Subsequent quotes for the same customer flow without re-signing
    (unless we publish a new MSA version + ask them to re-sign)
```

For grandfathered customers (e.g. the founder's first hand-shake
deals before this arc), admin can use the "Skip MSA gate" override
button — logged in audit_log so the bypass is traceable.

## Load-bearing decisions (RESOLVED 2026-06-30 evening)

| # | Decision | Resolution |
|---|---|---|
| D1 | Customer model — where does signed-MSA state live? | **Extend `organizations` table with MSA columns** (`signed_msa_at TIMESTAMPTZ NULL`, `signed_msa_version VARCHAR(32) NULL`, `signed_msa_pdf_s3_key TEXT NULL`). One signed MSA per SaaS account; covers all quotes for that org. Zero new tables (besides versioning lookup). Field-sales-acquired customers eventually create an Organization to access the dashboard. |
| D2 | Signing mechanism | **Email-attach + reply-with-signed-PDF for v1.** Backend renders MSA PDF → admin downloads + emails to customer → customer prints/signs/scans → emails back → admin uploads signed PDF via "Mark MSA signed" button. Zero vendor integration. $0/mo. Upgrade to DocuSign (~$45/mo basic) once volume justifies. |
| D3 | Enforcement gate | **Hard gate on quote `sent → accepted` transition with admin override.** Backend blocks the PATCH that moves status to accepted if `customer-org.signed_msa_at IS NULL`. Admin can override via a "Skip MSA gate" button (logged in audit_log). Gate sits on quote-status-transition because that's the commitment moment in our current flow (we don't have separate inspection-scheduling UX yet). |
| D4 | Versioning strategy | **Versioned canonical** — single MSA template stored as versions (v1, v2, ...). Each customer's `signed_msa_version` records which version they signed. Updating terms publishes v2; existing v1 customers stay grandfathered until they re-sign. Backend stores active version in a new `msa_versions` table; current-version lookup returns the latest published. |

## Data model (PR β.1)

**Migration 0011** adds:

### `organizations` (columns added)
- `signed_msa_at` TIMESTAMPTZ NULL
- `signed_msa_version` VARCHAR(32) NULL
- `signed_msa_pdf_s3_key` TEXT NULL

Index on `signed_msa_at` for the "orgs without MSA" admin dashboard query.

### `msa_versions` (new table)
- `version` VARCHAR(32) PRIMARY KEY (e.g. "v1", "v1.1", "v2")
- `published_at` TIMESTAMPTZ NOT NULL
- `terms_markdown` TEXT NOT NULL (the legal text — Jinja-templatable for customer-specific substitutions like `{{ customer.name }}`)
- `is_current` BOOLEAN NOT NULL (only one row TRUE at a time; enforced by partial unique index)
- `created_at`, `created_by` FK users.id ON DELETE SET NULL

Seed migration 0011 with v1 carrying placeholder text + an inline
`-- TODO: replace with attorney-reviewed legal terms before pilot`
comment. Owner replaces post-PR-β.1.

### Backend service shape (PR β.1)

`app/services/msa_service.py`:
- `async def get_current_msa_version(session) -> MSAVersion` — returns the row where `is_current=True`
- `async def mark_organization_msa_signed(session, org_id, version, pdf_s3_key, signed_by) -> Organization`
- `async def organization_has_signed_msa(session, org_id) -> bool` — used by quote-status-transition gate
- `async def find_organization_by_customer_email(session, email) -> Organization | None` — fuzzy lookup for the quote→org binding

`app/services/msa_pdf.py` (PR β.2):
- `build_msa_view_model(organization, customer_info, version) -> dict`
- `render_msa_pdf(organization, version, customer_info, *, writer=None) -> bytes`

### Quote status gate (PR γ)

Extend `app/services/quote_service.py::update_quote` — when payload
includes `status="accepted"`:
1. Look up `Organization` matching `quote.customer_email` (via
   `find_organization_by_customer_email`)
2. If no org found → reject with 409 + helpful error ("customer hasn't
   signed up yet; create an account first")
3. If org found + `signed_msa_at IS NULL` → reject with 409 + error
   ("MSA not signed; send for signature via /admin/customers/{id}")
4. Admin override: `payload.skip_msa_gate=True` bypasses + writes
   audit_log entry `quote.msa_gate_overridden`

### Admin UI (PR β.3)

- `/admin/customers` list view (= `/admin/organizations`): shows all
  orgs with columns Org name, primary contact, signed MSA badge
  (✅ vN / ⚠️ unsigned), users count
- `/admin/customers/[id]` detail: org info + MSA section with current
  state + "Download MSA draft" button + "Mark MSA signed (upload
  signed PDF)" button + version history if re-signed
- Reuses sidebar role-gating from #176 (admin-only)

## PR decomposition

**Total arc ~2400-3000 LOC across 4 PRs.**

**PR α — scoping memo** (this file, ~300 LOC docs):
- Merges immediately after owner sign-off

**PR β.1 — backend MSA schema + service** (~600 LOC):
- Migration 0011 (organizations columns + msa_versions table)
- Organization model updates + MSAVersion model
- `app/services/msa_service.py`
- `app/schemas/msa.py` (MSAVersionRead, MarkSignedPayload)
- `POST /api/v1/organizations/{id}/msa/mark-signed` admin endpoint
  (multipart upload for the signed PDF)
- `GET /api/v1/organizations/{id}/msa/status` admin endpoint
- KNOWN_ISOLATION_COVERED extended
- Tests
- **BLOCKED on Q1** until founder provides v1 MSA legal text

**PR β.2 — MSA WeasyPrint template + render** (~500 LOC):
- `app/reporting/templates/msa.html` + `msa.css`
- `app/services/msa_pdf.py` (mirrors `quote_pdf.py` pattern)
- `GET /api/v1/organizations/{id}/msa/draft.pdf` admin endpoint
  (renders the current MSA for download + manual email)
- Tests (stub-writer pattern for CI)

**PR β.3 — Admin customer UI + MSA management** (~700 LOC):
- `/admin/customers` list view + `/admin/customers/[id]` detail
- Sidebar entry "Customers" admin-only (between Audit log + Quotes)
- `useOrganizationsListQuery` + `useMarkMSASignedMutation` hooks
- File-upload flow for the signed PDF
- Playwright tests

**PR γ — Hard-gate on quote acceptance + admin override** (~400 LOC):
- Service-layer check in `quote_service.update_quote`
- Frontend UX in `/admin/quotes/[id]`: when MSA blocks, show
  inline error + "Send MSA first" link to `/admin/customers/[id]`
- Admin-override button on the detail page (logged to audit_log)
- Tests covering all 4 paths (no org / org no MSA / signed / override)

## Strategic-direction alignment

- **Priority 1 (solar + substation focus):** indirect — MSA enables
  enterprise solar + NERC CIP substation customers to onboard
  formally; both require contract-on-file
- **Priority 2 (operator UX bar):** N/A — admin workflow, not
  operator workflow
- **Priority 3 (robust backend):** direct — multi-tenant + audit-log
  integration + admin-role-gated endpoints follow established
  patterns; signed-MSA enforcement is exactly the kind of
  load-bearing backend invariant we don't want to defer

## Open questions to resolve mid-arc

**Q1 (BLOCKS PR β.1): MSA legal text.** Founder needs to provide
the v1 MSA terms — attorney-reviewed. The legal-rep-perspective
review in the 2026-06-30 evening session was illustrative, NOT
actionable legal advice. v1 needs an actual attorney's draft.

Recommend approach:
1. Founder briefs an attorney (1-hour consult) with the 11 categories
   from "Why this exists" above
2. Attorney drafts v1 in markdown (the format we'll store + render)
3. Founder pastes into the migration seed
4. PR β.1 ships

Cost: $300-800 for a 1-hr consult + draft.

**Q2 (BLOCKS PR γ): quote → organization email-binding.** Quote has
`customer_email` string; Organization has Users with emails. Lookup
strategy:

Option A — match against any `User.email` in the org (any user with
this email = customer's org). Simple but multi-tenant edge: same
email could match users in two different orgs (rare but possible).

Option B — match against a new `Organization.primary_contact_email`
column. Cleaner. Requires another migration + seed-existing-orgs
backfill.

Recommend B (cleaner + auditable). Resolve in PR γ.

**Q3 (defers to PR β.3): admin UI placement.** Add a top-level
"Customers" sidebar entry between Audit log + Quotes, OR fold the
MSA management into existing Settings? Recommend top-level entry
since this is a daily-driver workflow during ramp.

**Q4 (defers post-arc): MSA version-bump notification flow.** When
we publish v2, do existing v1-signed customers get auto-emailed to
re-sign? Or only on next quote acceptance? Out of arc scope; PR β.1's
versioning model supports either.

**Q5 (defers post-arc): customer self-serve sign flow.** Currently
admin uploads the signed PDF. Could ship a customer-facing page
where they upload directly. Worth it once N customers > 5.

**Q6 (defers post-arc): DocuSign upgrade path.** v1 is
email-attach + manual upload. When volume warrants, swap the
admin "Mark MSA signed" upload button for a "Send via DocuSign"
flow. Same Organization columns; different signing mechanism.
Cost: $45-180/mo + ~200 LOC integration.

**Q7 (defers post-arc): invoice handoff.** Once a customer signs
MSA + accepts a quote, the inspection happens, then we invoice.
Stripe? Manual? Out of MSA arc scope.

## Effort estimate

- **Code:** ~2200-2700 LOC across PRs β.1 + β.2 + β.3 + γ (~10-16
  hours session time depending on PDF template polish)
- **Owner-driven:** 1-2 hours for attorney consult + Q1 legal text
  delivery (Q1 is the only PR-β.1 blocker; other Qs resolve mid-arc)
- **Owner-driven (per quote):** ~5 min per customer once MSA is in
  place — admin downloads draft + emails + receives signed back +
  uploads. Linear with customer count until DocuSign upgrade
- **Sequencing:** PR α merges standalone; PR β.1 starts once Q1
  answered; PR β.2 / β.3 / γ can pipeline after β.1; no stacked-PR
  hazard between them since they touch different files

## Cross-references

- `docs/scoping/quote-system-arc-2026-06-30.md` — D11 created the
  MSA reference line in `quote.html`; this arc builds what that line
  references
- `terranova/backend/app/reporting/templates/quote.html` — currently
  references MSA in its terms section; render flow inspired the
  `msa.html` + `msa.css` shape proposed here
- `terranova/backend/app/services/quote_service.py::update_quote` —
  PR γ extends with the MSA gate check
- `terranova/backend/tests/test_multi_tenant_isolation.py` —
  `KNOWN_ISOLATION_COVERED` extended with new MSA endpoints
- `terranova/frontend/src/components/sidebar.tsx` — extends with
  "Customers" entry (admin-only) per Q3
- `docs/scoping/competitive-pricing-transparency-2026-06-28.md` —
  the original transparency thesis; MSA is the legal layer that lets
  the transparency posture survive a real customer dispute
