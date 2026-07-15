# Synthetic Terra output fixture

> ⚠️ **This format was never validated against a real DJI Terra export, and it
> cannot be — DJI Terra has no PV thermal inspection capability in any version,
> so it never emits a defect CSV.** See
> `docs/scoping/terra-premise-correction-2026-07-15.md`. These tests passing
> proves the parser reads what we *imagined* Terra emits, not what any tool
> actually produces. Treat this fixture as a parser exercise only — never as
> evidence that the ingest path works end-to-end.

Used by `tests/test_ingestion_pipeline.py`. The CSV mimics a plausible DJI
Terra defect export with the column aliases the parser actually accepts
(`defect_id`, `latitude`, `longitude`, `defect_type`, `severity`, `delta_t`,
`affected_modules`, `thermal_image`, `rgb_image`, `confidence`).

The two `.tif` files are **placeholders** — the ingestion pipeline only
uploads them as bytes, it doesn't parse them. Tests run against `LocalStore`
so no real S3 is involved.

The last CSV row (`UnknownExperimental`) is intentional: it exercises the
"skip unknown defect type" branch.
