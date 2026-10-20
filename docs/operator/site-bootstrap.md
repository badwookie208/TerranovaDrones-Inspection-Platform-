# Site-bootstrap wizard

> **See also**: [`wizard-family.md`](wizard-family.md) — landing
> page for all four operator wizards (preflight / customer /
> site / substation) with a quick decision table for "which
> wizard do I run?".

Operator-facing walkthrough for the **New Inspection → Customer
& Site** panel in the operator GUI (vertical = solar; equivalent
CLI: `tnv wizard site`) — the interactive scaffolder that creates
`sites/<short_id>/` + the canonical `site.toml` for a new
inspection.

Replaces `bin/tnv-new-site.ps1` as the recommended bootstrap path
(the PS1 still works under the coexist+deprecate posture from Q1
of the [arc scoping memo](../scoping/operator-wizard-site-arc-2026-06-07.md);
see *Migrating from PS1* below).

The wizard writes seven canonical blocks the pipeline expects:
`[site]` / `[customer]` / `[flight]` / `[detect]` / `[loss_model]`
/ `[pre_flight_gate]` / `[acquisition]`. The `[detect]` block is
the one PS1 doesn't write — it carries the `tenant_id` field the
[audit-log dashboard](audit-dashboard.md)'s fleet-compliance gate
keys on.

---

## Quick start

**In the operator GUI**: click **New Inspection → Customer & Site**
in the left rail. Pick the customer from the dropdown, type the
site name + flight date + DC capacity (MW), set the vertical to
**Solar**, and fill the remaining `[site]` / `[flight]` /
`[detect]` / `[loss_model]` fields. Save the draft when done — the
panel auto-cascades defaults from the customer profile, persists
to `sites/<short_id>/.intake-draft.toml`, and the **Submit** gate
unlocks the Process panel once the intake is complete.

<details>
<summary>Power-user CLI</summary>

```powershell
# Preferred — customer profile cascade
tnv wizard site `
    --customer-slug acme-energy `
    --site-name "Permian Block 3" `
    --capacity-mw 75 `
    --flight-date 2026-06-15

# Ad-hoc / prospect site (no customer profile yet)
tnv wizard site `
    --customer-name "Prospect Co" `
    --site-name "Demo Site" `
    --capacity-mw 50

# Legacy fixture (site pre-dates the PR #105 pre-flight gate)
tnv wizard site `
    --customer-slug acme-energy `
    --site-name "Bighorn Legacy" `
    --capacity-mw 120 `
    --legacy-fixture
```

CLI args mirror `bin/tnv-new-site.ps1`'s parameter shape exactly,
so existing runbooks port mechanically — replace
`.\bin\tnv-new-site.ps1` with `tnv wizard site` and the rest of
the line stays the same.

</details>

---

## Customer profile cascade

When `--customer-slug` is supplied, the wizard reads
`customers/<slug>/customer.toml` and inherits:

| `customer.toml` source | Cascades to `site.toml` |
|---|---|
| `[identity].legal_name` | `[customer].name` |
| `[branding].logo_path` (or `logo.png` in the customer dir) | `[customer].logo_path` |
| `[technical_defaults].module_w_dc` | `[loss_model].module_w_dc` |
| `[economics_defaults].specific_yield_kwh_per_kw` | `[loss_model].specific_yield_kwh_per_kw` |
| `[economics_defaults].tariff_usd_per_kwh` | `[loss_model].tariff_usd_per_kwh` |
| `[economics_defaults].performance_ratio` | `[loss_model].performance_ratio` |
| `[portfolio].inspection_cadence` | (display-only; not written) |

The wizard prompts for each cascaded value with the inherited
value as the bracketed default. Press Enter to accept; type a
value to override per-site.

Ad-hoc sites (no `--customer-slug`, only `--customer-name`) fall
back to platform defaults for yield (1800 kWh/kW), tariff ($0.05/kWh)
and performance ratio (0.83). The **module nameplate (W DC) has no
default**: the wizard asks until you type it, the customer form refuses
to save without it, and Analyze stops and names the field if a site.toml
lacks it — every MW and $ figure multiplies by it, and a default once sat
silently behind a customer's 405 W modules.

---

## Per-aircraft defaults

The wizard's `[flight]` block defaults adapt to the aircraft you
type. Supplied as the "press Enter to accept" defaults for the
altitude, GSD, overlap, and photogrammetry fields.

| Aircraft | Altitude (m AGL) | Thermal GSD (cm) | Overlap | Photogrammetry |
|---|---|---|---|---|
| M3T | 40 | 4.7 | 80 / 80 | DJI Terra (radiometric, Scene=Field) |
| M30T | 40 | 4.0 | 80 / 80 | DJI Terra (radiometric, Scene=Field) |
| H20T | 50 | 4.5 | 80 / 80 | DJI Terra (radiometric, Scene=Field) |
| H30T | 60 | 5.0 | 80 / 80 | DJI Terra (radiometric, Scene=Field) |
| XT2 | 40 | 5.0 | 80 / 80 | DJI Terra (radiometric, Scene=Field) |
| (other) | 40 | 4.7 | 80 / 80 | DJI Terra (radiometric, Scene=Field) |

Generate a boundary KML with `tnv docs mission-template` and
match its geometry. No `templates/mission_templates/` directory exists;
this text used to point at one.
Operators typing a camera not in the table get the M3T-shaped
fallback rather than a crash, so future thermal payloads work
without code changes.

---

## Question flow

The wizard walks ~15 questions across five sections:

1. **`[site]` block** — site name, DC capacity (MW), location
   string, local CRS (`EPSG:#####` or blank).
