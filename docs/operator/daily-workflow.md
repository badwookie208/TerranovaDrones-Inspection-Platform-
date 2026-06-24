# Daily inspection workflow

End-to-end walkthrough of a single inspection from sales-handoff
to customer delivery. Stitches together the wizard family, the
detection pipelines, the deliverable surface, and the audit-log
dashboard into one ordered sequence.

If you're new to the platform start here. If you're picking up an
inspection mid-flow, jump to the phase you need. The per-page
walkthroughs (`customer-onboarding.md`, `site-bootstrap.md`,
`audit-dashboard.md`, etc.) remain the source of truth for any one
tool; this page is the map across all of them.

> **Top-level launcher**: every command below works two ways —
> via the consolidated launcher (`python -m tnv <subcommand>`) or
> via the per-module path (`python -m tnv.<subcommand>`). Muscle
> memory transfers 1:1. Bare `python -m tnv` opens the categorized
> interactive picker if you're not sure which subcommand you need.

> **Stewardship-mode notice**: methane + agriculture inspection
> workflows are in stewardship mode per
> [ADR-0025](../adr/ADR-0025-platform-focus-solar-substation.md).
> Pipelines run unchanged for existing operators; new investment
> in those domains is paused. See
> [`stewardship-mode.md`](stewardship-mode.md).

---

## The five phases

