# Customer-onboarding wizard

> **See also**: [`wizard-family.md`](wizard-family.md) — landing
> page for all four operator wizards (preflight / customer /
> site / substation) with a quick decision table for "which
> wizard do I run?".

Operator-facing walkthrough for the **Customers → New customer…**
action in the operator GUI (equivalent CLI: `tnv wizard customer`) —
the interactive scaffolder that creates `customers/<slug>/` + the
canonical `customer.toml` + an auto-generated transcription record
from the paper [`CUSTOMER-INTAKE.md`](../../customers/_template/CUSTOMER-INTAKE.md)
form.

Sibling of the [site](site-bootstrap.md) and
[substation](substation-bootstrap.md) wizards. Replaces
`bin/tnv-new-customer.ps1` as the recommended customer-creation
path (the PS1 still works under the coexist+deprecate posture
from Q1 of the [arc scoping memo](../scoping/operator-wizard-customer-arc-2026-06-08.md);
see *Migrating from PS1* below).

**The wizard fills all 14 `customer.toml` blocks (~50 fields).** PS1
fills 3 of those (`legal_name`, `slug`, `date_onboarded`). The
remaining ~47 stay at template placeholders if you use PS1,
silently degrading the site+substation wizards' cascade quality
at every site bootstrap that follows.

---

## Quick start

**In the operator GUI**: click **Customers → New customer…** in
the left rail. Type the customer name in the dialog; the wizard
derives the slug from it and walks the 14-section form
interactively. The dialog is the canonical entry point — no
terminal needed.

<details>
<summary>Power-user CLI</summary>

```powershell
# Preferred — wizard derives the slug from the customer name
tnv wizard customer `
    --customer-name "Acme Energy Holdings"

# Explicit slug override (bypasses the two-step confirm)
tnv wizard customer `
    --customer-name "BlueRock Renewables" `
    --slug-override "bluerock"

# --force is accepted for PS1 parity but the wizard refuses to
# overwrite an existing customer dir regardless (see "Refuse-to-
# overwrite posture" below).
tnv wizard customer `
    --customer-name "Acme Energy" `
    --force            # rejected with the same error as without --force