2. **`[flight]` block** — date, pilot, pilot credential,
   aircraft, altitude AGL, thermal GSD, overlap, photogrammetry
   tool.
3. **`[detect]` block** — `source_type` (`validated_ortho` or
   `rjpeg_frame`), sensor calibration ID, calibration date,
   ortho path (validated_ortho) or frames dir (rjpeg_frame).
4. **`[loss_model]` block** — module nameplate, specific yield,
   tariff, performance ratio (with cascade defaults pre-filled).
5. **`[pre_flight_gate]` block** — only if `--legacy-fixture` is
   set; asks for the bypass reason. Fresh sites seed the block
   with `checklist_completed = false` so the preflight wizard can
   fill it post-flight.

After the last question the wizard prints a summary + the auto-
generated `short_id` and `location_id`, then asks "Write to disk?
[Y/n]" — `n` aborts cleanly without touching the filesystem.

---

## `short_id` and `location_id` generation

| Identifier | Derivation | Example |
|---|---|---|
| `short_id` | `<customer-slug>-<site-name-slug>-<flight-date>` | `acme-energy-permian-block-3-2026-06-15` |
| `location_id` | `<customer-slug>-<site-name-slug>` (no date) | `acme-energy-permian-block-3` |

`location_id` is the YoY-stable cross-inspection identity field
introduced by PR #89 of the YoY trend arc. Writing it explicitly
(rather than letting `tnv.site_history.derive_location_id_from_
short_id` fall back to a trailing-date regex) means re-flights of
the same physical site land on the same `location_id` by design.

Slug rules: lowercase, alphanumeric runs separated by single
hyphens, leading and trailing hyphens stripped. Matches the slug
logic at `bin/tnv-new-site.ps1:106` exactly — both surfaces land
at the same directory.

---

## `short_id` collision posture

If the derived `short_id` lands on an existing `sites/<short_id>/`
directory, the wizard refuses + suggests a unique-suffix re-run:

```
error: sites/acme-energy-permian-block-3-2026-06-15/ already
exists. Re-run with a different --flight-date, --site-name, or
rename the existing directory first.
```

