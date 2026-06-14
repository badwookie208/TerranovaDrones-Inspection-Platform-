# Terranova Drones — PV Inspection Platform
## Design Document v0.1

**Owner:** Terranova Drones
**Target customers:** Utility-scale O&M / asset managers (50–500 MW)
**Drone fleet:** DJI Mavic 3 Thermal (M3T), DJI Matrice 400 + H30T payload
**Photogrammetry:** DJI Terra (primary), Pix4Dmapper (fallback / customer-required)
**Deployment:** Per-laptop Windows install, fully local, duplicable via installer script

---

## 1. Mission statement

Deliver utility-scale PV thermography reports **same-day on-site** and **48-hour polished**, with raw deliverables (GeoTIFF, KML, CSV) that customers can ingest into their own GIS, at a flat per-inspection price with no SaaS lock-in.

## 2. What we are not in v1

Setting expectations to make the 2–3 week MVP timeline real.

- **Not** ML-based anomaly detection. v1 uses deterministic computer vision + IEC TS 62446-3 ΔT thresholds. We label our own data over the next 6 months, then bolt on ML in v2.
- **Not** a customer portal / web dashboard. Deliverable is a branded PDF + raw data bundle.
- **Not** portfolio analytics across sites. Each inspection stands alone; central database is v3.
- **Not** SCADA / CMMS integration. Customer ingests our KML / CSV into their own systems.
- **Not** asset-manager API integrations (Raptor's moat). We win on speed, price, openness — not integration breadth.

## 3. Competitive positioning vs Raptor Maps & peers

| Dimension | Raptor Maps | Above | Sitemark | **Terranova Drones (v1)** |
|---|---|---|---|---|
| Turnaround | 5–10 business days | 7–14 days | 5–10 days | **Same-day field / 48h polished** |
| Pricing model | Per-MW SaaS + per-inspection | Per-inspection | SaaS-heavy | **Flat per-inspection, no recurring** |
| Data ownership | Cloud platform (their schema) | Cloud | Cloud | **Customer owns raw GeoTIFF + KML + CSV** |
| Privacy | Third-party cloud only | Cloud only | Cloud only | **On-prem option** |
| Report customization | Templated | Templated | Templated | **Site-specific + reseller branding** |
| ML accuracy | High (years of labels) | Medium | Medium | Lower in v1 — close gap in v2 |
| Asset-manager integration | Extensive | Some | Some | None in v1 |

**Where we win deals in v1:**
1. Customer needs results faster than 5 days (storm response, warranty-claim deadlines, end-of-month reporting)
2. Customer doesn't want their data in a third-party cloud (security-sensitive sites, federal, certain utilities)
3. Customer wants flat pricing without a SaaS contract
4. Customer wants to load results into their own GIS / asset platform

## 4. System architecture

### 4.1 Capture (Layer 1)

- DJI Pilot 2 mission templates committed to repo at `templates/mission_templates/`
  - `m3t-pv-area-route.kmz` — M3T dual-payload, 40 m AGL, 80/80 overlap, R-JPEG, Solar Panel emissivity
  - `m400-h30t-pv-area-route.kmz` — M400 + H30T, 60 m AGL, longer-range payload for utility sites
- Acquisition condition checklist (already exists in `docs/operator/field-reference.md`)
- Field SD-card ingest tool (`bin/tnv-ingest.ps1`):
  - Copies _V and _T pairs into a per-site folder structure
  - Verifies count parity (one _T per _V)
  - Runs EXIF audit (emissivity, reflected temp, GSD computed from altitude)
  - Flags any frames with out-of-spec EXIF values

### 4.2 Photogrammetry (Layer 2)

Two paths, picked per job:

**Path A — DJI Terra (default, fastest)**
- Recipe documented in `docs/operator/field-reference.md` §3
- Scene = Field, Radiometric Processing ON, Reflective Object = Solar Panel
- Output: single-band float32 °C GeoTIFF + RGB ortho + AT reports
- Validator (Layer 3) catches the failure mode where Terra silently outputs uint8 RGBA visualization instead of radiometric — happened on the permian dataset

**Path B — Pix4Dmapper (when customer requires Pix4D)**
- Thermomap template
- Same output formats; validator handles both

### 4.3 Analysis (Layer 3) — the core IP

Python package `tnv/` running in the dedicated venv at `~\.claude\thermo-venv` (shared with the thermography-engineer agent).

| Module | Responsibility |
|---|---|
| `tnv/validate.py` | Confirms ortho is radiometric float32 °C (not visualization), GSD ≤ threshold, georef RMSE within spec. Hard gate — won't process non-compliant inputs. |
| `tnv/ingest.py` | Reads Terra/Pix4D outputs into a normalized Inspection dataclass. Reads AT reports, POS residuals, mission metadata. |
| `tnv/detect.py` | Module-grid segmentation via OpenCV: detect array rows, individual modules, individual cells. Outputs per-module bounding polygons. |
| `tnv/classify.py` | Per-module ΔT classification against IEC TS 62446-3 taxonomy. Each module gets a class + confidence + severity. |
| `tnv/production_loss.py` | Per-anomaly kW lost (from class + module rated power) × annualized hours × site-specific $/kWh = $ loss. Configurable per inspection. |
| `tnv/punchlist.py` | Sorts, groups by inverter/string (if site map available), exports XLSX + GeoJSON + KML. |
| `tnv/report.py` | Jinja2 → HTML → Edge headless → PDF. Branded with Terranova logo, customer logo, IEC compliance section. |

### 4.4 Report (Layer 4)

Output bundle per inspection (`sites/<site-name>/deliverable/`):

```
<site-name>_<flight-date>_inspection-report.pdf      # Branded customer deliverable
<site-name>_<flight-date>_anomalies.kml              # Loadable into Google Earth / any GIS
<site-name>_<flight-date>_anomalies.geojson          # For modern GIS workflows
<site-name>_<flight-date>_anomalies.xlsx             # Punch-list for O&M routing
<site-name>_<flight-date>_thermal_ortho.tif          # Raw radiometric, customer-owned
<site-name>_<flight-date>_rgb_ortho.tif              # Raw RGB
<site-name>_<flight-date>_compliance.pdf             # IEC TS 62446-3 acquisition log
README.txt                                            # What's in this bundle
```

### 4.5 Deployment (Layer 5)

**`install.ps1`** — one-shot installer for a new Windows laptop:
1. Verify Windows 10/11, ≥ 16 GB RAM, ≥ 256 GB free
2. Install Python 3.13 (winget JohnMacFarlane.Python or direct download)
3. Install pandoc (winget JohnMacFarlane.Pandoc)
4. Install DJI Terra silently (link to internal download; license activation manual)
5. Clone repo from internal Git remote
6. Run `python -m venv` and install requirements pinned to versions tested
7. Verify imports
8. Run smoke test against bundled sample dataset
9. Create Start Menu shortcuts for the CLI

Time to set up a new laptop: **< 30 minutes**.

**Config portability**: All non-credential config lives in `config/*.toml` and is Git-versioned. Customer-specific overrides go in `sites/<customer>/config.toml`.

## 5. v1 sprint plan (3 weeks)

### Week 1 — Foundation
- [x] Repo scaffold (done this session)
- [x] DESIGN.md (done this session)
- [x] `install.ps1` installer (done this session)
- [x] `tnv/validate.py` radiometric validator (done this session)
- [ ] `tnv/ingest.py` — Terra/Pix4D output normalization
- [ ] `bin/tnv-ingest.ps1` — SD-card field ingest tool
- [ ] Mission templates exported from DJI Pilot 2 and committed
- [ ] Sample dataset (a real radiometric ortho) for tests

### Week 2 — Analysis core
- [ ] `tnv/detect.py` — module segmentation (OpenCV row-finding + per-module bounding)
- [ ] `tnv/classify.py` — IEC TS 62446-3 ΔT-based classification
- [ ] `tnv/production_loss.py` — kW/$ model with configurable tariff input
- [ ] `tnv/punchlist.py` — XLSX/KML/GeoJSON export
- [ ] Real-data validation against the permian dataset (once re-flown radiometrically)

### Week 3 — Report & polish
- [x] Report template skeleton (done this session)
- [ ] Jinja2 PDF report with Terranova branding, all sections wired
- [ ] Customer logo injection (per-site config)
- [ ] IEC compliance section auto-populated from EXIF + checklist
- [ ] End-to-end test on a real site
- [ ] Deploy installer tested on a second laptop
- [ ] First customer trial inspection

## 6. Tech stack pinned versions

| Component | Version | Why pinned |
|---|---|---|
| Python | 3.13.7 | Stable, all libs have wheels |
| numpy | 2.4.x | rasterio 1.5 compat |
| rasterio | 1.5.x | Bundled GDAL, no system install |
| opencv-python | 4.13.x | Stable headless build |
| Pandoc | 3.9.x | Markdown → HTML for reports |
| Microsoft Edge | system | Headless HTML → PDF, ships with Windows |
| DJI Terra | latest licensed | Per-laptop license, see Ops |
| Pix4Dmapper | latest licensed | Optional, customer-required only |

Exact versions in `requirements.txt`.

## 7. Risks

| Risk | Mitigation |
|---|---|
| Module segmentation accuracy on irregular array layouts | v1 supports manual polygon import for known-difficult sites; auto-detect is a soft tool |
| Production loss model is inherently estimated, not measured | Report explicitly states model assumptions; customers with monitoring data get a "validated" badge in the report |
| Customer asks for ML-grade per-cell detail (Raptor parity) | Out of v1 scope; we say no and target customers who don't need it |
| DJI Terra license per laptop is expensive at scale | v1 ops on 2 laptops max; revisit at 5+ technicians |
| EXIF tag schema changes across DJI firmware versions | `tnv/ingest.py` validates against a known schema and warns on unknown tags |
