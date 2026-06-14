# Terranova Drones — PV Inspection Platform

Same-day field reports, 48-hour polished deliverables. Aerial thermography for utility-scale solar at flat per-inspection pricing, with raw GeoTIFF / KML / CSV that customers own outright.

**Stack:** Python 3.13 + DJI Terra + Pix4Dmapper + Windows
**Drones:** DJI Mavic 3 Thermal, DJI Matrice 400 + H30T
**Standards:** IEC TS 62446-3, IEA PVPS Task 13 Report 10

---

## Quick start (new laptop)

```powershell
# 1. Clone the repo
git clone <internal-remote> C:\Terranova\Inspection-Platform
cd C:\Terranova\Inspection-Platform

# 2. Run the installer (Python + libs + Pandoc + Start Menu shortcut)
.\install.ps1

# 3. Activate DJI Terra license manually (one-time per laptop)

# 4. Smoke test the launcher — opens the categorized picker
.\bin\tnv.cmd
```

Time from blank Windows laptop to ready-to-fly: < 30 minutes.

**Two ways to drive the platform:**

- **Desktop GUI** — Start Menu → "Terranova Operator". Customers, sites, audit log, pipeline runs all in one window. Default surface for the office operator.
- **CLI launcher** — `.\bin\tnv.cmd <subcommand>` (bare `tnv` opens an interactive picker). Use for scripted runs, headless CI, audit-dashboard queries, and anything the GUI hasn't been wrapped for yet.

Both surfaces drive the same `tnv.*` modules and emit the same audit events; pick the one that fits the task. See [`docs/operator/migration.md`](docs/operator/migration.md) for the full surface map.

## Per-inspection workflow

Five phases per inspection. See [`docs/operator/daily-workflow.md`](docs/operator/daily-workflow.md) for the full end-to-end walkthrough.

```powershell
# 1. Onboard customer (one-time, after sales-handoff call)
.\bin\tnv.cmd wizard customer --customer-name "Acme Energy Holdings"

# 2. Scaffold the site (per inspection — solar OR substation variant)
.\bin\tnv.cmd wizard site            # solar PV
.\bin\tnv.cmd wizard substation      # substation thermography

# 3. Pre-flight gate (transcribe IEC §6.2 conditions; refuses non-compliant)
.\bin\tnv.cmd wizard preflight sites\<id>

# 4. Fly the mission using templates\mission_templates\m3t-pv-area-route.kmz
#    Confirm in DJI Pilot 2 that BOTH Wide and Infrared payloads are ticked.
#    Process the radiometric ortho in DJI Terra. See docs\operator\field-reference.md.

# 5. Run the detection + report pipeline
.\bin\tnv.cmd detect sites\<id>              # solar
.\bin\tnv.cmd substation sites\<id>          # substation
.\bin\tnv.cmd customer-pdf sites\<id>        # render branded PDF
.\bin\tnv.cmd delivery sites\<id>            # dispatch to customer channel

# 6. Query the audit log for fleet review
.\bin\tnv.cmd audit-dashboard query --tenant acme
```

