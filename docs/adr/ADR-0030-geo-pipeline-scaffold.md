# ADR-0030: Geo pipeline scaffold — orthomosaic stitching + tile pyramid generation

- **Status**: Accepted (scaffold-layer adoption; closes ADR-0025 Priority 5 of 6)
- **Date**: 2026-06-27
- **Domain**: Platform-wide geo layer. Extends the existing `geo/` package (which already provides `transform.py` / `metrics.py` / `utm.py` / `rasterise.py` + export stubs in `exports.py`) with the per-domain orthomosaic stitching pipelines + the domain-agnostic tile pyramid generation pipeline.
- **Decision-makers**: Platform owner; geospatial agent (primary; owns the pipeline implementations); cv-ml + thermography agents (consume Capture; produce Orthomosaic-routed detections); flight-ops agent (Capture is the natural output of Mission execution); reviewer agent (gate-review at candidate-stage advancement).

## Honest scope statement — read first

**This is a scaffold-layer adoption ADR.** It establishes:

1. The `geo._version` pipeline-version registry, mirroring
   `ml.inference.<domain>._version` + `flight_ops._version` patterns.
2. Three pipeline classes at `0.1.0-scaffold` stage:
   - `SolarOrthomosaicStitchingPipeline` (solar IN FOCUS per ADR-0025)
   - `SubstationOrthomosaicStitchingPipeline` (substation IN FOCUS)
   - `TilePyramidPipeline` (domain-agnostic)
3. The data contracts that flow between them: `Capture` (input) →
   `Orthomosaic` (intermediate) → `TilePyramid` (output).

**What this ADR does NOT do**:

- Does NOT touch the pre-existing `geo/transform.py` / `metrics.py` /
  `utm.py` / `rasterise.py` modules (they're already working; this
  ADR is additive).
- Does NOT implement orthomosaic stitching. `stitch()` raises
  `NotImplementedError`. Per the platform's `flight_ops/adapters/`
  scaffold discipline, real implementation lands when operator-side
  vendor tool integration is in place.
- Does NOT implement tile pyramid generation. `generate()` raises
  `NotImplementedError`.
- Does NOT add active pipeline classes for methane (oil_gas) or
  agriculture domains. Per ADR-0025 (platform-focus strategic pivot;
  2026-06-21), those domains are STEWARDSHIP. The
  `geo/pipelines/oil_gas/__init__.py` + `geo/pipelines/agriculture/__init__.py`
  placeholder files receive stewardship-status callouts in this commit;
  no pipeline classes constructed.
- Does NOT refactor `geo/exports.py` (still STUBS per the existing
  module docstring). That refactor is documented as forward work.

## Context

### Pre-existing geo/ state

Per CLAUDE.md `## Repo layout`, `geo/pipelines/<domain>/` was assumed
to exist. The pre-existing `geo/` package has substantial scaffolding:

| Module | Status | Lines |
|---|---|---|
| `geo/__init__.py` | Working surface | 28 |
| `geo/transform.py` | Working (pixel ↔ world transforms; ORTHO + PER-FRAME) | 569 |
| `geo/metrics.py` | Working (area/distance/centroid helpers) | 177 |
| `geo/utm.py` | Working (UTM zone lookup) | 82 |
| `geo/rasterise.py` | Working (row-polygon rasterisation for agriculture) | 286 |
| `geo/exports.py` | STUBS (GeoJSON / KML / Shapefile / GeoPackage / COG / MBTiles all raise NotImplementedError per the module's refactor note) | 170 |
| `geo/pipelines/<domain>/__init__.py` | Placeholders (1-line docstring) | ~7 lines each × 4 domains |

The GAP per ADR-0025 §"Reallocated capacity targets" Priority 5 was
the per-domain pipeline modules themselves (not yet authored) + the
domain-agnostic tile pyramid pipeline.

### Why now (2026-06-27)

Per ADR-0025 (2026-06-21), Priority 5 is "Geo pipeline build-out
(orthomosaic stitching + tile pyramid generation + per-detection
georeferencing)". Priorities 1-4 landed 2026-06-22 → 2026-06-26:

- P1: flight-ops scaffold (ADR-0026; 2026-06-22-24)
- P2: NERC CIP customer playbook (ADR-0027; 2026-06-24)
- P3: solar per-tenant onboarding playbook (ADR-0028; 2026-06-25)
- P4: substation per-tenant DPA flow runbook (ADR-0029; 2026-06-26)

The geo pipeline is the natural Priority 5 deliverable. Per-detection
georeferencing is already covered by `geo/transform.py`; the
ORTHOMOSAIC + TILE PYRAMID layers are what this ADR scaffolds.

### Why scaffold-tier first

Same logic as ADR-0026 flight-ops scaffold:

1. Python cannot link orthomosaic stitching natively. The real
   implementation requires NodeODM (REST API + subprocess) OR Pix4D
   Engine (license-gated commercial) OR OpenDroneMap CLI (open-source;
   bundled separately). Each path is operator-side cost + integration
   work.
2. Tile pyramid generation can use rio-cogeo + mbutil (Python-native;
   adds dependencies) OR gdal2tiles (subprocess) OR TiTiler (server-
   side; eliminates pre-rendering). Vendor + library selection is a
   forward decision.
3. The scaffold defines the CONTRACT that future candidate-stage work
   inherits. Future operator IT lead onboarding includes vendor tool
   selection + integration; the scaffold gives that work a clear
   landing surface.

---

## Decision

### Pipeline-version registry pattern (mirrors flight_ops + ml.inference)

`geo/_version.py` defines:

```python
class PipelineVersion(NamedTuple):
    name: str
    semver: str
    stage: str  # scaffold / candidate / shadow / prod
    def __str__(self) -> str:
        return f"{self.name}-{self.semver}-{self.stage}"

MODEL_VERSION_REGISTRY: dict[str, PipelineVersion] = {
    "solar_orthomosaic_stitcher": PipelineVersion(...),
    "substation_orthomosaic_stitcher": PipelineVersion(...),
    "tile_pyramid_generator": PipelineVersion(...),
}
```

Same stage ladder as the ML head + flight-ops registries.

### Pipeline class shape

All three pipeline classes share:

- Constructor takes `vendor_tool: str` (operator-side tool identifier;
  recorded for audit).
- `pipeline_version` + `pipeline_version_str` properties.
- Domain-specific entry method:
  - `SolarOrthomosaicStitchingPipeline.stitch(captures, *, tenant_id, mission_id, site_id, output_dir) -> Orthomosaic`
  - `SubstationOrthomosaicStitchingPipeline.stitch(...)` same signature
  - `TilePyramidPipeline.generate(orthomosaic, *, output_dir, min_zoom, max_zoom, tile_format) -> TilePyramid`
- All raise `NotImplementedError` at scaffold stage with operator-
  readable messages pointing at this ADR.

### Data contracts

`geo/pipelines/contracts.py` defines:

- `BoundingBox(min_lat, min_lon, max_lat, max_lon)` — frozen; WGS84 validated.
- `Capture(image_path, tenant_id, mission_id, site_id, capture_lat, capture_lon, capture_alt_m_wgs84, yaw_deg, gimbal_pitch_deg, focal_length_px, sensor_width_px, sensor_height_px, captured_at_utc, rtk_fix)` — frozen; tenant isolation enforced; lat/lon/yaw/pitch validated.
- `Orthomosaic(output_path, tenant_id, mission_id, site_id, bounding_box, crs, gsd_cm_per_px, capture_count, pipeline_version, vendor_tool, created_at_utc)` — frozen; output of stitch().
- `TilePyramid(output_path, tenant_id, mission_id, site_id, source_orthomosaic_path, bounding_box, min_zoom, max_zoom, tile_format, pipeline_version, vendor_tool, created_at_utc)` — frozen; output of generate(); zoom range + tile format validated.
- `TileFormat = Literal["webp", "png", "jpeg"]`.

Tenant isolation enforced at the dataclass layer per working agreement #2 — empty `tenant_id` / `mission_id` / `site_id` raises ValueError.

### ADR-0025 IN-FOCUS scope discipline

Per ADR-0025:
- Solar + substation orthomosaic pipelines CONSTRUCTED.
- Methane (oil_gas) + agriculture pipeline subpackages: placeholder
  `__init__.py` files receive STEWARDSHIP-status callouts. No pipeline
  classes constructed at v0.1.0.

This mirrors the model card stewardship-status pattern landed
2026-06-21 (commit `0b6dc989`).

### Publishability gate (forward-looking)

Future `tnv/geo_pipeline.py` (NOT in this commit) will enforce: refuse
to ingest orthomosaics or tile pyramids from `-scaffold` pipelines into
customer deliverables. Same publishability discipline as `tnv/flight_ops.py`
(ADR-0026).

---

## Consequences

### Positive

- **Geo pipeline scaffold tier complete** for the IN-FOCUS domain pair.
- **Pipeline-version registry pattern extends to a third layer** — ML
  heads + flight-ops adapters + geo pipelines. The platform's
  scaffold/candidate/shadow/prod ladder is now consistent across all
  three.
- **Contract types (BoundingBox / Capture / Orthomosaic / TilePyramid)
  are binding across vendors** — operator IT lead choosing NodeODM vs
  Pix4D vs OpenDroneMap at candidate-stage advancement does NOT change
  the downstream data shape.
- **ADR-0025 strategic-pivot rollup: 5 of 6 priorities now complete.**
  Only Priority 6 (customer-facing review UI) remains.
- **Forward-engineering work surfaces are clear**: candidate-stage
  advancement is a per-vendor commit + ADR.

### Negative

- **No real orthomosaics yet.** Operators cannot produce a stitched
  orthomosaic until candidate-stage advancement lands.
- **No real tile pyramids yet.** Same constraint.
- **Vendor tool selection is operator-side.** Each candidate-stage
  advancement requires explicit vendor + library selection (NodeODM
  vs Pix4D vs OpenDroneMap; rio-cogeo + mbutil vs gdal2tiles vs
  TiTiler).
- **`geo/exports.py` stubs remain stubs.** GeoJSON / KML / Shapefile /
  GeoPackage / COG / MBTiles export functions raise NotImplementedError
  per the existing module docstring. Refactor from
  `tnv/*_punchlist.py` is forward work.

### Mitigating actions

- **Forward work named explicitly** (§"Forward work" below).
- **Vendor-agnostic contracts** mean candidate-stage advancement is a
  per-vendor wrap, not a per-vendor rewrite.
- **Domain-agnostic TilePyramidPipeline** means tile pyramid integration
  is one commit covering solar + substation + (future) reactivated
  domains.

---

## Forward work (named; not in this commit)

| Surface | Owner |
|---|---|
| Candidate-stage `SolarOrthomosaicStitchingPipeline.stitch()` — NodeODM REST API integration OR Pix4D Engine OR OpenDroneMap CLI | geospatial |
| Candidate-stage `SubstationOrthomosaicStitchingPipeline.stitch()` — same vendor choice + PPK post-processing integration | geospatial + flight-ops |
| Candidate-stage `TilePyramidPipeline.generate()` — rio-cogeo + mbutil OR gdal2tiles OR TiTiler | geospatial |
| `tnv/geo_pipeline.py` publishability gate (mirrors `tnv/flight_ops.py`) | backend + geospatial |
| `geo/exports.py` refactor from `tnv/*_punchlist.py` GeoJSON/KML helpers | backend + geospatial |
| `geo/exports.export_cog()` real implementation (rio-cogeo) | geospatial |
| `geo/exports.export_mbtiles()` real implementation (mbutil) | geospatial |
| Per-tenant orthomosaic ingestion to S3 + STAC catalog update | backend + geospatial |
| Reviewer agent gate-review at each candidate-stage advancement | reviewer |
| Reactivation of methane / agriculture pipeline scaffolds IF ADR-0025 superseded | geospatial |

---

## Alternatives considered

### A. Skip the scaffold; jump directly to candidate-stage with NodeODM integration

**Rejected**. Same logic as ADR-0026 alternative A. Hard-coupling to NodeODM at the first commit forecloses Pix4D + OpenDroneMap without rewrite. Vendor-agnostic contracts pay off across the platform's lifetime.

### B. Author one combined `OrthomosaicStitchingPipeline` covering both solar + substation

**Rejected**. Solar + substation are STRUCTURALLY different: continuous-coverage boustrophedon (solar) vs discrete-component oblique RTK (substation). The two pipelines exploit different stitching priors (solar: panel-row grid snapping; substation: PPK-corrected RTK + per-bay sub-mosaics). Per-domain pipeline classes mirror the per-domain target planner pattern from ADR-0026.

### C. Build active oil_gas + agriculture pipeline scaffolds (full 4-domain coverage)

**Rejected**. Per ADR-0025 stewardship discipline, methane + agriculture get NO new active investment. Adding active pipeline scaffolds would violate the strategic pivot.

### D. Defer geo pipeline scaffold until first customer engagement teaches lessons

**Rejected**. Same logic as ADR-0026 / ADR-0027 / ADR-0028 / ADR-0029. Strategic pivot commits to readiness; first-customer-friction must be minimized.

### E. Bundle the `geo/exports.py` refactor into this commit

**Rejected (scope reason)**. Refactoring `tnv/*_punchlist.py` GeoJSON/KML helpers touches working customer-deliverable code. Bundling would either (a) bloat this commit, or (b) risk regression in existing solar/substation/methane/agriculture delivery flows. Forward work; bounded follow-on.

---

## Verification

After this commit:

1. **Package imports work**: `python -c "from geo import MODEL_VERSION_REGISTRY; from geo.pipelines import BoundingBox, Capture, Orthomosaic, TilePyramid, TilePyramidPipeline; from geo.pipelines.solar import SolarOrthomosaicStitchingPipeline; from geo.pipelines.substation import SubstationOrthomosaicStitchingPipeline"` succeeds.
2. **Registry has 3 entries**: `solar_orthomosaic_stitcher`, `substation_orthomosaic_stitcher`, `tile_pyramid_generator` — all at `-scaffold`.
3. **Pipeline classes raise NotImplementedError** on `stitch()` / `generate()` with operator-readable messages pointing at this ADR.
4. **Tenant isolation enforced** on contract dataclasses (Capture / Orthomosaic / TilePyramid) — empty `tenant_id` / `mission_id` / `site_id` raises ValueError.
5. **Stewardship-status callouts present** on `geo/pipelines/oil_gas/__init__.py` + `geo/pipelines/agriculture/__init__.py`.
6. **Pytest** — new tests in `tests/test_geo_pipelines_scaffold.py` pass; existing 341 tests unchanged.
7. **No imports from `ml.inference.*` / `thermography.*` / `tnv.*` / `flight_ops.*`** — `geo/` is a sibling package; isolation preserved.
8. **Existing `geo/transform.py` + `metrics.py` + `utm.py` + `rasterise.py` + `exports.py` untouched** — confirmed via `git diff HEAD --stat`.

---

## Cross-references

- ADR-0025: platform-focus strategic pivot — Priority 5 closed by this commit.
- ADR-0026: flight-ops module scaffold — sibling precedent for vendor-agnostic scaffold pattern; `Capture` dataclass is the natural input shape from flight-ops Mission execution.
- ADR-0027: NERC CIP customer playbook — substation pipeline scaffold's classification-flow concern cites this.
- ADR-0028: solar per-tenant onboarding playbook — solar pipeline scaffold's customer-engagement context.
- ADR-0029: substation per-tenant DPA flow runbook — substation pipeline scaffold's operator-IT-lead-facing procedure context.
- ADR-0030: this ADR.
- `geo/__init__.py` package docstring — original CRS + sub-module conventions.
- `geo/transform.py`: per-detection georeferencing (working; not modified by this ADR).
- `geo/exports.py`: GIS export stubs (still stubs; forward work).
- CLAUDE.md `## Repo layout` `geo/pipelines/<domain>/` — assumed structure now materially populated for the IN-FOCUS domain pair.

---

## Honest scope reminder

**This is a scaffold-layer adoption ADR.** Three pipeline classes land at `0.1.0-scaffold`; data contracts (Capture / Orthomosaic / TilePyramid / BoundingBox) land + are binding for future vendor-agnostic candidate-stage advancement. No real stitching; no real tile generation; no `geo/exports.py` refactor.

**ADR-0025 strategic-pivot rollup**: **5 of 6 priorities complete** post-this-commit. Priority 6 (customer-facing review UI) is the remaining strategic-pivot deliverable.

**ADR landscape post-this-commit**:

| ADR | Type | Status |
|---|---|---|
| 0025 | Platform-focus strategic pivot | Accepted |
| 0026 | Flight-ops module scaffold | Accepted |
| 0027 | NERC CIP customer playbook | Accepted |
| 0028 | Solar per-tenant onboarding playbook | Accepted |
| 0029 | Substation per-tenant DPA flow runbook | Accepted |
| **0030** | **Geo pipeline scaffold (this)** | **Accepted (scaffold layer)** |

**Pytest target**: 341 → 341 + N (new geo pipeline scaffold tests).