```

`--customer-name` is **required**. All other flags are optional;
omitted fields prompt interactively.

</details>

---

## When to use this wizard vs the site / substation wizards

| Use the customer wizard if... | Use the site / substation wizards if... |
|---|---|
| Creating a new customer profile (`customers/<slug>/`) | Creating a new inspection site (`sites/<short_id>/`) |
| Post-call transcription from the paper `CUSTOMER-INTAKE.md` form | Day-of-flight inspection bootstrap |
| Writing customer-level cascade defaults (tariff, yield, branding, NERC CIP) | Reading those defaults from `customer.toml` |
| One per customer | One per inspection (typically multiple per customer) |

Run the customer wizard **once** per customer (during Phase 3.3 of
the onboarding SOP — see *Onboarding SOP integration* below). Run
the site / substation wizards **per inspection** thereafter.

---

## Customer profile schema (14 blocks, ~50 fields)

The wizard walks all 14 blocks in `CUSTOMER-INTAKE.md` section
order. Each section maps roughly to one or two TOML blocks:

| Form section | TOML target |
|---|---|
| §1. Customer identity | `[identity]` |
| §2. Contacts (primary / technical / billing) | `[contacts.primary]` / `[contacts.technical]` / `[contacts.billing]` |
| §3. Portfolio | `[portfolio]` + paper-only site-list table |
| §4. Technical context | `[technical_defaults]` |
| §5. Site-level economics | `[economics_defaults]` |
| §6. Branding & report preferences | `[branding]` + `[report_preferences]` + `[severity_thresholds]` |
| §7. Delivery | `[delivery]` |
| §8. Operations | `[operations]` |
| §9. Compliance & data | `[compliance]` + optional `[substation_defaults]` |
| §10. Context & relationship notes | `[notes]` (structured fields; free-form stays on paper) |
| §11. Sign-off | Paper-only (signatures) |

**Paper-only content** stays on `CUSTOMER-INTAKE.md`:

- Section 0 — intake meta (date, lead, participants, stage).
- Section 1 — HQ address (the paper form captures this; the TOML
  schema doesn't carry it).
- Section 3 — the high-level site-list table (the wizard does
  NOT scaffold per-site dirs; run `tnv wizard site` /
  `tnv wizard substation` per inspection thereafter, or use
  **New Inspection → Customer & Site** in the operator GUI).
- Section 10 — free-form context paragraphs.
- Section 11 — sign-off signatures.

---

## Cascade map (how the customer profile flows to site wizards)

The site + substation wizards read `customer.toml` as their
inheritance source:

| `customer.toml` field | Cascades to |
|---|---|
| `[identity].legal_name` | site / substation `[customer].name` |
| `[branding].logo_path` (or `logo.png` in same dir) | site / substation `[customer].logo_path` |
| `[technical_defaults].module_w_dc` | site `[loss_model].module_w_dc` |
| `[economics_defaults].specific_yield_kwh_per_kw` | site `[loss_model].specific_yield_kwh_per_kw` |
| `[economics_defaults].tariff_usd_per_kwh` | site `[loss_model].tariff_usd_per_kwh` |
| `[economics_defaults].performance_ratio` | site `[loss_model].performance_ratio` |
| `[portfolio].inspection_cadence` | display-only context |
| `[substation_defaults].nerc_cip_default` (optional) | substation NERC CIP prompt context (still typed explicitly) |

### `[substation_defaults].nerc_cip_default` (utility customers)

For utility customers with a fleet-wide NERC CIP convention, the
wizard surfaces an optional `nerc_cip_default` field in §9. Valid
values mirror the substation wizard's enum:

- **`public`** — public-facing bays only; the substation wizard
  publishability gate produces a customer-deliverable run.
- **`BCSI`** — utility imagery blocked from delivery by design;
  must be cleared before export.
- **`CEII`** — same delivery block as BCSI; FERC § 388.113.
- **`unknown`** — the platform default; substation publishability
  gate forces an explicit decision per mission.

Setting this field is informational: the substation wizard's
NERC CIP safety prompt still requires the operator to type the
classification verbatim per mission (no Enter-to-accept default
for that field). Leave blank for non-substation customers.

Incomplete customer profiles silently degrade the cascade quality.
The wizard's value-add is filling the schema completely at
customer-creation time + emitting an audit event for the
creation.

---

## Question flow

The wizard walks ~50 prompts grouped into 10 sections matching
`CUSTOMER-INTAKE.md`. Each prompt shows the **inline form-section
question text** above the prompt itself:

```
  Form §1: Legal company name
  legal_name [Acme Energy Holdings]:
```

This is Q2 of the arc memo (operator-facing UX with inline
intake-form framing as prompt context). The operator transcribing
post-call can match each form question to the platform field
without flipping back and forth between the form and the wizard.

Enum-typed fields surface the allowed choices inline:

```
  Form §3: Expected inspection cadence
  inspection_cadence (annual / semi-annual / quarterly / ad-hoc) [annual]:
