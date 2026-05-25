# Agriculture scaffold review

Date: 2026-05-22
Reviewer: reviewer agent (Claude Opus 4.7, 1M context)
Scope: `thermography/extract/agriculture/`, `ml/{inference,training,eval,cards}/agriculture/`, `tnv/agriculture.py`, `tnv/agriculture_punchlist.py`, `bin/tnv-agriculture.ps1`, `sites/example-agriculture-2026-05-22/site.toml`.

Note on origin: this document was persisted by the parent agent from the reviewer's findings. The reviewer's protocol forbids it from writing report `.md` files; verbatim findings below.

## Verdict

APPROVE — 0 critical, 0 major, 2 minor, 2 info. Same clean-first-pass result as substation.

The agriculture scaffold cleanly carries over all lessons learned from the prior methane / solar / substation review cycles. Tenant isolation, data_classification propagation (the ag-specific compliance surface analog to NERC CIP), tenant guard before quality gate, no PLACEHOLDER fallback, provenance dict snapshot, scaffold-tag refusal with `+refine:` form, schema lock, modality dispatch (multispectral/hyperspectral → crop_stress only; RGB → plant_count + weed), VI formula correctness, `compute_standard_vis` skip-on-missing-band logic, polygon-area-in-acres UTM/EASE-Grid logic, DJI M3M no-blue routing, and cross-package import isolation all check out. The `bin/tnv-agriculture.ps1` does not have a personal-home venv fallback, and the example `site.toml` ships with realistic placeholders + the `[agriculture.row_geometry]` block commented out with an explicit scaffold-gap explanation.

The known scaffold gap (row geometry not plumbed through `detect()`) is honestly surfaced in the cv-ml report and in the example site.toml, and is not a defect — flagged as info-only.

## Minor

| Where | Finding | Suggested fix |
|---|---|---|
| `ml/inference/agriculture/models/crop_stress_segmenter.py:309-313` | Canopy mask `(ndvi > NDVI_BARE_SOIL_THRESHOLD) & (ndvi > NDVI_WATER_THRESHOLD) & isfinite` — the water test is redundant since BARE_SOIL (0.15) > WATER (-0.1). | Drop the water clause and document the intent. **Applied post-review** — clause removed with a comment explaining the subsumption. |
| `ml/inference/agriculture/models/crop_stress_segmenter.py:292-293` | Runtime monkey-patch of `self.inc = _DoubleConv(...)` when channel count mismatches resets the first layer's untrained weights silently — acceptable scaffold behaviour, but worth a `logger.warning`. | **Applied post-review** — warning added. |

## Info / observations

| Where | Observation |
|---|---|
| `tnv/agriculture_punchlist.py:67` | `_row` calls `d.to_dict()` per row only to read `created_at_utc`. Use `d.created_at_utc.isoformat()` directly to avoid deep-copying `extraction_provenance` per row. Performance optimisation only. |
| `ml/inference/agriculture/models/plant_counter.py:152` | RGB-normalisation heuristic `red.max() > 1.5` only inspects red; consider checking all three bands so a near-uniform red doesn't dodge normalisation. |

## Carry-over checks from solar/substation — all PASSED

- **M1** (`+refine:` form): `tnv/agriculture.py::_is_publishable_model_version` splits on `+`, strips `refine:` prefix, evaluates each component against `PUBLISHABLE_STAGE_SUFFIXES`. PASS.
- **M2** (tenant guard BEFORE quality gate): `ml/inference/agriculture/detect.py` lines 97-120 (guard) precede line 131 (quality gate). PASS.
- **M5** (provenance.setdefault snapshot): `thermography/extract/agriculture/contract.py::__post_init__` snapshots `provenance`, `calibration`, `data`, `units` before any `setdefault`. PASS.

## Other critical checks — all PASSED

- Tenant isolation end-to-end (contract `__post_init__`, detect.py guard, record `__post_init__`, JSON dump, punchlist columns) — every hop validates non-empty.
- `data_classification` propagation: extractor kwarg → provenance → detect guard → head kwarg → record field → punchlist column. Default `"farmer_confidential"` is the safe state and does NOT mark unpublishable on its own (correctly differs from substation NERC CIP, where `"unknown"` blocks).
- VI formulas in `thermography/extract/agriculture/vi.py` verified: NDVI, NDRE, GNDVI, SAVI, MCARI all match the spec.
- `compute_standard_vis` skip-on-missing-band: confirmed via the `INDEX_REQUIRED_BANDS` table.
- Modality dispatch correct: multispectral/hyperspectral → crop_stress only; RGB → plant_count + weed.
- Cross-package import isolation: `thermography.extract.agriculture` imports nothing from `tnv/`, `ml/`, or sibling extract modules. `ml.inference.agriculture` imports only from `thermography.extract.agriculture` package surface. `tnv.agriculture` imports only from `thermography.extract.agriculture` and `ml.inference.agriculture`.
- Schema lock between `AgricultureDetection`, `to_dict()`, JSON dump, and `agriculture_punchlist.py` `_HEADERS`.
- `detect()` not wrapped in try/except in `tnv/agriculture.py`; outer try only catches `NotImplementedError`.
- Audit completeness: `agriculture_summary.json` includes tenant/site/mission, modality, field_name, crop_type, growth_stage_bbch, extractor_versions, model_versions, model_versions_would_have_used, quality_flags, by_data_classification, unpublishable + reasons, row_geometry_supplied, completed_at_utc.
- `AgCapturePose`/`AgAmbient`/`AgFieldContext` frozen; heads only read attributes.
- CRS default `"EPSG:4326"` on every record, propagated through GeoJSON FeatureCollection.
- `polygon_area_in_acres` uses UTM zone of centroid with EPSG:6933 EASE-Grid fallback; returns `None` if geopandas unavailable.
- DJI M3M (no blue band) routes via "multispectral" modality → crop_stress head only (SAVI works without blue); RGB head's blue-band requirement raises `ValueError` that is caught at the orchestrator's head-level `try/except`.
- `bin/tnv-agriculture.ps1` has no `.claude/thermo-venv` fallback.
- `sites/example-agriculture-2026-05-22/site.toml` ships with realistic placeholders; `[agriculture.row_geometry]` block commented out with banner explaining the scaffold gap.
- No `"PLACEHOLDER"` literals in `ml/inference/agriculture/` code paths (docstrings noting the rule are fine).

## Scope acknowledgement

Per the brief, intentionally NOT reviewed:
- Unit tests (separate ops task; scaffold).
- Stubbed bodies inside rasterio multi-band window read, vendor SDK calls (MicaSense, Headwall), `from_pretrained` methods, row-geometry rasterisation.
- Model architecture choices for the three heads.
- Performance / batching for scaled runs.
- Agronomic threshold values (VIGOR_NDVI_BINS, STRESS_SEVERITY_BINS_BY_DEFICIT) — these require per-crop / per-stage agronomy confirmation.
- USDA NASS / state ag rule integration (compliance domain).
- Real training datasets (e.g., Agriculture-Vision) integration.

## Known scaffold gap (info-only — not a defect)

Row geometry (`row_polygon_geojson`) for plant_count + weed heads is NOT plumbed through `detect()`. Without rows, weed head over-counts (crop ExG mislabelled as weed) and plant counter integrates whole-tile. cv-ml documented this honestly in the report; backend's example site.toml has `[agriculture.row_geometry]` commented out with an explicit banner. Resolution path: future API extension to `detect(extraction, *, row_polygon_geojson=None)` once `geo/` ships row-rasterisation helpers.
