# Prompt 04 — Ingestion Pipeline for DJI Terra Outputs

**When to run:** After backend foundation is verified.
**Purpose:** Load drone inspection results into the platform.

---

Build the ingestion pipeline that takes DJI Terra outputs and loads them into the platform.

Terra produces:
- Orthomosaic GeoTIFF (thermal and RGB)
- Defect list (CSV or shapefile depending on Terra version — handle both)
- Point cloud (optional, skip for v1)
- Project report PDF (skip for v1)

Build in /ingestion:

1. CLI tool `terranova-ingest` that takes:
   - Path to Terra output folder
   - Inspection ID (creates one if not provided)
   - Site ID

2. Steps it performs:
   - Validate folder contents
   - Upload orthomosaics to S3 (or local MinIO for dev) with structured paths: s3://bucket/sites/{site_id}/inspections/{inspection_id}/{ortho_type}.tif
   - Parse defect CSV/shapefile
   - For each defect: extract GPS, type, severity, attempt to map to asset via spatial join against site's asset geometries (if available); otherwise create as unmapped
   - Compute estimated_power_loss_kw and estimated_annual_loss_usd using configurable assumptions (default: 0.5 kW per affected module, $0.05/kWh, 4.5 sun hours/day)
   - Insert defects into database
   - Update inspection status to "processed"

3. Logging: every step logs progress, total counts, errors. End-of-run summary.

4. Tests: unit tests for the parser and asset-mapping logic with sample Terra outputs (commit small test fixtures).

5. Error handling: partial failures should not corrupt the inspection; use a transaction and rollback on fatal errors.

## Acceptance criteria
- Running `terranova-ingest --folder /path/to/terra/output --site-id <uuid>` successfully ingests a real Terra output and creates defects in the DB
- The 420MW site test data ingests without errors
- All tests pass