```

Boolean fields use `y/n` short prompts; CSV-typed fields (formats,
custom_sections, additional_standards) accept comma-separated input
and split into TOML arrays on write.

---

## Slug derivation + collision posture

The wizard derives the slug from the customer name using the same
`slugify` logic the site + substation wizards use (shared via
`tnv/wizard/_common.py`):

```
"Acme Energy Holdings" → "acme-energy-holdings"
"BlueRock Renewables"  → "bluerock-renewables"
```

After the slug-derive step, the wizard shows the derived slug at
the **two-step confirm prompt** (Q1 of PR α):

```
Derived slug: 'acme-energy-holdings'
Accept? [Y/n/c]:
```

- Press **Enter** or type **`y`** → accept the derived slug.
- Type **`n`** → second prompt asks for the override slug.
- Type **`c`** → cancel + abort the wizard without writing.

Override slugs are validated against `^[a-z0-9-]+$` (matches PS1's
validation). Invalid input loops back to the Accept prompt
without crowding the override question.

### Refuse-to-overwrite posture (Q3 of PR α)

If `customers/<slug>/` already exists, the wizard refuses to
overwrite. **In the operator GUI**: select the existing customer
row in the **Customers** table and click **Delete…** — the
dialog explains the directory is renamed to a hidden
`.archived-<slug>-<timestamp>` folder under `customers/` and
stays recoverable from a file manager. After the archive
completes, re-run **New customer…** to scaffold a fresh profile.

The `--force` flag is accepted for PS1 parity but rejected with
the same error. **Slugs are immutable by convention** — once
created, every `sites/<id>/site.toml`'s `[customer].slug` binds
back. Clobbering an existing customer dir is the wrong accident
to allow; the safe-archive Delete… button is the right friction
at the collision gate.

---

## Transcription record

Per Q2 of PR α, the wizard auto-generates a markdown transcript
at `customers/<slug>/onboarding-transcript-<date>.md` alongside
`customer.toml`. The transcript carries:

- A header with the customer name + slug + the date the wizard
  ran + a cross-reference to the paper `CUSTOMER-INTAKE.md`.
- One `## §<N>. <Section>` per intake-form section, with a
  `| Question | Operator answer |` table.
- **Paper-only callouts** (`| Skipped — paper-only | <note> |`)
  for sections where some content stays on paper (HQ address,
  site-list table, sign-off, intake meta).
- A `## §11. Sign-off` section noting that operators countersign
  the paper form separately.

The transcript pairs with the paper form during sign-off review —
reviewers can lay them side-by-side and verify that every form
question made it into the structured TOML. Future schema
migrations have a forensic record of what the operator typed
when.

Value rendering conventions:

| Operator answer | Renders as |
|---|---|
| `True` (boolean field, `y` accepted) | `yes` |
| `False` (boolean field, `n` accepted) | `no` |
| `""` (empty string) | `_(blank)_` |
| `42`, `0.052` (numeric) | `42`, `0.052` |
| Pipe character in answer | `\|` (escaped) |

---

## Example transcript

```
$ tnv wizard customer --customer-name "Acme Energy Holdings"

Customer-onboarding wizard — transcribes the paper
CUSTOMER-INTAKE.md form into customers/<slug>/customer.toml +
an auto-generated transcript record. The intake form stays the
canonical record (section 10 free-form context + sign-off
signatures + the site-list table don't fit customer.toml's
schema).

Press Enter to accept the [default in brackets]. Ctrl-C aborts;
nothing is written until the final confirm prompt.

Derived slug: 'acme-energy-holdings'
Accept? [Y/n/c]:

=== §1. Customer identity ===

  Form §1: Legal company name
  legal_name [Acme Energy Holdings]:

  Form §1: Trade name (if different from legal name)
  trade_name: Acme Energy

  Form §1: NAICS code (221114 = Solar Electric Power Generation)
  naics [221114]:

  Form §1: MSA reference number or 'none on file'
  master_agreement: MSA-2026-Q2-001

  Form §1: NDA on file?
  nda_on_file (y / n) [n]: y

(... ~47 more prompts across §2-§10 ...)

About to write:
  customers/acme-energy-holdings/customer.toml
  customers/acme-energy-holdings/onboarding-transcript-2026-06-08.md
  legal_name = 'Acme Energy Holdings'
  slug       = 'acme-energy-holdings'
  portfolio  = 12 sites; 580 MW DC
  cadence    = annual
  delivery   = secure-link
Write to disk? [Y/n] y

wrote customers/acme-energy-holdings/customer.toml
  slug        = acme-energy-holdings
  transcript  = onboarding-transcript-2026-06-08.md
  subdirs     = 2 created
```

---

## Subdirectory scaffold

The wizard creates two subdirectories in addition to copying the
template:

