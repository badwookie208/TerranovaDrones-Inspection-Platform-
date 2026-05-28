# /ingestion (pointer)

The actual ingestion code lives at [`/backend/app/ingestion/`](../backend/app/ingestion/).

The top-level `README.md` describes `/ingestion/` as a separate directory.
That structure made sense as an organizational sketch, but the code is
co-located with the backend so it shares:

- the SQLAlchemy models in `backend/app/db/models.py`,
- the async session factory in `backend/app/db/session.py`,
- the Settings / structlog wiring in `backend/app/core/`,
- one `pip install` and one Docker image,
- the test suite under `backend/tests/`.

When a real need arises to deploy ingestion as a separate worker container
(e.g. a long-running queue consumer), splitting it off is a small lift — the
`app.ingestion.*` modules are already a self-contained subpackage with a
single external dependency (`AsyncSession`) and a clean CLI entry point.

## CLI

After `pip install -e backend`, the `terranova-ingest` console script is on
your PATH:

```bash
terranova-ingest \
  --folder /path/to/terra/output \
  --site-id 00000000-0000-0000-0000-000000000000 \
  [--inspection-id <uuid>]
```

If `--inspection-id` is omitted, a new Inspection row is created. The CLI
uploads orthomosaics to whatever object store is configured via env (S3 / MinIO),
or falls back to a local `LocalStore` under your system tempdir when both
`S3_ENDPOINT` and `S3_BUCKET` are unset.

## Modules

| File | Purpose |
|------|---------|
| `terra_parser.py` | Parse defect CSV / shapefile; column-alias map; Terra type → Terranova code mapping. |
| `storage.py` | `ObjectStore` protocol + `S3Store` (boto3) and `LocalStore` (filesystem). |
| `asset_matcher.py` | PostGIS spatial join: `ST_Contains` → nearest-within-1m → unmapped. |
| `financials.py` | Power loss + annual USD impact from affected modules and site settings. |
| `pipeline.py` | Orchestrator: scan → parse → upload → match → insert → commit. Transactional. |
| `cli.py` | `argparse` entry point. Installed as the `terranova-ingest` script. |
