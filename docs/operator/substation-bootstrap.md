# Substation site-bootstrap wizard

> **See also**: [`wizard-family.md`](wizard-family.md) — landing
> page for all four operator wizards (preflight / customer /
> site / substation) with a quick decision table for "which
> wizard do I run?".

Operator-facing walkthrough for the **New Inspection → Customer
& Site** panel in the operator GUI (vertical = substation;
equivalent CLI: `tnv wizard substation`) — the interactive
scaffolder that creates `sites/<short_id>/` + the canonical
substation `site.toml` for a new substation inspection.

Sibling of the solar [site-bootstrap wizard](site-bootstrap.md).
Set the vertical to **substation** for any substation inspection
— the schema, compliance gates, and per-modality dispatch differ
materially from solar.

The wizard writes the seven canonical blocks the substation
orchestrator (`tnv.substation`) expects: `[site]` / `[customer]` /
`[flight]` / `[substation]` + the three required sub-tables
(`ambient` / `load_context` / `calibration`) + a per-modality sub-
table + `[pre_flight_gate]`.

**NERC CIP classification is a load-bearing safety field.** The
wizard refuses to let you accept a default with Enter for this
field; you must type the four-letter classification verbatim. See
the [NERC CIP classification](#nerc-cip-classification-load-bearing-safety-gate)
section below.

---

## Quick start

**In the operator GUI**: click **New Inspection → Customer & Site**
in the left rail. Pick the customer from the dropdown, set the
vertical to **substation**, type the site name + bay ID + voltage
level (kV) + modality + flight date, and fill the remaining
`[site]` / `[flight]` / `[substation]` blocks. The NERC CIP
classification has its own gate panel — see
[NERC CIP](#nerc-cip-classification-load-bearing-safety-gate)
below. Save the draft when done; the **Submit** gate unlocks
the Process panel once the intake is complete.

<details>
<summary>Power-user CLI</summary>

```powershell
# Preferred — customer profile cascade
tnv wizard substation `
    --customer-slug utility-co `
    --site-name "Acme Substation Bay 4" `
    --bay-id "Bay 4 / 138kV / Breaker 4-3" `
    --voltage-level-kv 138 `
    --modality thermal_radiometric `
    --flight-date 2026-06-15

# Ad-hoc / prospect substation (no customer profile yet)
tnv wizard substation `
    --customer-name "Prospect Utility" `
    --site-name "Demo Substation" `
    --modality thermal_radiometric

# Legacy fixture (site pre-dates the PR #105 pre-flight gate)
tnv wizard substation `
    --customer-slug utility-co `
    --site-name "Legacy Bay 7" `
    --legacy-fixture
```

All CLI flags are optional except the customer identity
(`--customer-slug` OR `--customer-name`); omitted fields prompt
interactively. The wizard accepts both PowerShell-style and POSIX
quoting.

</details>

---

## When to use this wizard vs the solar `tnv wizard site`

| Use the substation wizard if... | Use the solar wizard if... |
|---|---|
| Inspecting substation bays, transformers, breakers, switchgear, transmission lines | Inspecting solar PV arrays, modules, strings, inverters |
| Customer is a utility (e.g. ISO-NE, MISO, IPP) | Customer is a solar asset owner / O&M provider |
| Subject to NERC CIP / FERC compliance | Subject to IEC TS 62446-3 / IEA PVPS T13-10 |
| Modality dispatch needed (thermal, UV corona, visual RGB) | One modality per inspection |
| Ground-level bay inspection geometry (5-15 m AGL) | Aerial PV inspection geometry (30-60 m AGL) |

The two wizards write different `site.toml` schemas — they are not
interchangeable. Picking the wrong one means hand-editing the
output to match the canonical schema for the modality.

---

## Customer profile cascade

When `--customer-slug` is supplied, the wizard reads
`customers/<slug>/customer.toml` and inherits:

| `customer.toml` source | Use in the wizard |
|---|---|
| `[identity].legal_name` | `[customer].name` |
| `[branding].logo_path` (or `logo.png` in the customer dir) | `[customer].logo_path` |
| `[substation_defaults].nerc_cip_default` (optional, NEW) | Surfaced in the NERC CIP safety prompt as a customer-default reference (still typed explicitly — see [NERC CIP](#nerc-cip-classification-load-bearing-safety-gate)) |

Ad-hoc substation sites (no `--customer-slug`, only
`--customer-name`) skip the cascade entirely. The wizard's
`[substation].tenant_id` field falls back to the `_ad_hoc`
sentinel so the audit-log dashboard's single-tenant queries can
distinguish prospect-site results from real-customer results.

### Customer `[substation_defaults]` block

Optional block on `customer.toml` (shipped at PR α of the
substation-arc, #121):

```toml
[substation_defaults]
# Customer's fleet-wide NERC CIP classification convention.
# Surfaced in the wizard's safety prompt as the customer default;
# operators still type the four-letter classification verbatim.
# One of: "BCSI" / "CEII" / "public" / "unknown".
nerc_cip_default = "BCSI"
```

The wizard refuses to accept this value silently — it shows in
the safety-prompt context but the operator still types the
classification explicitly per the "never silently classify"
intent.

---

## Modality dispatch

Substation inspections cover three modalities. The wizard always
asks; `thermal_radiometric` is the prompt default because it's the
only production-shippable modality today.

| Modality | Required paths | Production status | Use case |
|---|---|---|---|
| `thermal_radiometric` | `image_paths` + `telemetry_path` | ✅ Shipped | Standard thermal IR bay inspection |
| `uv_corona` | `video_path` + `telemetry_path` | ⏳ Scaffolded (extractor raises `NotImplementedError`) | UV corona inspection for partial-discharge detection |
| `visual_rgb` | `image_paths` + `telemetry_path` | ⏳ Scaffolded | Visual RGB inspection for surface defects |

The `[substation.calibration]` block carries different fields per
modality:

| Field | `thermal_radiometric` | `uv_corona` / `visual_rgb` |
|---|---|---|
| `sensor_calibration_id` | required | required |
| `calibration_date_utc` | required | required |
| `camera_model` | required | required |
| `assumed_emissivity_value` | required | required |
| `nuc_last_done_utc` | **required** | omitted |
| `assumed_emissivity_table_id` | **required** | omitted |

---

## Question flow

The wizard walks ~25 questions across nine sections:

1. **`[site]` block** — site name, location string, local CRS
   (`EPSG:#####` or blank). `capacity_mw` is forced to 0
   (substations don't carry a generation capacity).
2. **`[flight]` block** — flight date, pilot, pilot credential,
   aircraft. No altitude / GSD / overlap — substation flights are
   bay-level ground inspection; the geometry varies per substation.
3. **`[substation]` top-level** — voltage level (kV), bay id,
   modality.
4. **NERC CIP classification gate** — separate confirmation step
   showing the full safety text + strict typed input. See
   [NERC CIP](#nerc-cip-classification-load-bearing-safety-gate).
5. **`[substation.ambient]` block** — 6 environmental fields
   (air_temp_c, rh_percent, pressure_hpa, wind_avg_m_per_s,
   wind_gust_m_per_s, solar_irradiance_w_per_m2).
6. **`[substation.load_context]` block** — 5 SCADA fields
   (load_percent, phase A/B/C currents, inspection load class).
7. **`[substation.calibration]` block** — 4 base fields + 2
   thermal-only fields when modality is `thermal_radiometric`.
8. **`[substation.<modality>]` block** — per-modality paths.
9. **`[pre_flight_gate]` block** — only if `--legacy-fixture` is
   set; asks for the bypass reason. Fresh sites seed with
   `checklist_completed = false` for the preflight wizard to fill
   post-flight.

⛔ **That block is now load-bearing on the substation path.** Until
2026-09-07 the pre-flight gate ran only on the solar pipeline
(`tnv/analyze.py`), so a substation site with `checklist_completed =
false` processed anyway. It no longer does — `tnv substation` refuses,
exactly as `tnv detect` does for solar.

**What to do after a flight:** transcribe the paper form via the GUI's
**New Inspection → Acquisition conditions** panel, or run
`tnv wizard preflight <site_dir>`.

**If there is genuinely no form** — a hand-flown sortie, a legacy
fixture — set `bypass = true` *and* a non-empty `bypass_reason`. A
bypass without a reason is refused, because an unrecorded decision is
the thing the audit trail exists to prevent.

The gate also refuses a run whose DJI mission file records no thermal
component. That is the December 2025 Permian substation sortie: 220
`_V.JPG`, zero `_T.JPG`, payload never set to record IR, discovered
when the card reached a desk. The check existed from that day and
covered only solar until now.

The final confirm-before-write prompt shows the projected key
fields + auto-generated `short_id` and `location_id`.

---

## NERC CIP classification (load-bearing safety gate)

This is the most consequential field the wizard writes. Getting
it wrong has compliance + audit-trail implications.

The wizard's NERC CIP prompt shows this safety narrative
(verbatim from `tnv/wizard/substation_defaults.NERC_CIP_SAFETY_TEXT`,
which mirrors the platform's example fixture comment):

```
NERC CIP CLASSIFICATION — operator MUST set this explicitly.
  - "public":  the only classification that produces a customer-
               deliverable run. Filming a public-facing bay only.
  - "BCSI":    blocks delivery by design. Utility imagery must
               be cleared before any export.
  - "CEII":    blocks delivery by design. Same as BCSI.
  - "unknown": the platform default. The publishability gate
               forces an explicit decision before delivery.

!!! DO NOT TYPE "public" WITHOUT CONFIRMING THE BAY IS NOT
!!! A BES CYBER ASSET. Type the four-letter classification
!!! verbatim (no Enter-to-accept-default for this field).
```

### Why no default-accept?

PR α's load-bearing decision (resolved via AskUserQuestion before
code) was that this field has **no** Enter-to-accept default. The
wizard uses a strict `ask_exact()` prompt helper that:

- Rejects empty input (the operator can't bypass the question).
- Rejects any value not in the four-element enum.
- Loops until a valid four-letter classification is typed
  verbatim.

This is friction at the safety gate — the right tradeoff for the
platform-owner's explicit "never silently classify" intent. The
example fixture's comment at
`sites/example-substation-2026-05-22/site.toml:32` reads: **"DO NOT
FLIP TO 'public' WITHOUT CONFIRMING THE BAY IS NOT A BES CYBER
ASSET"**. The wizard surfaces this verbatim.

### Publishability implications

Per `tnv.substation`'s publishability gate (see
`PUBLISHABLE_STAGE_SUFFIXES` + the `nerc_cip_classification` check):

- `public` → deliverable run; customer can receive the report.
- `BCSI` → analyze runs but `tnv.delivery` refuses to export.
  Utility imagery is BES Cyber System Information; clearance
  required.
- `CEII` → same as BCSI. Critical Energy Infrastructure
  Information under 18 CFR § 388.113.
- `unknown` → publishability gate fires. Operator must update the
  block before delivery.

### Customer-default override

If `customer.toml` carries `[substation_defaults].nerc_cip_default`,
the wizard surfaces that value in the safety-prompt context. **The
operator still types the classification explicitly** — there is
no shortcut for this field. The customer-default reference is
informational, not an Enter-accept value.

---

## `short_id` and `location_id` generation

| Identifier | Derivation | Example |
|---|---|---|
| `short_id` | `<customer-slug>-<site-name-slug>-<flight-date>` | `utility-co-acme-substation-bay-4-2026-06-15` |
| `location_id` | `<customer-slug>-<site-name-slug>` (no date) | `utility-co-acme-substation-bay-4` |

Same slug logic as the solar wizard (shared via
`tnv/wizard/_common.py`). Operators preserve the YoY-stable
identity by design: re-flights of the same bay on a different date
land on the same `location_id`.

### Collision posture

If the derived `short_id` lands on an existing
`sites/<short_id>/` directory, the wizard refuses + suggests a
unique-suffix re-run:

```
error: sites/utility-co-acme-substation-bay-4-2026-06-15/ already
exists. Re-run with a different --flight-date, --site-name, or
--bay-id, or rename the existing directory first.
```

Same posture as the solar arc — the audit-dashboard's per-site
`audit_log.jsonl` is compliance evidence; clobbering an existing
site risks losing it.

---

## Example transcript

```
$ tnv wizard substation --customer-slug utility-co --site-name "Acme Substation" --bay-id "Bay 4 / 138kV" --voltage-level-kv 138 --modality thermal_radiometric --flight-date 2026-06-15

Substation site-bootstrap wizard — scaffolds a new sites/<id>/
directory + writes the canonical substation site.toml. Press
Enter to accept the [default in brackets]. Ctrl-C aborts;
nothing is written until the final confirm prompt.

NOTE: the NERC CIP classification field has NO default —
operators must type the four-letter classification verbatim.

Customer profile: utility-co (Utility Co)
  Inherited NERC CIP default: 'BCSI' (still confirmed explicitly below)

[site] block
  site name (e.g. 'Acme Substation Bay 4') [Acme Substation]:
  site location (free-form): Reeves County, TX
  local CRS (EPSG:#####; blank if unknown): EPSG:32613

[flight] block
  flight date (YYYY-MM-DD) [2026-06-15]:
  pilot name: J. Martinez
  pilot credential: Part 107 + ITC Level II
  aircraft / camera (e.g. 'FLIR T-865', 'DJI M30T') [DJI M30T]: FLIR T-865

[substation] block
  voltage level (kV) [138]:
  bay id (e.g. 'Bay 4 / 138kV / Breaker 4-3') [Bay 4 / 138kV]:
  modality (thermal_radiometric / uv_corona / visual_rgb) [thermal_radiometric]:

[substation] block — NERC CIP classification gate
NERC CIP CLASSIFICATION — operator MUST set this explicitly.
  - "public":  the only classification that produces a customer-
               deliverable run. Filming a public-facing bay only.
  - "BCSI":    blocks delivery by design. Utility imagery must
               be cleared before any export.
  - "CEII":    blocks delivery by design. Same as BCSI.
  - "unknown": the platform default. The publishability gate
               forces an explicit decision before delivery.

!!! DO NOT TYPE "public" WITHOUT CONFIRMING THE BAY IS NOT
!!! A BES CYBER ASSET. Type the four-letter classification
!!! verbatim (no Enter-to-accept-default for this field).

  customer.toml default: 'BCSI' (type explicitly below to confirm)
  type the NERC CIP classification (BCSI / CEII / public / unknown): BCSI

[substation.ambient] block — on-site measurements at inspection time
  air temperature (C) [25.0]: 31.2
  relative humidity (%) [50.0]: 38
  atmospheric pressure (hPa) [1013.0]:
  mean wind speed (m/s) [2.0]: 1.8
  peak wind gust (m/s; ISO 18434-1 ceiling 5) [3.5]:
  solar irradiance (W/m^2, for ASTM E1934 check) [700.0]:

[substation.load_context] block — SCADA readings at inspection time
  load percent (% of nameplate; NETA wants >= 30) [65.0]: 72
  phase A current (A) [450.0]: 488
  phase B current (A) [450.0]: 491
  phase C current (A) [450.0]: 485
  inspection load class (full_load / reduced_load / light_load / unknown) [full_load]:

[substation.calibration] block
  sensor calibration ID [FLIR-T-865-CAL-2026-06]:
  calibration date (ISO 8601, e.g. 2026-04-15T00:00:00Z) [2026-06-01T00:00:00Z]:
  camera model (defaults to aircraft string) [FLIR T-865]:
  assumed emissivity (mission-wide) [0.85]:
  NUC last-done UTC (ISO 8601) [2026-06-15T08:00:00Z]:
  assumed emissivity table id [mixed_conservative]:

[substation.thermal_radiometric] block — input paths
  image path(s) — comma-separated, relative to site dir [raw/thermal/]:
  telemetry path (relative to site dir) [raw/telemetry/flight_log.csv]:

About to write:
  sites/utility-co-acme-substation-2026-06-15/site.toml
  location_id   = 'utility-co-acme-substation'
  customer      = utility-co / 'Utility Co'
  flight        = 2026-06-15 / FLIR T-865
  substation    = 138 kV bay 'Bay 4 / 138kV'
  modality      = thermal_radiometric
  NERC CIP      = BCSI
Write to disk? [Y/n] y

wrote sites/utility-co-acme-substation-2026-06-15/site.toml
  short_id     = utility-co-acme-substation-2026-06-15
  location_id  = utility-co-acme-substation
  modality     = thermal_radiometric
  NERC CIP     = BCSI
  subdirs      = 6 created
```

---

## Subdirectory scaffold

The wizard creates six canonical subdirectories matching the
substation orchestrator's expectations:

```
sites/<short_id>/
├── site.toml
├── raw/
│   ├── thermal/              # IR_*.JPG frames
│   └── telemetry/            # flight log CSVs
├── terra-project/            # DJI Terra project files (optional ortho)
├── analysis/                 # tnv.substation outputs
├── deliverable/              # final customer bundle (gated on NERC CIP)
└── logs/                     # per-stage audit logs
```

Note the substation scaffold differs from solar's:
`raw/flight-photos/` is `raw/thermal/` here (per the convention in
`tnv.substation.thermal`); no `analysis/anomaly-tiles/` subdir
(substation doesn't have an anomaly-tiles convention yet);
`pix4d-project/` is omitted (substation rarely uses Pix4D).

---

## Audit-event emit

The wizard emits one `operator.wizard_completed` event on a
successful run, landing in `<site_dir>/analysis/audit_log.jsonl`
via `tnv.audit_log.emit`. Payload carries:

- `wizard_kind = "substation"` (vs solar's `"site"`).
- `domain = "substation"` at the event level.
- `modality` (one of the three substation modalities).
- `nerc_cip_classification` (the operator-typed value).
- `voltage_level_kv`, `customer_slug`, `short_id`, `location_id`.
- `fields_written` list (dotted TOML paths the wizard touched).
- `subdirs_created` list.

`wizard_kind = "substation"` is reserved in the preflight arc's
`KNOWN_EVENT_TYPES` narrative, so no schema update was needed at
the audit-log layer.

---

## Migrating from `bin/tnv-new-site.ps1`

The PS1 still works (with a `Write-Warning` deprecation banner)
but it doesn't write the `[substation]` block at all. Substation
operators who use the PS1 today have to hand-edit:

- Delete the `[loss_model]` block (substation doesn't carry one).
- Delete the `[acquisition]` block (substation has its own per-
  modality calibration block).
- Add the entire `[substation]` + 3 sub-tables + per-modality
  sub-table by hand (~50 lines of TOML).
- Set the NERC CIP classification (and remember the "never
  silently classify" intent).

That's ~50 lines of TOML to add + ~15 lines to delete per site,
with no schema validation at edit time. The wizard does all of
this correctly + emits the audit event + sets the audit-dashboard
tenant-isolation gate field.

Migrate by replacing:

```powershell
# Old (deprecated)
.\bin\tnv-new-site.ps1 -CustomerSlug utility-co -SiteName "Acme Substation" -CapacityMW 0 -FlightDate 2026-06-15
```

with **New Inspection → Customer & Site** in the operator GUI
(vertical = substation), or the equivalent CLI:

```powershell
# New (CLI)
tnv wizard substation --customer-slug utility-co --site-name "Acme Substation" --flight-date 2026-06-15
```

The substation wizard prompts interactively for fields the PS1
couldn't infer (NERC CIP, modality, bay id, voltage level, the
three sub-table blocks).

---

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `error: pass --customer-slug <slug> ... OR --customer-name <name>` | Neither identity flag supplied; the wizard requires one. |
| `error: customer profile not found: customers/<slug>/customer.toml` | `--customer-slug` points at a directory that doesn't exist. Run `bin/tnv-new-customer.ps1` first or switch to `--customer-name <name>` for an ad-hoc site. |
| `invalid; type one of: BCSI / CEII / public / unknown` | NERC CIP prompt rejected your input. Type one of the four classifications verbatim (case-sensitive). |
| `this field has no default; type one of the allowed values` | NERC CIP prompt rejected an empty Enter. The field has no default — type a classification explicitly. |
| `error: sites/<short_id>/ already exists.` | Collision (see [collision posture](#collision-posture)). Re-run with a different `--flight-date` / `--site-name` / `--bay-id`. |
| `wizard aborted at confirm prompt; nothing written.` | Operator answered `n` at the final confirm. Re-run when ready. |
| `tnv.substation: [substation].nerc_cip_classification='unknown' blocks delivery` | The wizard wrote `unknown` (or you left a fresh site without typing a value). Re-run the wizard or hand-edit the field. |
| `customer.toml [substation_defaults].nerc_cip_default=... not in {BCSI, CEII, public, unknown}` | Invalid value in the customer profile. The wizard logs a warning + ignores it. Fix the customer.toml. |

---

## Related work

- Arc scoping memo: `docs/scoping/operator-wizard-substation-arc-2026-06-07.md`
- Solar wizard (sibling): [`docs/operator/site-bootstrap.md`](site-bootstrap.md)
- Customer-profile schema: `customers/_template/customer.toml`
  (now documents the optional `[substation_defaults]` block)
- Customer onboarding SOP: `docs/customer-onboarding-process.md`
  Phase 4.1 covers when in the customer lifecycle to invoke this
  wizard.
- Audit-log dashboard (consumer of `[substation].tenant_id`):
  [`docs/operator/audit-dashboard.md`](audit-dashboard.md).
- Substation orchestrator (canonical schema reference):
  `tnv/substation.py` + `sites/example-substation-2026-05-22/site.toml`.