Output lands in `sites\<id>\deliverable\`.

**Wizard family**: see [`docs/operator/wizard-family.md`](docs/operator/wizard-family.md) for the decision table across all four wizards (customer / site / substation / preflight) plus their cascade diagram. Bare `tnv wizard` opens an interactive picker.

**Stewardship mode** (ADR-0025): methane + agriculture pipelines work unchanged but no new investment goes there. See [`docs/operator/stewardship-mode.md`](docs/operator/stewardship-mode.md).

## Repository layout

```
TerranovaDrones-Inspection-Platform\
├── install.ps1                 Single-script installer for fresh laptops
├── requirements.txt            Pinned Python dependencies
├── DESIGN.md                   System architecture
├── README.md                   This file
│
├── bin\
│   ├── tnv.cmd                 Operator shim — `tnv <subcommand>` (preferred)
│   ├── launch_operator.pyw     Qt desktop GUI entry point
│   └── tnv-*.ps1               Legacy PowerShell wizards (deprecated; print
│                               deprecation banner on run, still functional)
│
├── tnv\                        Python package (the core IP)
│   ├── __main__.py             Top-level launcher → categorized picker
│   ├── wizard\                 Customer / site / substation / preflight wizards
│   ├── detect.py               Solar IEC validity gate + anomaly classify
│   ├── substation.py           Substation thermal/UV/visual pipeline
│   ├── methane.py              Methane pipeline (stewardship mode)
│   ├── agriculture.py          Agriculture pipeline (stewardship mode)
│   ├── customer_pdf\           Branded PDF renderer
│   ├── delivery\               Channel dispatcher (secure-link / S3 / email / USB)
│   ├── audit_dashboard\        Cross-site audit-log query CLI
│   ├── audit_log.py            Single audit-log surface (append-only JSONL)
│   ├── _stewardship.py         ADR-0025 enforcement helpers
│   └── ...                     (validate, ingest, classify, report, ...)
│
├── terranova_operator\         Qt desktop HMI (PySide6)
│   ├── screens\                Customers, sites, audit, customer form, ...
│   ├── services\               Thin wrappers over tnv.* modules (no Qt)
│   ├── models\                 QAbstractTableModel impls
│   └── workers\                QThread workers for pipeline runs
│
├── docs\
│   ├── operator\               Operator-facing walkthroughs (start here)
│   │   ├── daily-workflow.md   End-to-end five-phase inspection walkthrough
│   │   ├── wizard-family.md    All four wizards + decision table
│   │   ├── audit-dashboard.md  Audit-log query primitives + saved queries
│   │   ├── field-reference.md  IEC §6.2 + Terra recipe + M3T/H30T cheat sheet
│   │   ├── migration.md        Four-surface map (PS1 / per-module / launcher / GUI)
│   │   └── ...                 (customer-onboarding, site-bootstrap, ...)
│   ├── scoping\                Per-arc scoping memos (load-bearing decisions)
│   └── adr\                    Architecture decision records (ADR-0001..)
│
├── customers\                  One folder per customer (NOT committed)
│   └── <slug>\customer.toml
│
├── sites\                      One folder per inspection (NOT committed)
│   └── <short-id>\
│       ├── site.toml
│       ├── raw\flight-photos\
│       ├── terra-project\
│       ├── analysis\
│       │   └── audit_log.jsonl
│       └── deliverable\
│
└── tests\                      pytest suite — 2840+ tests, multi-shard CI
```

## Competitive positioning

| | Raptor Maps | **Terranova Drones** |
| --- | --- | --- |
| Turnaround | 5–10 business days | **Same-day field, 48h polished** |
| Pricing | Per-MW SaaS + per-inspection | **Flat per-inspection, no SaaS** |
| Data | Walled-garden cloud | **Customer owns raw data** |
| Privacy | Third-party cloud | **On-prem option** |

We do not compete on ML anomaly detection accuracy in v1; we compete on speed, ownership, price. See [DESIGN.md](DESIGN.md) for full architecture, [docs/operator/daily-workflow.md](docs/operator/daily-workflow.md) for the operator walkthrough, and [docs/operator/field-reference.md](docs/operator/field-reference.md) for in-the-field equipment procedure.

## Status

Active development organized by **arcs** — multi-PR feature pushes scoped in `docs/scoping/<arc-name>-<date>.md`. See [`docs/handoff-prompts-2026-06-07.md`](docs/handoff-prompts-2026-06-07.md) for the cross-arc roadmap.

Production-ready surfaces: solar PV detection + substation thermography + customer onboarding + site / pre-flight scaffolding + branded PDF + multi-channel delivery + cross-site audit-log dashboard + Qt operator GUI.

Active development: SDK-shim arc PR ε' (cross-vendor accuracy sweep — blocked on blackbody rig procurement).

## Confidential

Proprietary to Terranova Drones. Not for distribution.
