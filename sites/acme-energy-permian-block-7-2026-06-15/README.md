# Permian Block 7 Inspection -- 2026-06-15

Customer: Acme Energy Holdings (profile: customers/acme-energy/)
Capacity: 95 MW DC
Short ID: acme-energy-permian-block-7-2026-06-15

## Folders
| Path | Purpose |
| --- | --- |
| raw/flight-photos/ | Untouched _V and _T frames straight from SD card |
| terra-project/ | DJI Terra project files and outputs |
| pix4d-project/ | Pix4Dmapper project (only if customer requires) |
| analysis/ | Python pipeline outputs |
| deliverable/ | Final customer bundle (PDF + KML + GeoJSON + XLSX + raw GeoTIFFs) |
| logs/ | Audit log of each pipeline stage |

## Workflow
1. Print PRE-FLIGHT-INTAKE.md and bring to the field. Fill in before/during/after flight.
2. Drop SD-card photos into raw/flight-photos/ (or use tnv-ingest.ps1 to copy + audit).
3. Open Terra; output to terra-project/ with Radiometric Processing ON, Scene=Field.
4. tnv.validate against terra-project/map/result.tif (hard-fails non-radiometric output).
5. Transcribe filled-in PRE-FLIGHT-INTAKE.md values into site.toml [acquisition] + [flight].
6. tnv.analyze to produce analysis/anomalies.geojson.
7. tnv.report to produce deliverable/acme-energy-permian-block-7-2026-06-15-inspection-report.pdf.
8. Deliver per the method in customers/acme-energy/customer.toml [delivery].