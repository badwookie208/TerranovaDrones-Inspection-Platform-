# Synthetic Terra output fixture

Used by `tests/test_ingestion_pipeline.py`. The CSV mimics a plausible DJI
Terra defect export with the column aliases the parser actually accepts
(`defect_id`, `latitude`, `longitude`, `defect_type`, `severity`, `delta_t`,
`affected_modules`, `thermal_image`, `rgb_image`, `confidence`).

The two `.tif` files are **placeholders** — the ingestion pipeline only
uploads them as bytes, it doesn't parse them. Tests run against `LocalStore`
so no real S3 is involved.

The last CSV row (`UnknownExperimental`) is intentional: it exercises the
"skip unknown defect type" branch.
