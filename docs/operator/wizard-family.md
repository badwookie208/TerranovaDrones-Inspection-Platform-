# Wizard family rollup

The platform ships six operator-facing wizards. **In the
operator GUI**, each one is reachable from the left-rail
navigation; the table below maps the wizard → GUI panel + the
matching shim-form CLI for scripted use. This page is the
landing spot for "which wizard do I run?" + the cross-wizard
cascade story + the consistent UX patterns that hold across
the family.

Five of the wizards (`customer` / `site` / `substation` /
`preflight` / `commissioning-acceptance`) are **one-shot
scaffolders** that create or fill a fresh TOML block. The sixth
(`aircraft`) is a **CRUD manager** for the operator's drone-fleet
calibration profiles (G7 arc; PR β adds the matching GUI screen).
The shape difference is called out in the "Audit-event emission"
section below.

The individual walkthroughs are the source of truth for any one
wizard's prompts + flags + troubleshooting. This rollup is the
map.

> **Tip — not sure which wizard to run?** Open the operator GUI
> (Start Menu → **Terranova Operator**) and click the relevant
> left-rail entry: **Customers → New customer…**, **New
> Inspection → Customer & Site**, or **New Inspection →
> Acquisition conditions**. For the CLI: `tnv wizard` with no
> subcommand opens an interactive picker mirroring the decision
> table below.

