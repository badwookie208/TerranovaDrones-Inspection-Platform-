# How to run the Terranova platform

End-to-end guide for the office operator, from a freshly-imaged
Windows laptop to a delivered customer PDF.

If you've used the platform before and just need a refresher, jump to
[Day-of-flight workflow](#day-of-flight-workflow). If a PS1 wizard
you remember isn't where you expect it, see
[`migration.md`](migration.md) — most of those flows now live inside
the GUI.

> **Looking for the GUI-first end-to-end walkthrough?** See
> [`daily-workflow.md`](daily-workflow.md) for the five-phase
> map (customer → site → preflight → pipeline → deliver +
> audit), GUI-primary with collapsed Power-user CLI sidebars.
> This page covers Windows setup + GUI; that page covers the
> full per-phase walkthrough end-to-end.

> **Stewardship-mode notice**: methane + agriculture inspection
> workflows are in stewardship mode per
> [ADR-0025](../adr/ADR-0025-platform-focus-solar-substation.md).
> Pipelines run unchanged for existing operators; new investment
> in those domains is paused. See
> [`stewardship-mode.md`](stewardship-mode.md) for the
> operational details (runtime emit, pytest marker discipline,
> customer-wizard NAICS callout, reactivation path).

---

## Quick start (the four-step happy path)

1. **Install** once per laptop: `.\install.ps1`
2. **Launch** from Start Menu → *Terranova Drones → Terranova Operator*
3. **New inspection** wizard inside the GUI: Customer → Vertical →
   Ingest → Validate → Process → Review → Deliver
4. **Hand off** the bundle in `sites/<site-id>/deliverable/`

That's the loop. The rest of this doc fills in the detail.

---

## 1. Prerequisites

### Hardware

| Item | Minimum |
|---|---|
| OS | Windows 10/11 |
| RAM | 16 GB (32 GB strongly preferred for DJI Terra on utility-scale sites) |
| Disk | 256 GB free on `C:` (a single flight is ~80 GB of raw frames before Terra reconstructs) |
| GPU | Recommended for DJI Terra; not required for `tnv/` |

### Drone fleet

The platform's mission templates and ingest validators currently
target the DJI Mavic 3 Thermal (M3T) and the DJI Matrice 400 with the
H30T payload. Other dual-payload thermal cameras (XT2, H20T, M30T) are
accepted by the ingest auditor but the mission templates aren't
provided.

### External software

- **DJI Terra** (licensed, per-laptop) — primary radiometric
  reconstruction.
- **Pix4Dmapper** (optional, customer-required only) — fallback
  reconstruction.
- **Microsoft Edge** — used headlessly for HTML → PDF report
  rendering. Ships with Windows 10/11.

### Permits & credentials

- Part 107 sUAS pilot certificate (US).
- LAANC authorization for the flight area (or equivalent waiver).
- Site access — usually a per-customer agreement; `customer.toml`'s
  `[operations]` block records badge / LOTO / escort requirements.

---

## 2. Installation

### One-shot

From an elevated PowerShell prompt in the cloned repo:

```powershell
.\install.ps1
```

The installer runs nine steps idempotently:

1. System checks (Windows version, RAM, free disk).
2. `winget` package manager.
3. Python 3.13 via `winget` if not already present.
4. Pandoc (markdown → HTML for reports).
5. Microsoft Edge verification.
6. Repo venv + pinned dependencies (`pip install -r requirements.txt`,
   3–5 min on first run).
7. Smoke test (imports the scientific stack, prints versions).
8. **Start Menu shortcut** at
   `Programs/Terranova Drones/Terranova Operator.lnk` pointing at
   `venv\Scripts\pythonw.exe bin\launch_operator.pyw`.
9. DJI Terra check — prompts if not detected.

If anything fails, fix the underlying issue and re-run; the script is
idempotent. Pass `-SkipDjiTerra` if you're re-running on a laptop that
already has Terra activated and just want to refresh the venv.

### Verifying the install

After it finishes you should be able to:

```powershell
# From any PowerShell prompt:
& "$env:USERPROFILE\TerranovaDrones-Inspection-Platform\venv\Scripts\pythonw.exe" `
  "$env:USERPROFILE\TerranovaDrones-Inspection-Platform\bin\launch_operator.pyw"
```

Or just click *Terranova Operator* in the Start Menu. The shell opens
with five tabs (Customers, Sites & Inspections, New Inspection,
Dashboard, Audit).

---

## 3. First-time setup

### Activate DJI Terra

DJI Terra licenses are per-laptop. Launch Terra once, sign into the
DJI account, activate the seat. This isn't scripted — it has to be a
human-in-the-loop step.

### Create your first customer

In the operator GUI:

1. Open the **Customers** tab.
2. Click **New customer…**.
3. Fill the four tabs (Identity / Contacts / Portfolio / Delivery).
   At minimum you need a **Legal name** and the auto-derived **slug**;
   everything else can be filled later by editing the customer.

The slug becomes the folder name under `customers/<slug>/` and the
key used by every site's `[customer].slug` to bind back to a customer.
Slugs are immutable after creation — pick once.

### Bring over an existing customer

If the customer was previously created by `bin/tnv-new-customer.ps1`
the GUI picks it up automatically — there's no migration step. The
form's edit path preserves any hand-edited TOML sections
(`[technical_defaults]`, `[branding]`, `[notes]`, etc.) so it's safe
to use the GUI on a legacy customer.

---

## 4. Day-of-flight workflow

### Before the flight

1. **Open the wizard** — Customers tab → double-click the customer →
   **New inspection…** button.
   *(Or jump straight to the **New Inspection** tab; the wizard's
   first page will let you pick the customer there.)*
2. **Choose vertical** — Solar PV / Methane / Substation / Agriculture.
   This decides which `tnv/` orchestrator runs in the Process step.
3. **Confirm site folder.** If this customer has previous inspections
   you can re-flight an existing site folder; otherwise leave the site
   list unselected and the wizard will let you create a fresh
   `sites/<id>/` later.

### Flying

Standard DJI Pilot 2 mission planning. Templates in
the mission template generated by `tnv docs mission-template`
(there is no `templates/mission_templates/` directory, and no `.kmz`
ships in the repo — this text used to point at one):

- `m3t-pv-area-route.kmz` — M3T dual-payload, 40 m AGL, 80/80 overlap,
  R-JPEG, Solar Panel emissivity.
- `m400-h30t-pv-area-route.kmz` — M400 + H30T, 60 m AGL, longer-range
  payload for utility sites.

Acquisition condition checklist for IEC TS 62446-3 compliance is in
`docs/operator/field-reference.md` §3. The short version:

- Sun ≥ 600 W/m² irradiance at array plane.
- Wind ≤ 4 m/s sustained.
- ΔT (cell-to-ambient) ≥ 30 °C.
- Clear sky preferred; thin cirrus OK; cumulus → reschedule.

### After the flight

The SD card has interleaved `*_V.JPG` (visible) and `*_T.JPG`
(thermal) frames. Don't pre-process or rename them.

**Ingest in the GUI:**

1. Wizard → Ingest page.
2. Click **Browse…** and pick the SD-card folder.
3. Click **Audit folder**.

The Ingest worker runs `tnv.ingest.audit_folder`:

- Counts visible vs thermal frames; flags parity mismatch (the
  Permian-style failure where the mission template forgot to enable
  the thermal payload).
- Reads EXIF on a sample of thermal frames; verifies camera model,
  emissivity (0.85–0.95 expected for PV), reflected-apparent temp
  (≠ DJI 25 °C default), and image dimensions match the camera's
  thermal sensor.
- Surfaces every issue / warning in the log pane.

If Ingest passes you can move forward. If it fails, fix the input
folder and re-audit — Next stays disabled until the report passes.

### Transcribe the pre-flight checklist

The platform refuses to run `tnv.analyze` on a site whose operator
hasn't transcribed the paper `PRE-FLIGHT-INTAKE.md` form into the
`[pre_flight_gate]` block of `site.toml`. Closes the audit gap where
a forgotten paper form left no platform-side trace.

**Recommended path — operator GUI**: open **New Inspection →
Acquisition conditions** in the operator GUI; transcribe the
paper `PRE-FLIGHT-INTAKE.md` form into the fields shown. The
Submit gate refuses to activate when any IEC threshold fails; the
Process panel stays locked behind that gate.

<details>
<summary>Power-user CLI</summary>

```
tnv wizard preflight sites\<site-id>
```

</details>

Walks you through ~12 questions mirroring the paper form: who confirmed,
when, the IEC §6.2 acquisition values (irradiance / wind / sun
elevation), and the optional DJI Pilot 2 KMZ path. The wizard
auto-populates `[flight]` block fields when you supply a parseable
KMZ, refuses to mark the checklist complete when an IEC threshold
fails (use `--allow-noncompliant --bypass-reason "<reason>"` to override and record
the *why* in the audit log), and confirms before writing.

Example transcript with KMZ auto-populate (CLI form shown; the
GUI surfaces the same fields in the Acquisition conditions
panel):

```
$ tnv wizard preflight sites\acme-east-2026-06-07
PRE-FLIGHT-INTAKE wizard for sites\acme-east-2026-06-07
Confirmed by (pilot name): A. Operator
DJI Pilot 2 KMZ path (or blank to skip): missions\acme-east.kmz
  KMZ parsed: 18 waypoints, altitude 40m AGL, gimbal -90°.
Irradiance at array plane (W/m²): 820
Wind avg (m/s): 2.4
...
Confirm: write 14 field(s) to site.toml? [Y/n] y
wrote 14 field(s) to sites\acme-east-2026-06-07\site.toml
```

**Advanced — hand-edit `site.toml`:**

For operators who prefer copy-paste over the interactive prompts, see
[`customers/_template/PRE-FLIGHT-INTAKE-COMPLETED.toml.example`](../../customers/_template/PRE-FLIGHT-INTAKE-COMPLETED.toml.example)
for a fully-filled `[pre_flight_gate]` + `[acquisition]` + `[flight]`
block layout. The wizard is the canonical transcription path because
it enforces the IEC §6.2 gate, parses the KMZ, and emits the
`operator.wizard_completed` audit event — the hand-edit path skips
all three.

### Reconstruction (external — DJI Terra)

The wizard pauses here. Run Terra outside the GUI:

1. Open DJI Terra → New Project → Mission = **Field**.
2. Add the thermal frames.
3. **Reconstruction settings** (critical):
   - Radiometric Processing = **ON**
   - Reflective Object = **Solar Panel**
   - Output GeoTIFF, float32, single band, °C
4. Run reconstruction. On utility-scale sites this can take 1–4 hours;
   the platform doesn't try to script it.

> ⚠️ **Silent failure to watch for:** Terra can emit a uint8 4-band
> RGBA visualization that *looks* thermal but carries no temperature
> data. The next step (Validate) catches this; trust it.

When Terra finishes you'll have `terra-project/map/result.tif` (or
similar; the path depends on the Terra project structure).

### Validate the radiometric ortho

Back in the wizard's Validate page:

1. Click **Browse…** and pick Terra's `result.tif`.
2. Click **Validate**.

The Validate worker runs `tnv.validate.validate_ortho`:

- Confirms the ortho is **radiometric** (single-band float32, units
  °C), not the visualization fallback above.
- Confirms GSD ≤ 5 cm/px (IEC TS 62446-3 §6.4 ceiling). Sites needing
  cell-level anomalies should be ≤ 3 cm/px.
- Spot-checks pixel value distribution against plausible PV-under-sun
  temps (-20 °C to 95 °C).
- Surfaces issues / warnings in the log pane.

A failed Validate is a hard gate — fix the reconstruction settings
and re-export from Terra before the wizard will let you proceed.

### Process the pipeline

Process page → click **Run pipeline**. The wizard's `ProcessWorker`
runs the per-vertical orchestrator on a background thread:

| Vertical | Stages |
|---|---|
| Solar | Detect (ML inference) → Analyze (classify + production loss + punchlist) → Report (Jinja2 + Edge PDF) |
| Methane | Methane (OGI / TDLAS extractors + inference) → Report |
| Substation | Substation (with NERC CIP gate) → Report |
| Agriculture | Agriculture (multispectral / RGB) → Report |

Stages appear in a checklist:
- `[ ]` pending
- `[…]` running
- `[✓]` done
- `[✗]` failed

You can **Cancel** between stages; in-flight stages don't get
interrupted mid-call but the next stage won't start. A failed stage
leaves later ones on `[ ]` so you can see exactly where it stopped.

The log pane streams every line the underlying `tnv.*` modules emit.

---

## 5. Review and deliver

### Review the punchlist

After Process completes, Review page shows the classified anomalies
in a table:

| Column | What |
|---|---|
| Priority | P0 (immediate) / P1 / P2 / P3 — HelioSight banding |
| Address | `INV-NN/STR-NN/MOD-NN` when site map is available |
| Class | IEC anomaly class (bypass diode, PID, soiling, etc.) |
| Severity | High / Medium-High / Medium / Low |
| ΔT (°C) | Signed temperature delta |
| Confidence | 0–1 from the classifier |
| kW lost | Per-anomaly affected DC capacity |
| Annual $ loss | Production loss at the customer's tariff |

Priority cells are colored: P0 red, P1 orange, P2 yellow, P3 light
green. The stats row above the table summarizes priority counts +
high-severity count + annual $ loss.

Sortable by any column. Skim P0/P1 first.

### Deliver the bundle

Deliver page lists the files in `sites/<site-id>/deliverable/`:

```
<site-id>_<flight-date>_inspection-report.pdf      # branded customer PDF
<site-id>_<flight-date>_anomalies.kml              # for Google Earth / GIS
<site-id>_<flight-date>_anomalies.geojson          # for modern GIS workflows
<site-id>_<flight-date>_anomalies.xlsx             # O&M routing punch list
<site-id>_<flight-date>_thermal_ortho.tif          # raw radiometric (customer-owned)
<site-id>_<flight-date>_rgb_ortho.tif              # raw RGB
<site-id>_<flight-date>_compliance.pdf             # IEC acquisition log
README.txt                                          # what's in the bundle
```

Click **Open deliverable folder** to launch Explorer at the bundle so
you can pick files for the customer.

**Pushing to the customer** still lives in the PS1 wizards as of v1
(see [Advanced / devops](#9-advanced--devops-scripts)) — the GUI
opens the folder; sending the bundle (signed link / email / SFTP /
customer portal) is `bin/tnv-customer-*.ps1`.

---

## 6. Dashboard & schedule

The **Dashboard** tab is the at-a-glance portfolio view.

- **Portfolio view** (default) — one row per customer with
  delivered count, **Overdue** count (highlighted red when > 0), and
  **Due 30d** count (amber when > 0). Rollup caption shows total
  customers + sites + delivered + MW coverage.
- **Per-customer view** — pick a customer from the dropdown. One row
  per site / inspection with Status (`OVERDUE Nd` / `DUE Nd` /
  `upcoming Nd` / `OK (Nd)`), Anomalies, High count, Annual $ loss,
  Pipeline state.

Cadence math (`annual` / `semi-annual` / `quarterly` / `ad-hoc`) is
read off each customer's `[portfolio]` block. Overdue / Due is
computed against today's date.

If a customer has no `customer.toml` on disk, they don't appear on
the dashboard at all.

---

## 7. Audit & compliance

Every meaningful action the pipeline takes writes one JSON line to
`sites/<site-id>/analysis/audit_log.jsonl`. Schema is in
`tnv/audit_log.py` (21 documented `event_type`s as of this writing).

**Audit tab** in the GUI:

1. Pick the site.
2. Optional filters: `event_type` (any of the known event names),
   `domain` (solar / methane / substation / agriculture / frontend /
   platform), `severity ≥` (info / notice / warning / error /
   critical).
3. Hit **Refresh** to re-read on demand.
4. Or check **Auto-tail** — the screen installs a
   `QFileSystemWatcher` on the log file and re-reads when new lines
   arrive (debounced 200 ms). Useful when watching a Process run from
   another tab.

Severity column is color-banded so warnings and errors stand out when
scrolling.

The audit log is append-only and never rewritten in place. Retention
is 10 years per `compliance/audit_log_retention.md`.

---

## 8. Per-vertical notes

### Solar

- 3-stage pipeline: `tnv.detect.run` → `tnv.analyze.run` →
  `tnv.report.generate`.
- ML inference is the heaviest stage; runs on CPU by default. GPU
  builds of torch can be installed into the venv if you have one.
- IEC TS 62446-3 thresholds live in `config/iec_thresholds.toml`;
  compliance-annotated 2026-05-22. Don't loosen any value annotated
  `CONFIRMED` without documented justification.

### Methane

- Single-orchestrator: `tnv.methane.run`.
- Handles OGI (FLIR-style) + TDLAS extractor inputs.
- Domain-specific publishability gate; unpublishable detections route
  to `deliverable_unpublishable/` rather than `deliverable/`.

### Substation

- Single-orchestrator: `tnv.substation.run`.
- NERC CIP §6.4 gate: classification `≠ "public"` blocks deliverable
  export. The audit log records the gate firing.

### Agriculture

- Single-orchestrator: `tnv.agriculture.run`.
- Multispectral + RGB inputs; ResNet-18 backbone for plant counting
  (per the 2026-05-25 workstream).

For any non-solar vertical the Process page shows two stages:
`<Vertical>` then `Report`. The orchestrator handles its internal
detection / classification / export internally.

---

## 9. Advanced / devops scripts

The PS1 wizards under `bin/` weren't deleted — they're kept as the
advanced surface. Reach for these when:

| Script | When |
|---|---|
| `bin/tnv-test.ps1` | Run `pytest` in the repo venv from any shell |
| `bin/tnv-review.ps1` | Open the Streamlit detection review UI (`frontend/app.py`) |
| `bin/tnv-sca-scan.ps1` | `pip-audit` over the venv; emits `dependency.cve_found` audit events |
| `bin/tnv-audit-tail.ps1` | Plain-text tail of a site's audit log (CLI fallback to the GUI's Audit tab) |
| `bin/tnv-emit-change.ps1` | Emit a `change.merged` audit event after a manual merge |
| `bin/install-git-hooks.ps1` | One-time install of the post-commit hook |
| `bin/tnv-customer-*.ps1` | Customer-side delivery channels (signed link / email / SFTP / portal) — still PS1 in v1 |

If you find yourself reaching for any of these regularly in per-flight
work, open an issue — that's a signal for the next operator-PR.

---

## 10. Troubleshooting

### The GUI doesn't open

- **Shortcut missing?** Re-run `.\install.ps1` (step 8 creates the
  shortcut). If `bin\launch_operator.pyw` or `venv\Scripts\pythonw.exe`
  are missing the step is skipped with a warning — the rest of the
  install still works.
- **Launches and immediately exits?** Open a terminal and run
  `venv\Scripts\python.exe -m terranova_operator` to see the
  traceback.

### Ingest says "ZERO thermal frames"

The mission template likely didn't have the Infrared payload enabled.
In DJI Pilot 2 → Payload Settings: tick **both** Wide and Infrared,
Infrared Photo Mode = Single, R-JPEG ON. Re-fly the affected lines.

### Validate says "uint8 4-band RGBA"

DJI Terra exported the visualization, not the radiometric. Re-export
with **Radiometric Processing = ON** and **Reflective Object = Solar
Panel**.

### Process fails on Detect

ML inference needs `analysis/raw_anomalies.json` after extraction.
Look at the Process page log for the actual error. Common causes:

- Terra ortho not finished copying (re-validate, then re-run).
- Missing site map → some sites need a manual polygon import for
  irregular layouts. This is documented as a v1 limitation; see the
  Risks table in `DESIGN.md` §7.

### Process fails on Report

Edge headless rendering is the typical failure point. Check:

- `EdgeApplication\msedge.exe` is present (install.ps1 verifies).
- Pandoc is on PATH.
- The Jinja2 template `templates/report.html.j2` hasn't been edited
  into an unparseable state.

### Audit tab shows nothing

You probably haven't selected a site (the dropdown defaults to
`(no site selected)`). Pick a site that has been through Process —
sites that only completed Ingest won't have audit events for the
pipeline itself yet.

### Customer didn't appear in the Customers list

- Customer slug = `_template` → that's the schema template and is
  always filtered.
- Customer directory name starts with `.` → that's a soft-deleted
  (archived) customer; rename the directory back from Explorer to
  un-archive.
- `customer.toml` is missing or malformed → check the file.

### Customer can't be deleted

The Delete button surfaces the block reason: there are still site
folders that point at this customer's slug. Either re-bind those
sites (edit each `site.toml`'s `[customer].slug`) or archive the
sites first. The customer can be deleted after the gate is clear.

---

## 11. Where things live

Quick map of the on-disk layout for when you need to grep, diff, or
poke around manually.

```
TerranovaDrones-Inspection-Platform/
├── bin/                         # PS1 wizards + launch_operator.pyw
├── config/                      # IEC thresholds, etc.
├── customers/
│   ├── _template/               # schema template; never an actual customer
│   ├── <slug>/
│   │   ├── customer.toml        # the canonical customer record
│   │   ├── CUSTOMER-INTAKE.md   # hand-written sales / onboarding context
│   │   ├── PRE-FLIGHT-INTAKE.md
│   │   ├── contracts/           # gitignored
│   │   ├── notes/               # hand-written notes
│   │   └── logo.png             # for co-branded reports
│   └── .archived-<slug>-<ts>/   # soft-deleted (PR #41); skipped by load_customers
├── docs/
│   ├── field-reference.md       # IEC acquisition checklist + Terra recipe
│   ├── operator/
│   │   ├── migration.md         # PS1 → GUI map
│   │   └── how-to-run.md        # this file
│   └── compliance/              # audit-doc follow-ups
├── sites/
│   └── <site-id>/               # one folder per inspection
│       ├── site.toml            # site + customer + flight + loss_model config
│       ├── terra-project/       # DJI Terra project (large)
│       ├── analysis/
│       │   ├── raw_anomalies.json
│       │   ├── anomalies.json
│       │   ├── summary.json
│       │   └── audit_log.jsonl  # append-only audit
│       └── deliverable/         # final customer bundle
├── templates/
│   ├── (no mission_templates/ — generate a KML instead)
│   └── report.html.j2           # Jinja2 PDF template
├── terranova_operator/          # the PySide6 HMI
├── tnv/                         # core pipeline (untouched by HMI)
├── ml/inference/                # ML model scaffolds
├── requirements.txt             # pinned versions
├── install.ps1                  # one-shot installer
└── DESIGN.md                    # platform design doc
```

---

## 12. Calling for help

Operator workflow lives in the GUI. Anything you can't do there is
either:

- Still in PS1 by design (advanced / devops — see
  [`migration.md`](migration.md)).
- A gap worth filing — open an issue describing what you tried to do.
  The GUI is built on the same `tnv/` modules the PS1 wizards call,
  so adding a missing affordance is usually a one-screen change.

## Checking a contact-probe pairing (`pair-check`)

After a flight that included a probe pairing, this answers whether the camera's
ABSOLUTE output agrees with the probe — clause 2 of the extractor `-prod`
criterion — without hand-aligning anything:

```
tnv pair-check <site_dir> --frames <hover_dir> --probe-csv probe.csv --probe-utc-offset-s 0
```

Frames are timestamped from `drone-dji:UTCAtExposure`, so the aircraft clock
does not need to be set correctly — on the 2026-08-11 flight it was an hour out.

🔴 `--probe-utc-offset-s` has no default. Nothing on disk records which timezone
your probe logger was in, and guessing it compares the wrong frames. Without a
`--probe-csv` the probe's coupling cannot be tested, so the verdict can be
INCONCLUSIVE but never PASS.

Back to [daily-workflow.md](daily-workflow.md).