Clobbering an existing site would risk losing the per-site
`analysis/audit_log.jsonl` evidence the audit-log dashboard arc
relies on; the [arc scoping memo's Q1 resolution](../scoping/operator-wizard-site-arc-2026-06-07.md)
locks the refuse posture for v1.

---

## Example transcript

```
$ tnv wizard site --customer-slug acme-energy --site-name "Permian Block 3" --capacity-mw 75 --flight-date 2026-06-15

Site-bootstrap wizard — scaffolds a new sites/<id>/ directory +
writes the canonical site.toml. Press Enter to accept the
[default in brackets]. Ctrl-C aborts; nothing is written until
the final confirm prompt.

Customer profile: acme-energy (Acme Energy Holdings)
  Inherited: module_w_dc=600W; specific_yield=1900;
  tariff=$0.055/kWh; PR=0.85
  Inspection cadence: annual

[site] block
  site name [Permian Block 3]:
  site DC capacity (MW): 75
  site location (free-form): Permian Basin, Reeves County, TX
  local CRS (EPSG:#####; blank if unknown): EPSG:32613

[flight] block
  flight date (YYYY-MM-DD) [2026-06-15]:
  pilot name: J. Martinez
  pilot credential: Part 107 + ITC Level II
  aircraft / camera (M3T/M30T/H20T/H30T/XT2) [M3T]:
  altitude (m AGL) [40.0]:
  thermal GSD (cm) [4.7]:
  overlap (side / front pct) [80 / 80]:
  photogrammetry tool [DJI Terra (radiometric, Scene=Field)]:

[detect] block — audit-dashboard tenant-isolation gate
  source_type (validated_ortho / rjpeg_frame) [validated_ortho]:
  sensor calibration ID [M3T-SN00000-2026-06-cal]:
  calibration date (YYYY-MM-DDTHH:MM:SS+00:00) [2026-06-15T00:00:00+00:00]:
  ortho path (relative to site dir) [terra-project/map/result.tif]:

[loss_model] block
  module nameplate (W DC) [600.0]:
  specific yield (kWh/kW) [1900.0]:
  tariff ($/kWh) [0.055]:
  performance ratio (0-1) [0.85]:

About to write:
  sites/acme-energy-permian-block-3-2026-06-15/site.toml
  location_id = 'acme-energy-permian-block-3' (YoY identity)
  customer = acme-energy / 'Acme Energy Holdings'
  flight = 2026-06-15 / M3T @ 40.0 m AGL
  detect.source_type = validated_ortho
Write to disk? [Y/n] y

wrote sites/acme-energy-permian-block-3-2026-06-15/site.toml
  short_id    = acme-energy-permian-block-3-2026-06-15
  location_id = acme-energy-permian-block-3
  subdirs     = 7 created
```

---

## Subdirectory scaffold

The wizard creates the seven canonical subdirectories the rest of
the pipeline expects (matching `bin/tnv-new-site.ps1:120-123`):

```
sites/<short_id>/
├── site.toml
├── raw/flight-photos/        # SD-card thermal + visible frames
├── terra-project/            # DJI Terra project files
├── pix4d-project/            # Pix4Dmapper (optional)
├── analysis/                 # tnv.analyze outputs
│   └── anomaly-tiles/        # per-anomaly thumbnails
├── deliverable/              # final customer bundle
└── logs/                     # per-stage audit logs
```

---

## Audit-event emit

The wizard emits one `operator.wizard_completed` event (event #37)
on a successful run, landing in
`<site_dir>/analysis/audit_log.jsonl` via `tnv.audit_log.emit`.
Payload carries `wizard_kind = "site"`, the list of TOML fields
written, the resolved `short_id` and `location_id`, the customer
slug (or `_ad_hoc` sentinel), the chosen `source_type`, the
`legacy_fixture` flag, and the list of subdirs created.

`wizard_kind = "site"` is reserved in the preflight arc's
`KNOWN_EVENT_TYPES` annotation, so no schema update was needed at
the audit-log layer.

---

## Migrating from `bin/tnv-new-site.ps1`

The PS1 still works (see *Deprecation* below) but the recommended
path is **New Inspection → Customer & Site** in the operator GUI,
or the equivalent CLI `tnv wizard site` with the same parameters:

```powershell
# Old
.\bin\tnv-new-site.ps1 -CustomerSlug acme-energy -SiteName "Permian Block 3" -CapacityMW 75 -FlightDate 2026-06-15

# New (CLI)
tnv wizard site --customer-slug acme-energy --site-name "Permian Block 3" --capacity-mw 75 --flight-date 2026-06-15
```

The wizard (and the GUI panel) fill three blocks the PS1 doesn't:

- `[site].location_id` — explicit YoY-stable identity (PS1 left
  this implicit; `tnv.site_history` fell back to a trailing-date
  regex that happened to work but wasn't by design).
- `[detect]` block — required by `tnv.detect` and by the
  audit-log dashboard's tenant-isolation gate. PS1-bootstrapped
  sites have to hand-edit this in before the **Audit log** tab
  (or `tnv audit-dashboard`) can find them.
- `[pre_flight_gate]` block — empty `checklist_completed = false`
  on fresh sites (the preflight wizard fills it post-flight) or
  `bypass = true` for legacy fixtures.

### Deprecation

`bin/tnv-new-site.ps1` prints a `Write-Warning` banner on every
run pointing at this wizard. (The banner's wording is source-of-
truth in the PS1 script itself; if it drifts from the shim form,
file an issue.) The PS1 will be removed in a future arc once
telemetry shows operators have migrated; until then runbooks that
haven't been updated keep functioning.

---

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `error: pass --customer-slug <slug> ... OR --customer-name <name>` | Neither identity flag supplied; the wizard requires one. |
| `error: customer profile not found: customers/<slug>/customer.toml` | `--customer-slug` points at a directory that doesn't exist. Either run `bin/tnv-new-customer.ps1` first or switch to `--customer-name <name>` for an ad-hoc site. |
| `error: sites/<short_id>/ already exists.` | `short_id` collision (see *collision posture* above). Re-run with a different `--flight-date` or `--site-name`. |
| `wizard aborted at confirm prompt; nothing written.` | Operator answered `n` at the final confirm. Re-run when ready. |
| `error: repo-root is not a directory: <path>` | `--repo-root` defaults to the current working directory; override only if you're running the wizard from outside the repo. |

---

## Related work

- Arc scoping memo: `docs/scoping/operator-wizard-site-arc-2026-06-07.md`
- Preflight wizard (sibling): `docs/operator/audit-dashboard.md` is
  the closest doc-style template; `tnv/wizard/preflight.py` is the
  closest code-style template.
- Customer-profile schema: `customers/_template/customer.toml`.
- Customer onboarding SOP: `docs/customer-onboarding-process.md`
  Phase 4.1 covers when in the customer lifecycle to invoke this
  wizard.
- Audit-log dashboard (consumer of `[detect].tenant_id`):
  `docs/operator/audit-dashboard.md`.
