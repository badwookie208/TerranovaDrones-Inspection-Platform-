# Substation PV thermal scaffold review

Date: 2026-05-22
Reviewer: reviewer agent (Claude Opus 4.7, 1M context)
Scope: `thermography/extract/substation/`, `ml/{inference,training,eval,cards}/substation/`, `tnv/substation.py`, `tnv/substation_punchlist.py`, `bin/tnv-substation.ps1`, `sites/example-substation-2026-05-22/site.toml`.

Note on origin: this document was persisted by the parent agent from the reviewer's findings. The reviewer's protocol forbids it from writing report `.md` files; verbatim findings below.

## Verdict

PASS — 1 minor, 1 info. Nothing blocks scaffold merge.

The substation scaffold cleanly inherits all the lessons learned from the prior methane and solar review cycles. Tenant isolation, NERC CIP propagation, scaffold-tag refusal with `+refine:` form, tenant guard before quality gate, no PLACEHOLDER fallback, provenance dict snapshot, schema lock between dataclass / `to_dict` / punchlist columns / JSON, modality dispatch correctness, two-pass emissivity gate, NETA load gate, frozen-dataclass safety, Windows path discipline, and audit completeness all check out. The `bin/tnv-substation.ps1` script does NOT contain the personal-home venv fallback flagged in `bin/tnv-detect.ps1`, and the example `site.toml` ships with realistic placeholders (one safer-default refinement applied post-review on the NERC CIP example value).

## Minor

| Where | Finding | Suggested fix |
|---|---|---|
| `sites/example-substation-2026-05-22/site.toml:31` | Ships `nerc_cip_classification = "public"` as the example default. Realistic for a public-perimeter inspection, but operators could copy this file for an energised-bay mission and ship BCSI imagery. | Default the example to `"unknown"` so the publishability gate forces an explicit operator decision per mission, with a stronger banner comment. **Applied post-review** — example now defaults to `"unknown"` with a banner warning. |

## Info / observations

| Where | Observation |
|---|---|
| `tnv/substation.py:304-310` | `blocking_present` recomputation is redundant given `any_blocking_gate_fired` is set off the same flag set. Not a bug — small simplification opportunity. |

## Carry-over checks from solar — all PASSED

- **M1** (scaffold-tag `+refine:` form): `_is_publishable_model_version` at `tnv/substation.py:72-87` correctly splits on `+`, strips `refine:`, and requires BOTH components to end in a publishable suffix.
- **M2** (tenant guard before quality gate): `ml/inference/substation/detect.py:179-197` runs tenant/NERC CIP validation BEFORE the `has_blocking_quality_issue()` gate at line 211.
- **M5** (no PLACEHOLDER fallback + provenance snapshot): head `predict()` signatures use required keyword-only args (no defaults); `SubstationExtraction.__post_init__` at `contract.py:389` snapshots `self.provenance = dict(self.provenance)` BEFORE `setdefault` calls.

## Other critical checks — all PASSED

- Tenant isolation end-to-end (contract `__post_init__`, detect.py guard, record `__post_init__`, JSON dump, punchlist columns) — every hop validates non-empty.
- NERC CIP propagation: extractor kwarg → provenance → detect guard → head kwarg → record field → punchlist column. No silent default beyond `"unknown"` flagged at extraction.
- Publishability gate (`tnv/substation.py:297-301`) correctly blocks every classification != `"public"` — BCSI, CEII, AND unknown all route to `deliverable_unpublishable/`.
- Modality dispatch correct (thermal → component + thermal_anomaly; uv → corona only; visual_rgb → vegetation + component); no cross-modality leakage.
- Two-pass ε gate (`thermal_anomaly_detector.py:390-407`) sets `severity_tier = None` when `material in UNRELIABLE_MATERIALS`.
- NETA load gate sets `severity_tier = None` for `load_class == "unknown"` OR `load_too_low` (< 30%).
- `detect()` not wrapped in try/except in `tnv/substation.py:477`; outer try only catches `NotImplementedError`.
- `assumed_emissivity_value` lookup checks `calibration` first then `provenance["extractor_params"]`, logs warning + skips correction if both missing (`detect.py:126-151`, `thermal_anomaly_detector.py:345-353`).
- No cross-package import violations across the three packages (verified by grep).
- `bin/tnv-substation.ps1` uses only the `venv\Scripts\python.exe` resolver — no `.claude\thermo-venv` fallback.
- Schema lock holds between `SubstationDetection` fields, `to_dict()`, and `_HEADERS` in `substation_punchlist.py:28-52`.
- Audit completeness: `substation_summary.json` includes tenant/site/mission, modality, extractor_versions, model_versions, model_versions_would_have_used, quality_flags, by_nerc_cip_classification, unpublishable + reasons, completed_at_utc.
- `SubstationCapturePose` / `Ambient` / `LoadContext` are `frozen=True`; heads only read attributes.
- CRS default `"EPSG:4326"` on every record, written through to JSON and GeoJSON FeatureCollection.

## Scaffold-acknowledged stubs (intentionally not flagged)

- Vendor SDK dispatch in `thermography/extract/substation/thermal.py`, `uv_corona.py`.
- `from_pretrained` raising `NotImplementedError` across all four heads.
- rasterio iteration in `extract_thermal_ortho`.
- `_polygon_pixel_bbox` centre-rectangle fallback in `thermal_anomaly_detector.py`.
- Flat-earth `_perframe_pixel_polygon_to_wgs84` in `_geo.py`.

These are documented honestly in the relevant docstrings and model cards.

## Scope acknowledgement

Per the brief, intentionally NOT reviewed:
- Unit tests (separate ops task; scaffold).
- Stubbed bodies inside vendor SDK dispatch, `from_pretrained`, rasterio window read, image-domain quality checks.
- Model architecture choices for the four heads.
- Performance / batching for scaled runs.
- NETA Table 100.18 threshold values (compliance domain).
- NERC CIP classification automation (today: operator-set manually; future: imagery-based auto-classification is out of scope).
- Eval / training / cards subtrees beyond the carry-over checks.
