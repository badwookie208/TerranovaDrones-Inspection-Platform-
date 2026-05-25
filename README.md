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

# 2. Run the installer (Python + libs + Pandoc + Edge check)
.\install.ps1

# 3. Activate DJI Terra license manually (one-time per laptop)

# 4. Smoke test
.\venv\Scripts\python.exe -m tnv.validate sample-data\sample_radiometric.tif
```

Time from blank Windows laptop to ready-to-fly: < 30 minutes.

## Per-inspection workflow

```powershell
# 1. Scaffold a new site
.\bin\tnv-new-site.ps1 -CustomerName "Acme Energy" -SiteName "Permian-Block-3" -CapacityMW 75

# 2. Fly the mission using templates\mission_templates\m3t-pv-area-route.kmz
#    Confirm in DJI Pilot 2 that BOTH Wide and Infrared payloads are ticked.

# 3. Ingest SD card to sites\<id>\raw\flight-photos\
.\bin\tnv-ingest.ps1 -SitePath sites\permian-block-3-2026-05-18 -SdPath F:\DCIM

# 4. Process in DJI Terra (radiometric output) — see docs\field-reference.md

# 5. Validate the ortho is actually radiometric (catches Terra's silent failure mode)
.\venv\Scripts\python.exe -m tnv.validate sites\<id>\terra-project\map\result.tif

# 6. Run the analysis pipeline
.\venv\Scripts\python.exe -m tnv.analyze sites\<id>

# 7. Generate the customer report
.\venv\Scripts\python.exe -m tnv.report sites\<id>
```

Output lands in `sites\<id>\deliverable\`.

## Repository layout

```
TerranovaDrones-Inspection-Platform\
├── install.ps1              Single-script installer for fresh laptops
├── requirements.txt          Pinned Python dependencies
├── DESIGN.md                 System architecture + sprint plan
├── README.md                 This file
│
├── bin\                      Operator-facing PowerShell entry points
│   ├── tnv-new-site.ps1
│   ├── tnv-ingest.ps1        [TODO week 1]
│   └── ...
│
├── tnv\                      Python package (the core IP)
│   ├── validate.py           Radiometric ortho gate — hard fails non-compliant inputs
│   ├── ingest.py             [TODO week 1] Terra/Pix4D output normalization
│   ├── detect.py             [TODO week 2] Module-grid segmentation
│   ├── classify.py           [TODO week 2] IEC TS 62446-3 ΔT classification
│   ├── production_loss.py    [TODO week 2] kW/$ loss model
│   ├── punchlist.py          [TODO week 2] XLSX/KML/GeoJSON export
│   └── report.py             [TODO week 3] Jinja2 → HTML → PDF
│
├── templates\
│   ├── report.html.j2        Terranova-branded report template
│   ├── report.css            Print styles
│   └── mission_templates\    DJI Pilot 2 KMZ templates [TODO: export from app]
│
├── config\
│   └── iec_thresholds.toml   IEC TS 62446-3 anomaly thresholds (versioned)
│
├── docs\
│   └── field-reference.md    M3T/Terra cheat sheet (already exists)
│
├── sites\                    One folder per inspection (NOT committed)
│   └── <customer-slug>-<date>\
│       ├── site.toml
│       ├── raw\flight-photos\
│       ├── terra-project\
│       ├── analysis\
│       └── deliverable\
│
└── tests\                    pytest suite [TODO]
```

## Competitive positioning

| | Raptor Maps | **Terranova Drones** |
| --- | --- | --- |
| Turnaround | 5–10 business days | **Same-day field, 48h polished** |
| Pricing | Per-MW SaaS + per-inspection | **Flat per-inspection, no SaaS** |
| Data | Walled-garden cloud | **Customer owns raw data** |
| Privacy | Third-party cloud | **On-prem option** |

We do not compete on ML anomaly detection accuracy in v1; we compete on speed, ownership, price.
See [DESIGN.md](DESIGN.md) for full architecture and [docs/field-reference.md](docs/field-reference.md) for operational procedure.

## Status

| Component | State |
| --- | --- |
| Installer (`install.ps1`) | Done |
| Site scaffolder (`bin/tnv-new-site.ps1`) | Done |
| Field ingest tool (`bin/tnv-ingest.ps1`) | Done -- caught the May 2025 RGB-only failure on real data |
| Radiometric validator (`tnv.validate`) | Done -- caught the Permian uint8/4-band/11cm-px failure |
| EXIF + parity audit (`tnv.ingest`) | Done -- M3T/H30T/XT2/H20T/M30T schemas |
| IEC thresholds config | Done -- 11 anomaly classes per IEC TS 62446-3 |
| Anomaly classifier (`tnv.classify`) | Done -- pattern-hint + delta-T fallback |
| Production loss model (`tnv.production_loss`) | Done -- kW/$ with site tariff + PR inputs |
| Punch-list exporters (`tnv.punchlist`) | Done -- XLSX, GeoJSON, KML |
| Pipeline driver (`tnv.analyze`) | Done -- end-to-end from raw_anomalies.json -> deliverables |
| Branded report template (HTML+CSS) | Done -- cover, exec summary, IEC compliance, punch-list, methodology |
| Report generator (`tnv.report`) | Done -- Jinja2 -> Edge headless -> 6-page PDF |
| End-to-end pipeline test | Done -- synthetic 17-anomaly Permian-Demo site renders full deliverable bundle |
| Mission templates (DJI Pilot 2 KMZ) | TODO -- manual export from app |
| Module detection (`tnv.detect`) | TODO -- week 2 (currently consumes hand-marked anomalies) |
| Real-site validation | TODO -- once a re-fly with thermal enabled is processed |

## Confidential

Proprietary to Terranova Drones. Not for distribution.