```
customers/<slug>/
├── customer.toml                      # wizard-generated
├── onboarding-transcript-<date>.md    # wizard-generated (Q2)
├── CUSTOMER-INTAKE.md                 # template copy (operator fills on paper)
├── PRE-FLIGHT-INTAKE.md               # template copy
├── PRE-FLIGHT-INTAKE-COMPLETED.toml.example  # template copy
├── notes/                             # ongoing relationship notes
└── contracts/                         # MSA / NDA / COI sign-offs
    └── .gitignore                     # blocks accidental commit of sensitive files
```

`notes/` is empty by default; populate it with `<date>-<topic>.md`
files as the customer relationship evolves.

`contracts/.gitignore` excludes everything except `.gitignore`
itself — sign-off PDFs and contract artifacts should never land
in the repo's git history. Match PS1's discipline exactly.

---

## Audit-event emit

The wizard emits one `operator.wizard_completed` event on
successful write:

```json
{
  "event_type": "operator.wizard_completed",
  "severity": "info",
  "tenant_id": "acme-energy-holdings",
  "site_id": "",
  "mission_id": "",
  "domain": "platform",
  "actor": "tnv.wizard.customer",
  "details": {
    "wizard_kind": "customer",
    "slug": "acme-energy-holdings",
    "legal_name": "Acme Energy Holdings",
    "total_sites": 12,
    "total_capacity_mw": 580.0,
    "inspection_cadence": "annual",
    "delivery_method": "secure-link",
    "transcript_path": ".../customers/acme-energy-holdings/onboarding-transcript-2026-06-08.md",
    "subdirs_created": ["notes", "contracts"]
  }
}
```