| Phase | Command(s) | GUI panel | Walkthrough |
|---|---|---|---|
| 1. Onboard customer | `python -m tnv wizard customer` | Customers → New customer | [customer-onboarding.md](customer-onboarding.md) |
| 2. Scaffold site | `python -m tnv wizard site` *(solar)* / `python -m tnv wizard substation` *(substation)* | New Inspection → Customer & Site | [site-bootstrap.md](site-bootstrap.md), [substation-bootstrap.md](substation-bootstrap.md) |
| 3. Pre-flight gate | `python -m tnv wizard preflight <site_dir>` | New Inspection → Acquisition conditions | [`how-to-run.md` § transcribe](how-to-run.md#transcribe-the-pre-flight-checklist) |
| 4. Run pipeline | `python -m tnv detect <site_dir>` *(solar)* / `python -m tnv substation <site_dir>` | New Inspection → Process (gated until Submit) | [how-to-run.md](how-to-run.md) |
| 5. Deliver + audit | `python -m tnv customer-pdf <site_dir>` then `python -m tnv delivery <site_dir>`; query via `python -m tnv audit-dashboard` or `python -m tnv dashboard` | New Inspection → Deliver; Audit log tab for queries | [audit-dashboard.md](audit-dashboard.md) |

> **GUI panel column** maps each CLI phase to the corresponding
> sub-panel in the desktop GUI's left-rail navigation. Both
> surfaces drive the same `tnv.*` primitives + emit the same audit
> events; the GUI bundles intake panels behind a Submit gate
> before the Process / Punchlist / Deliver pipeline panels light
> up. See [`migration.md`](migration.md) for the full four-surface
> map (GUI / launcher / per-module CLI / legacy PS1).

Each phase below carries: the command(s), what it produces, when
it runs in the customer relationship, and the deeper walkthrough.

---

## Phase 1 — Onboard the customer

Runs **once per customer**, immediately after the sales-handoff
call. Produces `customers/<slug>/customer.toml` + an auto-generated
transcript record + the inheritance source the site wizards
cascade from.

```powershell
python -m tnv wizard customer --customer-name "Acme Energy Holdings"
```

The wizard walks ~50 fields across 14 blocks in
`CUSTOMER-INTAKE.md` section order. The paper form stays canonical
(section 10 free-form context + sign-off + the site-list table
don't fit `customer.toml`); the wizard writes the structured-field
subset.

**Refuses to overwrite** an existing customer directory — archive
manually first (`git mv customers/<slug> customers/<slug>-archived-<date>`).

**NAICS callout**: if you type a methane or agriculture NAICS code
(prefix `211`/`213`/`111`/`112`), the wizard prints a one-line
stewardship-mode notice citing ADR-0025. Doesn't block; doesn't
change `customer.toml`.

**Deeper walkthrough**: [`customer-onboarding.md`](customer-onboarding.md).

---

## Phase 2 — Scaffold the site

Runs **once per inspection** (or per re-flight of an existing
site). Two variants depending on modality:

### Solar PV

```powershell
python -m tnv wizard site `
    --customer-slug acme-energy `
    --site-name "Permian Block 3" `
    --capacity-mw 75 `
    --flight-date 2026-06-15
```

Creates `sites/<customer>-<site>-<date>/` + the subdirs the rest
of the pipeline expects + writes `site.toml` with the canonical
`[detect]` block. Cascades `[technical_defaults]` and
`[economics_defaults]` out of `customer.toml`.

### Substation

```powershell
python -m tnv wizard substation `
    --customer-slug acme-energy `
    --site-name "Acme Substation Bay 4"
```

Same shape with the substation-specific blocks (10 vs solar's 7).
The NERC CIP classification field has **no Enter-to-accept
default** — you type the four-letter classification verbatim per
the platform's "never silently classify" intent.

### Cascade direction

`customer` (Phase 1) → cascades to ↓ → `site` / `substation`
(Phase 2) → consumed by ↓ → `preflight` (Phase 3) and the per-
modality pipelines (Phase 4).

**Deeper walkthroughs**: [`site-bootstrap.md`](site-bootstrap.md),
[`substation-bootstrap.md`](substation-bootstrap.md).

---

## Phase 3 — Pre-flight gate

Runs **on the morning of flight**, in the field, with the paper
`PRE-FLIGHT-INTAKE.md` form filled in. Fills `[pre_flight_gate]`
+ `[acquisition]` (+ `[flight]` if a DJI Pilot 2 KMZ is supplied)
on an existing `site.toml`.

```powershell
python -m tnv wizard preflight sites\<site-id>
```

The wizard walks the IEC §6.2 acquisition-condition checklist.
**Refuses to mark the checklist complete** when any IEC threshold
fails — `tnv detect` / `tnv substation` won't run against an
unclosed gate. To override (winter capacity check; non-PV-grade
inspection):

```powershell
python -m tnv wizard preflight sites\<site-id> `
    --allow-noncompliant `
    --bypass-reason "winter capacity check; non-PV-grade"
```

Override is recorded in the audit log (queryable later via
Phase 5).

**Deeper walkthrough**:
[`how-to-run.md` § transcribe](how-to-run.md#transcribe-the-pre-flight-checklist).

---

## Phase 4 — Run the pipeline

Runs **post-flight, back at the office**, against the site
directory with the raw R-JPEGs (solar) or thermal/UV/visual frames
(substation) staged under `<site_dir>/raw/`.

### Ingest the SD card first

Before Phase 4 runs against `<site_dir>/raw/`, stage the frames
from the SD card and audit the visible/thermal parity + EXIF (the
"Permian-style" failure where the mission template forgot the
thermal payload surfaces here, not after a wasted detect run):

```powershell
python -m tnv ingest <sd-card-dir>
```

See [`field-reference.md`](field-reference.md) for the M3T/H30T
payload-tab gotchas this check covers.

### Solar PV

```powershell
python -m tnv detect sites\<site-id>
```

Runs the IEC TS 62446-3 Annex B detection pipeline: vendor
dispatch, atmospheric transmittance, NUC EXIF validation, anomaly
classification, production-loss salvage. Writes
`<site_dir>/analysis/anomalies.json` + `summary.json` +
per-anomaly thumbnails.

### Substation

```powershell
python -m tnv substation sites\<site-id>
```

Runs the per-modality substation pipeline (thermal radiometric /
UV corona / visual RGB per `[substation]` block). Writes the
substation-flavored `anomalies.json`.

### Stewardship-mode pipelines

```powershell
# Stewardship per ADR-0025; runs cleanly but isn't actively advancing.
python -m tnv methane sites\<site-id>
python -m tnv agriculture sites\<site-id>
```

Both emit the `pipeline.stewardship_mode_run` audit event (#39) so
fleet usage is visible to a future supersession decision. See
[`stewardship-mode.md`](stewardship-mode.md) for the reactivation
path.

**Deeper walkthrough**: [`how-to-run.md`](how-to-run.md).

---

## Phase 5 — Deliver + audit

Two parallel things happen post-pipeline:

### Deliver the customer bundle

```powershell
# Renders the inspection-report PDF + the offline customer portal HTML
# under <site_dir>/deliverable/.
python -m tnv customer-pdf sites\<site-id>

# Dispatches to the configured delivery channel (email / SFTP / CMMS webhook).
python -m tnv delivery sites\<site-id>
```

The customer portal HTML is offline-safe (thumbnails inlined as
base64). The PDF is the same content via Edge headless.

### Status + audit query

```powershell
# Portfolio rollup across every site (no args) or a single customer.
python -m tnv dashboard
python -m tnv dashboard acme-energy

# Audit-log query — answers compliance-review questions like
# "every blocked pre-flight gate in the last 30 days".
python -m tnv audit-dashboard query `
    --tenant acme `
    --event-type pipeline.preflight_gate_fired `
    --details.blocked true

# SaaS-backend audit log (customer-app API mutations — distinct from
# the per-site JSONL log that audit-dashboard queries).
# Requires TERRANOVA_API_TOKEN env var (dev: `dev-<email>`).
python -m tnv saas-audit tail --n 20
python -m tnv saas-audit query --since 2026-06-01T00:00:00Z --action delete
```

**Deeper walkthrough**:
[`audit-dashboard.md`](audit-dashboard.md) (operator JSONL) +
[`../scoping/audit-logging-arc-2026-06-23.md`](../scoping/audit-logging-arc-2026-06-23.md)
(SaaS API).

---

## Where to look when something goes wrong

| Symptom | Where to look |
|---|---|
| "Which wizard do I run?" | [`wizard-family.md`](wizard-family.md) — decision table + cascade diagram |
| Pre-flight gate refuses to close | [`how-to-run.md` § transcribe](how-to-run.md#transcribe-the-pre-flight-checklist) — IEC §6.2 threshold reference |
| `tnv detect` errored mid-run | [`audit-dashboard.md`](audit-dashboard.md) — query the failing pipeline events |
| "Is methane work allowed?" | [`stewardship-mode.md`](stewardship-mode.md) — ADR-0025 posture + reactivation template |
| Migrating from `bin/tnv-new-*.ps1` | [`migration.md`](migration.md) — 1:1 wizard mapping |

---

## Related work

- [`wizard-family.md`](wizard-family.md) — the wizard family
  rollup with the decision table + cross-wizard cascade diagram.
- [`audit-dashboard.md`](audit-dashboard.md) — every CLI flag for
  the audit-log query surface (Phase 5).
- [`stewardship-mode.md`](stewardship-mode.md) — the ADR-0025
  posture + reactivation template (cited from Phase 1 + Phase 4).
- [`how-to-run.md`](how-to-run.md) — the original Windows-laptop
  setup guide; pre-dates this rollup but covers GUI surfaces this
  CLI walkthrough doesn't.
- [`migration.md`](migration.md) — `bin/tnv-new-*.ps1` ↔ wizard
  mapping for operators migrating from the legacy scripts.

The launcher itself is documented inline in `tnv/_top_launcher.py`
(scoped in
`docs/scoping/three-perspective-evaluation-2026-06-13.md`).
