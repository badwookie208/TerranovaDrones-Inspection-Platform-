# Customer Onboarding Process (SOP)

The end-to-end workflow for bringing a new customer from first contact to first
delivered inspection report. Designed for Terranova's solo operator / small-team
phase — one person can run this whole process; nothing requires a dedicated
salesperson or back-office.

**Time investment per customer**: ~4 hours of work spread across 2–3 weeks of calendar time.

---

## Phase 1 — Qualification (60 min total)

### 1.1 First-call (30 min)
**Owner:** Onboarding lead
**Input:** Inbound lead, referral, or outbound contact
**Output:** Go / no-go decision

Questions to answer:
- Do they have an inspection need in the next 90 days? (If no — drop into nurture.)
- Site portfolio in the 50–500 MW range? (Our sweet spot. Outside this, decide case-by-case.)
- Is the buying decision driven by speed / ownership / price / service? (One of those four — if it's "we just want the cheapest possible," walk away.)
- Are they comparing against Raptor Maps / Above / Sitemark? (Good — we can win these.)
- Any deal-killers: data residency, contract structure, indemnification language they need?

**Disqualify if:**
- < 5 MW total portfolio (residential / small C&I — wrong customer)
- Requires SaaS portal access for asset managers (Raptor's strength — concede the deal)
- Insists on 14-day or longer turnaround as a contractual requirement (no margin in that — we win on speed)

### 1.2 Proposal (30 min to write)
**Owner:** Onboarding lead
**Input:** Notes from first call
**Output:** Proposal PDF in customer's email

Standard proposal structure (template in `docs/proposal-template.md` — TODO):
1. Site list + inspection scope
2. Deliverables bundle (point to our sample report)
3. Pricing — flat per-inspection
4. SLA — same-day field, 48-hour polished
5. Data ownership clause — they own the raw GeoTIFF / KML / CSV
6. MSA reference or standard terms

---

## Phase 2 — Contracting (varies, typically 1–2 weeks)

### 2.1 MSA / NDA
Customer-driven cadence. We accept their MSA template by default; negotiate
exceptions only on:
- Data ownership (must remain ours-then-theirs, not theirs-then-locked-in-cloud)
- Liability cap (must be at least 2× annual contract value)
- IP assignment (none — our pipeline, methods, and code stay ours)

### 2.2 COI (Certificate of Insurance)
Issue from our broker with the customer listed as additional insured.
Typical limits: $1M / $2M aggregate. Lead time: 3 business days.

---

## Phase 3 — Customer profile setup (45 min)

This is where the operational onboarding happens. The customer is now contracted.

### 3.1 Schedule the intake call (45 min)

Invite both their **primary contact** and **technical contact** (often two
different people — the buyer and the user). Send the `CUSTOMER-INTAKE.md` form
beforehand so they can pre-fill what they know.

### 3.2 Walk through the intake form on the call (30 min on call)

Section by section. Don't skip section 10 — the free-form context is where you
learn whether to focus on speed, data ownership, or service when prioritizing
their work. Capture in their own words.

### 3.3 Run the customer-onboarding wizard (10–15 min after the call)

**In the operator GUI**: click **Customers → New customer…** in
the left rail. Type the customer name in the dialog; the form
walks the filled-in `CUSTOMER-INTAKE.md` 14 sections interactively.

<details>
<summary>Power-user CLI</summary>

```powershell
tnv wizard customer --customer-name "Acme Energy Holdings"
```

</details>

The wizard walks the filled-in `CUSTOMER-INTAKE.md` form
section-by-section + writes the canonical `customer.toml` covering
all 14 blocks (~50 fields), the auto-generated transcription
record at `customers/<slug>/onboarding-transcript-<date>.md`,
the `notes/` and `contracts/` subdirectories, and emits the
`operator.wizard_completed` audit event. The slug is derived
from the customer name; use `--slug-override` if you want a
shorter strategic slug.

The wizard's confirm-before-write step + audit-event emit
cover the "what was transcribed when" forensic question. The
transcript record pairs side-by-side with the paper form during
sign-off review.

After the wizard exits:

1. Drop the customer's logo as `customers/<slug>/logo.png`.
2. Save the filled-in `CUSTOMER-INTAKE.md` next to
   `customer.toml` — it remains the human-readable record of
   section 10 free-form context, sign-off signatures, and the
   site-list table that don't fit `customer.toml`'s schema.
3. Commit the customer profile to the repo
   (`git add customers/<slug>/` — `.gitignore` blocks
   `contracts/`).

See [`docs/operator/customer-onboarding.md`](operator/customer-onboarding.md)
for the question-by-question reference, the cascade map, and
the troubleshooting list.

#### Legacy / migration: `bin/tnv-new-customer.ps1`

The PS1 scaffolder still works under the coexist+deprecate
posture ([arc memo Q1](scoping/operator-wizard-customer-arc-2026-06-08.md))
but fills only 3 of ~50 customer.toml fields:

```powershell
# Deprecated — fills only legal_name, slug, date_onboarded; the
# remaining ~47 fields stay at template defaults.
.\bin\tnv-new-customer.ps1 -CustomerName "Acme Energy Holdings" -Slug "acme-energy"
```

The PS1 prints a `Write-Warning` deprecation banner on every
run. Customer profiles scaffolded via PS1 silently degrade the
site+substation wizards' cascade quality at every site bootstrap
that follows; hand-edit the remaining fields or re-run the
wizard against a fresh slug.

---

## Phase 4 — First inspection (per-site, 1–2 weeks per site)

### 4.1 Scaffold the site profile (3 min)

**In the operator GUI**: click **New Inspection → Customer &
Site** in the left rail. Pick the customer + set the vertical to
**Solar** (or **Substation**; see the substation callout below).
Fill the site-specific fields.

<details>
<summary>Power-user CLI</summary>

```powershell
tnv wizard site `
    --customer-slug acme-energy `
    --site-name "Permian Block 3" `
    --capacity-mw 75 `
    --flight-date 2026-06-15
```

</details>

`--customer-slug` cascades defaults from
`customers/acme-energy/customer.toml`: tariff, specific yield,
performance ratio, branding, delivery preferences, and contact roles all
flow through. The operator only has to fill in site-specific overrides.

The wizard writes the full `site.toml` schema including the `[detect]`
block (required by `tnv.detect` + the audit-log dashboard's tenant-
isolation gate) and the explicit `[site].location_id` field (the YoY
trend arc's cross-inspection identity). See
[`docs/operator/site-bootstrap.md`](operator/site-bootstrap.md) for the
question-by-question reference, the per-aircraft defaults table, and
the troubleshooting list.

#### Substation inspections

For substation inspections, set the vertical to **Substation** in
the **New Inspection → Customer & Site** GUI panel (or use the
`tnv wizard substation` CLI). The schema, compliance gates, and
per-modality dispatch differ materially from solar.

<details>
<summary>Power-user CLI</summary>

```powershell
tnv wizard substation `
    --customer-slug utility-co `
    --site-name "Acme Substation Bay 4" `
    --bay-id "Bay 4 / 138kV / Breaker 4-3" `
    --voltage-level-kv 138 `
    --modality thermal_radiometric `
    --flight-date 2026-06-15
```

</details>

The substation wizard writes a materially different schema:
`[substation]` + three sub-tables (`ambient` / `load_context` /
`calibration`) + per-modality dispatch (thermal_radiometric /
uv_corona / visual_rgb) + the **NERC CIP classification gate** (load-
bearing safety field; operator must type the four-letter
classification verbatim — no Enter-to-accept-default). See
[`docs/operator/substation-bootstrap.md`](operator/substation-bootstrap.md)
for the full walkthrough including the NERC CIP safety section and
the per-modality field requirements.

#### Legacy / migration: `bin/tnv-new-site.ps1`

The PS1 scaffolder still works under the coexist+deprecate posture
([arc memo Q1](scoping/operator-wizard-site-arc-2026-06-07.md)):

```powershell
# Deprecated — same parameter shape, missing the [detect] block.
.\bin\tnv-new-site.ps1 `
    -CustomerSlug "acme-energy" `
    -SiteName "Permian Block 3" `
    -CapacityMW 75 `
    -FlightDate "2026-06-15"
```

The PS1 prints a `Write-Warning` deprecation banner on every run.
Sites it creates need a hand-edited `[detect]` block before
`tnv.detect` will run + before they show up in fleet-compliance
queries via the operator GUI's **Audit log** tab (or
`tnv audit-dashboard`).

### 4.2 Pre-flight (1 day before flight)

Print `PRE-FLIGHT-INTAKE.md` from the site folder and bring it to the field.
This is the field operator's checklist — covers IEC TS 62446-3 acquisition
conditions, M3T setup, and notification confirmation. Filled in on site.

### 4.3 Fly + ingest (same day)

Standard pipeline from `docs/operator/field-reference.md`:

```powershell
.\bin\tnv-ingest.ps1 -SitePath sites\<id> -SdPath F:\DCIM\<DJI-folder>
```

The ingest tool tells the pilot on-site whether they actually captured thermal
data. If it fails, re-fly before leaving.

### 4.4 Process in Terra (1–2 hours)

Per the recipe in `docs/operator/field-reference.md` §3. Validator gate enforced:

```powershell
.\venv\Scripts\python.exe -m tnv.validate sites\<id>\terra-project\map\result.tif
```

If the validator fails, do not proceed — re-export from Terra with the
radiometric flag actually enabled.

### 4.5 Analyze + report (30 min)

```powershell
.\venv\Scripts\python.exe -m tnv.analyze sites\<id>
.\venv\Scripts\python.exe -m tnv.report sites\<id>
```

Outputs to `sites/<id>/deliverable/`. Report inherits all customer branding,
color accents, footer text, and section preferences from `customer.toml`.

### 4.6 QA + deliver (15 min)

1. Open the PDF. Read it. Are the findings defensible? Severity calls reasonable?
2. Confirm customer logo + branding rendered correctly.
3. Confirm acquisition conditions section shows all PASS.
4. Deliver per the method in `customer.toml [delivery] method`:
   - `secure-link` → upload to our delivery storage, send link with TTL
   - `customer-s3` → push to their bucket
   - `email` → attach to email
   - `usb` → physical handoff on site

### 4.7 Follow-up call (15 min, 3–5 days after delivery)

Confirm receipt, walk through findings if requested, ask about next site / next
inspection. Capture quotes for testimonial purposes (with permission).

---

## Phase 5 — Ongoing relationship

### 5.1 Quarterly check-in (15 min calendar invite)
- Anything new in the portfolio?
- Are there pain points we should know about?
- Renewal / next-cycle scheduling

### 5.2 Storm response (variable)
For customers with `storm_response_oncall = true`:
- They text or call us within 48 h of a severe weather event
- We respond with availability window within 4 h
- First flight on site within 72 h, polished report within 48 h after

### 5.3 Annual contract renewal
Driven by the calendar in `customer.toml [portfolio] inspection_cadence`. Sales
admin sends renewal proposal 60 days before contract end.

---

## Roles (in a small-team phase)

For a 1-2 person operation, one person typically wears all these hats. Listed
separately so they can split as the team grows.

| Role | Responsibilities |
|---|---|
| Onboarding lead | Phase 1–3; first contact through customer profile setup |
| Field operator | Phase 4.2–4.3; mission planning, flying, SD card ingest |
| Photogrammetry analyst | Phase 4.4; Terra processing, QA of orthos |
| Inspection engineer | Phase 4.5; running the pipeline, classifying any borderline anomalies |
| Account manager | Phase 4.6–5; delivery, follow-up, renewal |

In practice today: the founder is all of these. The SOP exists so a hire can step
into any role without re-deriving the workflow.

---

## What this SOP does NOT cover (yet)

- Pricing model details (proposal template — TODO)
- Specific MSA / NDA language (use customer's template; consult legal if novel)
- Multi-site / portfolio-wide pricing strategy
- Subcontractor / channel partner onboarding (when we have any)

---

## Quick reference — file paths

```
customers/<slug>/
├── customer.toml             ← machine-readable, drives the report engine
├── CUSTOMER-INTAKE.md        ← human-readable onboarding record
├── logo.png                  ← customer brand asset
├── notes/                    ← ongoing relationship notes
│   └── YYYY-MM-DD-call.md    ← one per touchpoint
└── contracts/                ← MSA, NDAs, COIs (NOT committed to repo if sensitive)

sites/<customer-slug>-<site-slug>-<flight-date>/
├── site.toml                 ← site-specific config, inherits from customer.toml
├── PRE-FLIGHT-INTAKE.md      ← field checklist, filled out on site
├── raw/flight-photos/        ← from SD card
├── terra-project/            ← DJI Terra outputs
├── analysis/                 ← Python pipeline outputs
└── deliverable/              ← customer-shipping bundle
```