The event lands at the customer-scope audit log
(`customers/<slug>/audit_log.jsonl` via
`tnv.audit_log.emit_customer_event`'s sibling path resolution).
`wizard_kind="customer"` is reserved in the preflight arc's
`KNOWN_EVENT_TYPES` narrative — no schema update was needed.

`domain="platform"` because customer creation is platform-level;
no per-site or per-mission context applies. `tenant_id` carries
the slug so the audit-log dashboard's fleet-compliance queries can
filter customer-creation events by tenant.

---

## Onboarding SOP integration

The wizard consolidates Phase 3.3 ("Scaffold the customer profile")
and Phase 3.4 ("Transcribe + commit") of
[`docs/customer-onboarding-process.md`](../customer-onboarding-process.md)
into a single step. After the 30-45 min intake call (Phase 3.2):

1. Walk away from the call with `CUSTOMER-INTAKE.md` filled in by
   hand (paper or PDF).
2. **In the operator GUI**: click **Customers → New customer…**
   in front of the form. The dialog walks each section in order;
   transcribe each form question's answer into the corresponding
   field.
3. At the final confirm, review the projected fields + accept.
4. The wizard writes `customer.toml` + `onboarding-transcript-
   <date>.md` + creates the subdirs + emits the audit event.
5. Drop the customer's logo into
   `customers/<slug>/logo.png`.

For each of the customer's sites thereafter, use **New Inspection
→ Customer & Site** in the operator GUI — the form auto-loads the
customer's cascaded defaults from `customer.toml`. Pick **Solar**
or **Substation** as the vertical. Cascade correctness depends on
having filled the customer profile completely at step 2.

<details>
<summary>Power-user CLI</summary>

```powershell
# Step 2 — customer onboarding
tnv wizard customer --customer-name "<name>"

# Per-site (scripted use)
tnv wizard site `
    --customer-slug <slug> `
    --site-name "<name>" `
    --capacity-mw <N>
tnv wizard substation `
    --customer-slug <slug> `
    --site-name "<name>" `
    --bay-id "<bay>" `
    --voltage-level-kv <kV>
```

</details>

---

## What the customer sees in the web app

After you ship a deliverable bundle (see [`daily-workflow.md`](daily-workflow.md)
Phase 5), the customer logs into the **Terranova Inspection
Platform** web app (a separate product in this monorepo — see
[`terranova/frontend/README.md`](../../terranova/frontend/README.md))
and lands on `/dashboard` — a portfolio overview of their sites +
inspections + reports. The web app is the asset-manager-facing
surface; this CLI wizard is the operator-facing onboarding step
that scaffolds the customer record they'll eventually consume that
way.

**Vocabulary heads-up**: the web app uses **"defect"** as the
first-class entity for classified findings (e.g. "bypass diode
failure", "PID"); the CLI / `tnv/` side uses **"anomaly"** for the
same dataset (per IEC TS 62446-3). The two terms refer to the same
inspection findings dollarized for the asset-manager audience. See
[`terranova/frontend/README.md` § Vocabulary](../../terranova/frontend/README.md#vocabulary--bridging-the-two-products-in-this-monorepo)
for the full mapping.

---

## Migrating from `bin/tnv-new-customer.ps1`

The PS1 still works (under the coexist+deprecate posture) but
fills only 3 of ~50 customer.toml fields:

```
legal_name       ← --CustomerName
slug             ← derived or --Slug
date_onboarded   ← today
```

The remaining ~47 fields stay at the template defaults
(empty strings, zero values, `false` booleans), which the
operator has to hand-edit afterward. The wizard fills all 50
fields interactively + emits the audit event for the creation.

Migrate by replacing:

```powershell
# Old (deprecated)
.\bin\tnv-new-customer.ps1 -CustomerName "Acme Energy Holdings" -Slug "acme-energy"
```

with **Customers → New customer…** in the operator GUI, or the
equivalent CLI:

```powershell
# New (CLI)
tnv wizard customer --customer-name "Acme Energy Holdings" --slug-override "acme-energy"
```

### Deprecation banner

`bin/tnv-new-customer.ps1` prints a `Write-Warning` banner on
every run pointing at this wizard. (The banner's wording is
source-of-truth in the PS1 script itself; if it drifts from the
shim form, file an issue.)

The PS1 will be removed in a future arc once telemetry shows
operators have migrated; until then runbooks that haven't been
updated keep functioning.

---

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `error: --customer-name is required` | argparse rejected the missing flag. Pass `--customer-name "<name>"`. |
| `error: customer template not found at customers/_template` | Repo is incomplete. Verify `customers/_template/` exists. |
| `error: could not derive a valid slug from customer_name=...` | The customer name is unslugifiable (e.g. `!!!` with no alphanumeric chars). Pass `--slug-override <slug>` explicitly. |
| `error: --slug-override 'ACME_WRONG' must match ^[a-z0-9-]+$` | Slug has uppercase / underscore / other invalid chars. Use lowercase letters + digits + dashes only. |
| `error: customers/<slug>/ already exists. ... Archive the existing dir manually first` | Slug collision; the wizard refuses to clobber. In the operator GUI, select the existing customer in the **Customers** table and click **Delete…** to safe-archive it (renames to `.archived-<slug>-<timestamp>` under `customers/`), then re-run **New customer…**. |
| `slug confirm cancelled; nothing written.` | Operator typed `c` at the slug-confirm prompt. Re-run when ready. |
| `wizard aborted at confirm prompt; nothing written.` | Operator typed `n` at the final confirm prompt. Re-run when ready. |
| Site wizard later shows wrong tariff / yield / module_w_dc | Customer wizard accepted the template defaults instead of the customer's real values. Edit `customer.toml`, then re-run the site wizards (existing site bootstraps don't re-cascade automatically). |

---

## Related work

- Arc scoping memo: `docs/scoping/operator-wizard-customer-arc-2026-06-08.md`
- Customer profile template:
  [`customers/_template/customer.toml`](../../customers/_template/customer.toml)
- Customer intake paper form:
  [`customers/_template/CUSTOMER-INTAKE.md`](../../customers/_template/CUSTOMER-INTAKE.md)
- Customer onboarding SOP:
  [`docs/customer-onboarding-process.md`](../customer-onboarding-process.md)
  Phase 3.3
- Sibling site wizards: [`docs/operator/site-bootstrap.md`](site-bootstrap.md)
  + [`docs/operator/substation-bootstrap.md`](substation-bootstrap.md)
- Audit-log dashboard (consumer of `wizard_kind=customer` events):
  [`docs/operator/audit-dashboard.md`](audit-dashboard.md)
