# Permian-Demo-Block-A Inspection â€” 2026-05-18

Customer: Acme Energy Holdings
Capacity: 75 MW DC
Short ID: permian-demo-block-a-2026-05-18

## Folders

| Path | Purpose |
| --- | --- |
| raw/flight-photos/ | Untouched _V and _T frames straight from SD card |
| terra-project/ | DJI Terra project files and outputs |
| pix4d-project/ | Pix4Dmapper project (only if customer requires) |
| analysis/ | Python pipeline outputs (anomaly CSV, GeoJSON, intermediate rasters) |
| deliverable/ | Final customer bundle (PDF report + raw GeoTIFF + KML + XLSX) |
| logs/ | Audit log of each pipeline stage |

## Workflow

1. Drop flight photos into raw/flight-photos/. Run tnv-ingest to verify _V/_T parity.
2. Open Terra, point at raw/flight-photos/, output to terra-project/.
3. Run tnv-validate against terra-project/map/result.tif. Hard-fails if non-radiometric.
4. Run tnv-analyze to produce analysis/anomalies.geojson + supporting outputs.
5. Fill in measured values in site.toml [acquisition] section.
6. Run tnv-report to produce deliverable/permian-demo-block-a-2026-05-18-inspection-report.pdf.
7. Zip the deliverable/ folder. Ship to customer.
