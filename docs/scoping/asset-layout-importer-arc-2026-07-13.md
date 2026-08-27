# Asset-layout importer — georeferenced site layout → exact module addressing

**Status:** SCOPED — decision-pending, NOT started. Frames the load-bearing
decisions (D1–D5) for an AskUserQuestion pass before any code. **Date:**
2026-07-13. **Domain:** backend ingestion + assets (`terranova/backend`).

## The one-paragraph reframe

**~80% of this is already built and wired.** The platform already maps a defect's
GPS to a module and produces the `INV / STR / MOD` address — it just has no way to
**populate the asset registry** from a real site's layout, so the whole machinery
is **dormant on real sites**. This arc is a **site-layout importer** (a
georeferenced layout file → bulk `assets` rows with geometry + hierarchy), not a
from-scratch addressing build.

## What already exists (verified 2026-07-13 — do NOT rebuild)

| Piece | Where | State |
|---|---|---|
| `Asset` model — self-ref hierarchy (`parent_id`: inverter→string→module), `external_id` (customer ID, e.g. `INV4-CB12-S7-M18`), `asset_type` (INVERTER/STRING/MODULE + substation BAY…), `name`, PostGIS `geometry`, `metadata_json`, unique `(site_id, external_id)` | `app/db/models.py` | ✅ built |
| **GiST spatial index** on `assets.geometry` | migration `0001` (`idx_assets_geometry`) | ✅ built — the match is index-backed at ~1M rows |
| `match_defect_to_asset` — PostGIS `ST_Contains` (point-in-polygon) → nearest `ST_DWithin` → None | `app/ingestion/asset_matcher.py` | ✅ built |
| **Wired into ingestion** — every ingested defect is spatially matched; `asset_id` stored on the defect | `app/ingestion/pipeline.py:166` | ✅ wired |
| Address-path walk — recursive CTE from the matched leaf up the hierarchy → the `INV / STR / MOD` string | `app/services/defect_service.py` (`_ASSET_PATH_SQL`) | ✅ built |
| Single-asset CRUD (`POST/GET/PATCH/DELETE /assets`) | `app/api/v1/assets.py`, `app/services/asset_service.py` | ✅ built |
| Geo deps: `geoalchemy2[shapely]` (shapely) + `pyshp` (shapefile reader) | `backend/pyproject.toml` | ✅ present |

So the flow **already works end-to-end** the moment the registry has geometry:
`ingest defect → match_defect_to_asset → asset_id → _ASSET_PATH_SQL → address`.

## The gap (precise)

**There is no bulk / layout-file importer.** `asset_service` has only single
`create`, which (a) resolves `parent_id` by **UUID** (useless for a fresh
layout, where parents are keyed by `external_id`) and (b) **appears not to write
`geometry` at all** — *verify `AssetCreate`; if true, the current API can't
produce a matchable asset*. For a 420 MW site (thousands→~1M assets) you cannot
hand-create assets one API call at a time. So:

> **Nothing populates `assets.geometry` + the hierarchy at scale → `match_defect_to_asset`
> matches nothing → every real-site defect resolves to `(unaddressed)`.**

The arc closes exactly that: **parse a georeferenced layout → bulk-insert Asset
rows (geometry + asset_type + parent hierarchy + external_id).**

## Phase decomposition (each phase = a small-bite PR)

- **Phase 1 — importer core (pure, no DB).** Parse a layout file into a normalized
  tree: `{asset_type, external_id, name, geometry (WKT), parent_external_id}`.
  Reproject to SRID 4326. Validate: hierarchy well-formed (module→string→inverter
  parents exist), geometry valid, `external_id` unique per site. Shapefile first
  (`pyshp`, already a dep) + GeoJSON. Fully unit-testable.