| Wizard | GUI panel | What it bootstraps | When to run | Walkthrough |
|---|---|---|---|---|
| `customer` | **Customers → New customer…** | New `customers/<slug>/` profile | Phase 3.3 of customer onboarding (post-intake call) | [customer-onboarding.md](customer-onboarding.md) |
| `site` | **New Inspection → Customer & Site** (vertical = solar) | New `sites/<short_id>/` for **solar PV** | Day-of-flight, before pre-flight | [site-bootstrap.md](site-bootstrap.md) |
| `substation` | **New Inspection → Customer & Site** (vertical = substation) | New `sites/<short_id>/` for **substation** | Day-of-flight, before pre-flight | [substation-bootstrap.md](substation-bootstrap.md) |
| `preflight` | **New Inspection → Acquisition conditions** | Fills `[pre_flight_gate]` + `[acquisition]` on an **existing** `site.toml` | Just before flight, with paper `PRE-FLIGHT-INTAKE.md` in hand | (See the preflight section of [`how-to-run.md`](how-to-run.md#transcribe-the-pre-flight-checklist)) |
| `commissioning-acceptance` | (CLI today) | Fills `[commissioning]` on an **existing** `site.toml` (IEC 62446-1 acceptance flight) | On a post-commissioning acceptance flight, before ingesting with `terranova-ingest --commissioning` | (See "Commissioning-acceptance wizard" below) |
| `aircraft` | **Aircraft** (PR β of the G7 arc; CLI today) | Manages per-aircraft calibration profiles in `config/aircraft_profiles.toml` (CRUD, not scaffolding) | Whenever the fleet changes — new drone, factory cal, NUC | (See "Aircraft profile wizard" below + [`wizard-family.md`](wizard-family.md#aircraft-profile-wizard)) |

---

## Quick decision table

| I want to... | GUI | Power-user CLI |
|---|---|---|
| Onboard a new customer | **Customers → New customer…** | `tnv wizard customer` |
| Start a new solar PV inspection | **New Inspection → Customer & Site** (vertical = solar) | `tnv wizard site` |
| Start a new substation inspection | **New Inspection → Customer & Site** (vertical = substation) | `tnv wizard substation` |
| Transcribe the field-side pre-flight checklist | **New Inspection → Acquisition conditions** | `tnv wizard preflight <site_dir>` |
| Record a post-commissioning acceptance flight (IEC 62446-1) | (CLI today) | `tnv wizard commissioning-acceptance <site_dir>` |
| Add / update / decommission a drone in my fleet | **Aircraft** (PR β) | `tnv wizard aircraft` (interactive picker) |
| Bootstrap a site for a customer we haven't onboarded yet | **New customer…** first, **then** the matching New Inspection flow | `tnv wizard customer` first, **then** the matching site wizard |
| Re-flight an existing solar PV site at a new date | **New Inspection → Customer & Site** for the same customer + new flight date | `tnv wizard site` (the new `short_id` lands at `<customer>-<site>-<new-date>`; same `location_id` enables YoY trending) |

If you're scaffolding a substation inspection for a utility
customer, the order is **always** customer → substation: the
substation wizard cascades `[substation_defaults].nerc_cip_default`
out of `customer.toml`, so the customer profile has to land first.

---

## The cascade

The four wizards form a small dependency graph (same shape
whether the operator drives the GUI or the CLI):

```
                      customer
                            │
                            │  cascades to ↓
                            │  customer.toml [identity / branding /
                            │  technical_defaults / economics_defaults /
                            │  substation_defaults / ...]
                            │
                ┌───────────┴───────────┐
                │                       │
                ▼                       ▼
              site                  substation
        (writes site.toml         (writes site.toml
         for solar PV)             for substation)
                │                       │
                └───────────┬───────────┘
                            │
                            │  consumes ↓
                            │  site.toml [detect / substation]
                            │
                            ▼
                       preflight
                    (fills [pre_flight_gate] +
                     [acquisition] on existing
                     site.toml)
```

- **`customer`** is the root. It writes the cascade source
  (`customer.toml`) the two site wizards read.
- **`site`** and **`substation`** are siblings; pick the one
  matching the inspection modality. Both consume `customer.toml`
  + write their respective `[detect]` / `[substation]` blocks
  that the audit-log dashboard's tenant-isolation gate keys on.
- **`preflight`** runs against an *existing* `site.toml` —
  later in the day, in the field with the paper intake form
  filled in. It never creates a directory; it fills
  `[pre_flight_gate]` + `[acquisition]` so the detection
  pipeline can run.

The fifth wizard — **`aircraft`** — is **independent of the
cascade**. It manages drone-fleet calibration profiles in
`config/aircraft_profiles.toml`; PR γ of the G7 arc adds an
acquisition-panel autofill that *consumes* those profiles at
preflight time, but the aircraft wizard itself doesn't sit
between any two other wizards. Add / update / decommission a
profile whenever the fleet changes (new drone, factory
calibration, NUC).

---

## Consistent UX patterns across the family

All four wizards share the same operator-facing conventions.
Once you've used one, the others should feel familiar.

### Prompt shape

- **Inline form-section framing.** Each prompt shows the
  corresponding paper-form question text above the actual
  prompt, so operators transcribing post-call can match
  visually.
- **Defaults in brackets.** Press Enter to accept; type a value
  to override.
- **Enum choices inline.** Enum-typed fields list allowed
  values inline (`(option1 / option2) [default]`) — no need to
  remember the controlled vocabulary.
- **Strict typed-input for safety-gate fields.** The substation
  wizard's NERC CIP classification has **no** Enter-to-accept
  default; operators type the four-letter classification
  verbatim. Same `ask_exact()` helper (in
  `tnv/wizard/_common.py`) is available to any future
  safety-gate field.

### Confirm-before-write

Every wizard shows a summary of the projected fields + a
`Write to disk? [Y/n]` prompt before any file lands. `n` aborts
cleanly without touching the filesystem; `Ctrl-C` does the same.

### Refuse-to-overwrite

The site, substation, and customer wizards all refuse to
overwrite an existing directory:

- Site / substation wizards print a `short_id` collision error
  + suggest a unique-suffix re-run.
- Customer wizard prints a customer-dir-exists error + tells
  the operator to safe-archive via the **Customers → Delete…**
  button in the operator GUI (renames to
  `.archived-<slug>-<timestamp>` under `customers/`).
- `--force` is accepted by the customer wizard for PS1 parity
  but rejected with the same error.

The preflight wizard is the exception — it writes against an
*existing* `site.toml` by design; collision doesn't apply.

### Audit-event emission

The four scaffolding wizards emit `operator.wizard_completed`
(event #37) on successful write. The payload carries:

- `wizard_kind`: `"preflight"` / `"site"` / `"substation"` /
  `"customer"`.
- `fields_written` or equivalent list of dotted TOML paths the
  wizard touched.
- Per-wizard identity context (e.g. `short_id` + `location_id`
  for site/substation; `slug` + `legal_name` for customer;
  `confirmed_by` + `confirmed_at_utc` for preflight).

The aircraft wizard is **shaped differently** — it emits one of
three distinct events depending on the action: `aircraft_profile.created`
(events #40-#42, added by PR α of the G7 arc) for `add`,
`aircraft_profile.updated` for `update`, `aircraft_profile.decommissioned`
for `decommission`. The `list` + `show` actions are read-only and
emit nothing. Update events carry `changed_fields` (list of field
names that differed pre-vs-post-update) so audit queries can answer
"what did the operator actually change?" without diffing snapshots.

The event lands at the matching audit-log path:

| Wizard | Audit-log path |
|---|---|
| preflight, site, substation | `<site_dir>/analysis/audit_log.jsonl` |
| customer | `<customer_dir>/audit_log.jsonl` (customer-scope) |
| aircraft | `<repo_root>/.audit/audit_log.jsonl` (platform-scope; aircraft are operator-org-owned, not site-scoped) |

### Query the wizard history

**In the operator GUI**: open the **Audit log** tab in the left
rail. Filter by event type `operator.wizard_completed` to see
every wizard run. Toggle **Cross-tenant** mode + name the
operator to scan across all tenants. The nested-details filter
row supports `--details.wizard_kind = substation` (or `customer`
/ `site` / `preflight`) for filtering by wizard kind; the match
is case-insensitive per PR γ of the audit-dashboard arc (#115).

See [`audit-dashboard.md`](audit-dashboard.md) for the full
filter reference.

<details>
<summary>Power-user CLI</summary>

```powershell
# Every wizard run by Acme over the last 30 days, any kind.
tnv audit-dashboard query `
    --tenant acme `
    --event-type operator.wizard_completed `
    --since 2026-05-09

# Every substation wizard run across the fleet — useful for
# audit-trail review of NERC CIP classifications written.
tnv audit-dashboard query `
    --cross-tenant --operator compliance-alice `
    --event-type operator.wizard_completed `
    --details.wizard_kind substation

# Every customer wizard run (cross-tenant; customer.toml writes
# don't bind to a single tenant for queries).
tnv audit-dashboard query `
    --cross-tenant --operator compliance-alice `
    --event-type operator.wizard_completed `
    --details.wizard_kind customer
```

</details>

---

## Aircraft profile wizard

Manages drone-fleet calibration profiles in
`config/aircraft_profiles.toml`. The GUI (PR β of the G7 arc;
**Aircraft** nav-rail entry) is the canonical management surface
for fresh-hire operators per the strategic-direction memo's
priority 2; this CLI is the power-user / scripted secondary path.

**Why profiles exist**: today operators re-type seven calibration
fields (`emissivity` / `sensor_calibration_id` /
`calibration_date_utc` / `nuc_last_done_utc` /
`distance_to_target_m` etc.) for every flight in the Acquisition
panel or `tnv wizard preflight`, even though most are
device-physical (per aircraft) and stable over weeks-to-months.
NUC and factory calibration dates have no per-aircraft history.
Profiles close that gap. PR γ adds the Acquisition-panel
autofill that reads them at intake time.

**Five actions** (all reachable via the bare-call picker):

| Action | What it does | Audit event |
|---|---|---|
| `add` | Prompt for fields, append a new profile | `aircraft_profile.created` |
| `list` | Print every profile (active first, decommissioned last) | _(none — read-only)_ |
| `show` | Print one profile in full | _(none — read-only)_ |
| `update` | Re-prompt every field with current value as default | `aircraft_profile.updated` (with `changed_fields`) |
| `decommission` | Mark profile as sold/grounded; keeps record in file | `aircraft_profile.decommissioned` |

**Primary key = aircraft serial.** G7 D3 (locked 2026-06-27 via
AskUserQuestion): NUC date + factory `sensor_calibration_id` +
`calibration_date_utc` are per-physical-device facts. An
operator with two M3T's has two distinct NUC histories.

**Serial uniqueness is checked against ACTIVE profiles only.**
A decommissioned profile's serial can be re-used (e.g. a drone
sold then a replacement bought).

**Profile values don't lock anyone out of per-flight overrides.**
PR γ's autofill writes profile values INTO `[acquisition]` at
intake time; hand-edits at preflight still win. G7 Q6 resolution:
this keeps the detect-pipeline's existing `_build_calibration`
precedence chain (in `tnv.detect`) untouched — autofill is a
write-through, not a new precedence-chain layer.

<details>
<summary>Power-user CLI</summary>

```powershell
# Interactive picker — pick add / list / show / update / decommission.
tnv wizard aircraft

# Scripted: add a new profile (still prompts for fields).
tnv wizard aircraft --action add --serial 1ZNCK7T0014567

# Scripted: list all profiles (read-only).
tnv wizard aircraft --action list

# Scripted: decommission (still prompts for date confirm + Y/n).
tnv wizard aircraft --action decommission --serial 1ZNCK7T0014567

# Query the audit trail for what's been added / changed.
tnv audit-dashboard query `
    --event-type aircraft_profile.updated `
    --since 2026-06-01
```
</details>

---

## Commissioning-acceptance wizard

Records a **post-commissioning acceptance flight** (IEC 62446-1)
into the `[commissioning]` block of an existing `site.toml`
(energization date, EPC contractor, acceptance conditions). Like
`preflight`, it writes against an existing `site.toml` and doesn't
scaffold a directory.

**Acceptance-prerequisite gate.** The wizard refuses to record the
flight when the IEC 62446-1 acceptance-thermography prerequisites
fail — the array must be **energized** and irradiance must be
**≥ 600 W/m²** (below that, a thermal signature isn't valid
evidence). Override with `--allow-noncompliant --bypass-reason
"<why>"`; the override + reason land on the audit log for compliance
review (same hard-gate-with-audited-override pattern as `preflight`).

**Division of labour with the platform.** This wizard does the local
record-keeping + the condition gate; the acceptance **grade**
(pass / conditional / fail per IEC 62446-1) is computed platform-side
after you ingest the flight with `terranova-ingest --commissioning`,
which types the inspection `post_commissioning` and turns on the
acceptance banner + report section + the dashboard "Acceptance status"
KPI.

**Audit events.** `commissioning.acceptance_started` on entry (so an
aborted attempt still leaves a trace) and
`commissioning.acceptance_signed_off` on a successful write — both to
`<site_dir>/analysis/audit_log.jsonl`.

```powershell
# Record an acceptance flight (prompts for the [commissioning] fields).
tnv wizard commissioning-acceptance sites/<short_id>

# Record despite a failed prerequisite (e.g. a documented low-irradiance
# winter acceptance), with the reason on the audit trail.
tnv wizard commissioning-acceptance sites/<short_id> `
    --allow-noncompliant --bypass-reason "owner-authorized winter acceptance"
```

---

## Migrating from `bin/tnv-new-*.ps1` scripts

The four wizards have a 1:1 relationship to the legacy
PowerShell scaffolders (except preflight, which has no PS1
analogue):

| PowerShell script | GUI replacement | CLI replacement |
|---|---|---|
| `bin/tnv-new-customer.ps1` | **Customers → New customer…** | `tnv wizard customer` |
| `bin/tnv-new-site.ps1` (solar) | **New Inspection → Customer & Site** (vertical = solar) | `tnv wizard site` |
| `bin/tnv-new-site.ps1` (substation use case) | **New Inspection → Customer & Site** (vertical = substation) | `tnv wizard substation` |
| _(no PS1)_ | **New Inspection → Acquisition conditions** | `tnv wizard preflight` |

All three PS1 scripts print a `Write-Warning` deprecation
banner on every run pointing at the matching wizard. The PS1s
continue to function under the coexist+deprecate posture; the
banner is informational.

Each per-wizard walkthrough carries a *Migrating from PS1*
section with side-by-side old + new command examples + the
gap-the-wizard-fills callout (e.g. PS1 site scaffolder doesn't
write `[detect].tenant_id`; PS1 customer scaffolder fills only
3 of ~50 `customer.toml` fields).

---

## Related work

- Per-wizard walkthroughs:
  [`customer-onboarding.md`](customer-onboarding.md) /
  [`site-bootstrap.md`](site-bootstrap.md) /
  [`substation-bootstrap.md`](substation-bootstrap.md) /
  [`how-to-run.md`](how-to-run.md#transcribe-the-pre-flight-checklist) (preflight).
- Customer-onboarding SOP:
  [`docs/customer-onboarding-process.md`](../customer-onboarding-process.md)
  Phase 3.3 + Phase 4.1.
- Audit-log dashboard (consumer of
  `operator.wizard_completed`):
  [`audit-dashboard.md`](audit-dashboard.md).
- Stewardship mode (informs the customer wizard's NAICS
  callout for O&G + agriculture customers):
  [`stewardship-mode.md`](stewardship-mode.md).
- End-to-end inspection flow (this rollup is one stop on the
  five-phase workflow): [`daily-workflow.md`](daily-workflow.md).
- Arc scoping memos: `docs/scoping/operator-wizard-*.md` —
  five arcs (preflight + site + substation + customer + the
  preflight original arc), 14 PRs total, all closed
  2026-06-07 / 06-08. The aircraft wizard is scoped at
  `docs/scoping/g7-aircraft-calibration-profile-arc-2026-06-27.md`
  (3-PR arc; PR α ships the data layer + this CLI; PR β adds
  the GUI screen; PR γ adds the Acquisition-panel autofill).
- Shared helpers: `tnv/wizard/_common.py` (slugify,
  derive_short_id, derive_location_id, ask_string, ask_float,
  ask_choice, ask_exact, today_iso_date). Drift-guarded so
  every wizard's identity logic + prompt behavior stays
  uniform.