- **Phase 2 — bulk persist.** `asset_service.bulk_import(session, site_id, tree)`:
  external-id-keyed parent resolution (insert inverters → strings → modules in
  hierarchy order), geometry via geoalchemy2/shapely → WKT, **idempotent upsert on
  `(site_id, external_id)`**, chunked inserts + one transaction. Handle the
  single-`create` geometry gap (Phase 1's finding).
- **Phase 3 — entry point.** A **staff CLI / worker** (`terranova-import-layout
  <site_id> <layout_file>`) rather than a synchronous HTTP upload — a ~1M-row
  import will blow an HTTP timeout; a script/worker is the safe shape. Staff-gated.
- **Phase 4 (optional) — import report.** Post-import: counts per `asset_type`,
  orphaned strings/modules, geometry-coverage sanity (do module polygons tile the
  site?), and a dry-run mode.

## Load-bearing decisions (resolve via AskUserQuestion when picked up)

| # | Decision | Options (recommendation) |
|---|---|---|
| **D1** | Input format | (a) **Shapefile** (`pyshp` already a dep); (b) GeoJSON; (c) KMZ (needs `fastkml` — new dep); (d) CAD/DWG (heavy). **RECOMMEND (a)+(b) first** — deps present; KMZ/DWG later if the customer only has those. |
| **D2** | Addressing **granularity** | (a) **MODULE-level** (~1M polygons → exact per-module address, but heavy import + storage); (b) **STRING / tracker-table level** (~tens of thousands → coarser "INV/STR" address, matches how most site plans are actually drawn); (c) whatever grain the layout provides. **RECOMMEND (c) driven by the layout, defaulting to string/table** — most as-builts are string/table polygons, not per-module, and string-level addressing is usually enough for O&M dispatch. Per-module only if the layout truly has module polygons. |
| **D3** | Entry point | (a) **staff CLI / background worker**; (b) synchronous API upload. **RECOMMEND (a)** — bulk import ≠ an HTTP request. |
| **D4** | Re-import semantics | (a) **upsert on `(site_id, external_id)`**; (b) replace-all-for-site; (c) fail-if-exists. **RECOMMEND (a)** — layouts get revised. |
| **D5** | `external_id` mapping | Which layout attribute is the customer's asset ID, and how does its naming map to the INV/STR/MOD hierarchy? Layout-schema-specific — **resolve per real file** (this is why we need the actual layout before Phase 1). |

## Scale + perf notes

- The GiST index already exists, so `match_defect_to_asset` is fast; the cost is
  the **import** (bulk insert of up to ~1M geometry rows). Chunk it; consider
  `COPY` / `execute_values` over per-row `INSERT`.
- Storage: ~1M polygon rows + geometry is non-trivial but bounded; string/table
  grain (D2b) cuts it ~30–100×.
- Ties directly to [`first-real-data-validation-plan-2026-07-13.md`](first-real-data-validation-plan-2026-07-13.md): the layout
  import is what upgrades the 420 MW site's addressing from *approximate* (Terra's
  own `module_id`, if any) to **exact spatial**. Sequence it **before R1** if
  exact addressing is a round-1 goal, or accept `(unaddressed)` / Terra-supplied
  addresses for R1 and import the layout for R2.

## Two asset seams — don't conflate

- **Backend `assets` table** (this arc) — the **production** addressing path wired
  into `run_ingestion`. This is where the layout import lands.
- **Operator `tnv/customer_pdf/resolver.py` `AssetDB` protocol** (`DictAssetDB`) —
  a **separate, in-memory** seam used only by the customer-PDF *finding* resolver's
  tier-4. Optional bonus: the same parsed layout could back a `DictAssetDB` so the
  customer-PDF pipeline resolves findings by component id too. Not required.

## Prerequisite

**The actual layout file** (shapefile / GeoJSON / KMZ) for a real site — ideally
the 420 MW Permian site — to pin D1, D2, and D5. Without a real file the importer
is guesswork; with one, Phase 1 is a few days.

## Cross-references

- `app/ingestion/asset_matcher.py`, `app/ingestion/pipeline.py` (wiring),
  `app/services/defect_service.py` (`_ASSET_PATH_SQL`), `app/db/models.py`
  (`Asset`), `app/api/v1/assets.py` / `app/services/asset_service.py`.
- `docs/scoping/first-real-data-validation-plan-2026-07-13.md` (the 420 MW site
  this unblocks exact addressing for).
- `tnv/customer_pdf/resolver.py` (the operator-side `AssetDB` sibling seam).
