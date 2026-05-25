# Methane plume detection scaffold review

Date: 2026-05-20
Reviewer: reviewer agent (Claude Opus 4.7, 1M context)
Scope: thermography/extract/methane/, ml subtrees under oil_gas/methane, tnv/methane.py, tnv/methane_punchlist.py, bin/tnv-methane.ps1.

## Verdict

FIX -- merge with fixes required before any real run.

The contract surface (MethaneExtraction, MethaneDetection, detect), tenant/site/mission cross-checks, scaffold-suffix refusal, CRS defaulting, the quality gate routing in detect, and the cross-package import topology are all structurally correct. Two real defects in tnv/methane.py would make the pipeline crash on the very first call against any extractor and silently corrupt the audit trail on the unpublishable-routing path. They are scoped, local, and easy to fix but they must land before this scaffold can be exercised end-to-end. Schema-lock and the ValueError exception contract are preserved across the rest of the diff.

## Critical

### C1 -- tnv/methane.py:131-143 -- extractor kwargs do not match any extractor signature

extractor_kwargs is constructed with keys (raw_paths, calibration_id) that NONE of extract_ogi, extract_tdlas, or extract_hyperspectral accept. All three extractors are keyword-only and require sensor-specific path arguments (video_path + telemetry_path; measurements_path + telemetry_path + ambient_series_path + wind_series_path; cube_path + wavelength_cal_path + telemetry_path) plus ambient dict, wind WindVector or None, and a calibration dict. The current call will raise TypeError before the extractor body runs, which means the except NotImplementedError handler at L144 is unreachable.

Fix: dispatch on sensor_type and build the kwargs per-extractor. The [methane] block in site.toml should be redesigned to carry the sensor-specific keys explicitly (e.g. [methane.ogi], [methane.tdlas], [methane.hyperspectral]) and _require_methane_cfg should validate them. calibration_id is not a thing the contract knows about; it must be wrapped into the calibration dict alongside calibration_date_utc plus the sensor-specific calibration keys enumerated in contract.MethaneExtraction post-init.

### C2 -- tnv/methane.py:143 -- extractors are generators, not single-value returns

The three extractors are generators (they yield MethaneExtraction). extractor_fn(**extractor_kwargs) returns an iterator, never a single MethaneExtraction. The type annotation in the assignment is misleading; the variable binds an iterator object, after which extraction.provenance lookup will AttributeError, and detect(extraction) is given a generator instead of an extraction. Schema lock is broken at the boundary.

Fix: iterate the extractor and accumulate list of MethaneDetection across all yielded extractions. Cross-check tenant/site/mission inside the loop so a mismatched yield (defence-in-depth) is caught. Roll up extractor_version, model_versions, and quality_flags as a union across all yielded extractions in the summary.

C1 and C2 together mean no extractor can be successfully invoked through this orchestrator today. Both must be fixed before any real or even NotImplementedError-path testing of the pipeline.

## Major

### M1 -- tnv/methane.py:176, 197 -- model_version drops from summary on empty detections

When detect returns an empty list (quality gate fired), model_versions is written as an empty list in the summary. The audit trail loses the model version that WOULD have run, which is exactly the field a customer security questionnaire reaches for.

Fix: independently of detections, resolve the registry-pinned model version via MODEL_VERSION_REGISTRY[sensor_type] (once C1/C2 are fixed there is a single sensor_type per run) and write that to summary under a separate key (e.g. model_version_would_have_used). The detection-derived model_versions list stays as evidence of what actually ran.

### M2 -- tnv/methane.py:94-98 -- quality-gate reason only fires when detections is empty AND flags is non-empty

_build_unpublishable_reasons only triggers the quality-gate-fired reason when both: no detections AND extraction.quality_flags is non-empty. Both conditions are needed today, but the message will not fire if the extractor yields detections in spite of quality flags (which is allowed in the contract; soft flags do not block). The audit reason should reflect BLOCKING quality flags explicitly.

Fix: change the second branch to check if any flag in extraction.quality_flags is in BLOCKING_FLAGS, regardless of detection count, and import BLOCKING_FLAGS from thermography.extract.methane.quality.

### M3 -- tnv/methane.py:84 -- scaffold suffix test is correct but accepts unintended siblings

The endswith dash-scaffold test is correct as a string-suffix test (verified per check 4 of the brief). However, it will also match an unintended future stage suffix like dash-scaffold-test. Cheap to harden.

Fix: match against an explicit allow-list of approved suffixes (e.g. only dash-prod) and treat anything not in that set as unpublishable. This inverts the test from deny-scaffold to allow-only-prod, which is the safer default for a regulated detection product.

### M4 -- tnv/methane_punchlist.py:27-42 -- XLSX export omits CRS

The HEADERS list omits crs. The contract has CRS as a load-bearing field (working agreement 4) and to_dict and the GeoJSON exporter both carry it. XLSX consumers who pull centroid coords get no CRS provenance.

Fix: add crs to HEADERS and d.crs to the row builder; widen widths correspondingly.

### M5 -- ml/inference/oil_gas/methane/models/ -- PLACEHOLDER fallback subverts tenant invariant

Affected files: ogi_plume_unet.py:319-331, tdlas_plume_detector.py:155-169, hyperspectral_plume_detector.py:116-132.

The model heads construct MethaneDetection with tenant_id falling back to the literal string PLACEHOLDER via an "or" expression. The fallback will sneak past MethaneDetection post-init (PLACEHOLDER is a non-empty string), and the orchestrator overwrites it afterwards; but if a head is ever called outside detect (in a unit test, in a notebook), a record with tenant_id=PLACEHOLDER is constructable and the tenant-isolation invariant becomes a label, not a guarantee.

Fix: either (a) make the orchestrator the only construction site by having heads return raw tuples/dicts that detect converts into MethaneDetection, or (b) keep heads returning records but pass tenant/mission/site/model_version as required kwargs so a missing provenance entry surfaces as TypeError at the head boundary instead of a silent PLACEHOLDER. Option (b) is the smaller change.

### M6 -- ml/inference/oil_gas/methane/models/hyperspectral_plume_detector.py:34-36 -- private helper imported across heads

The hyperspectral head imports the PRIVATE helper _pixel_polygon_to_wgs84 from the OGI head module. The leading underscore is a do-not-import-me signal; this couples two heads to a stub geolocation routine that is documented as a placeholder. When the real geolocation lands in geo/, two import sites will need to chase the move.

Fix: promote _pixel_polygon_to_wgs84 to a small shared helper module (e.g. ml/inference/oil_gas/methane/_geo.py) or, preferred, import a real implementation from geo/. Remove the underscore from the public-facing name.

## Minor

### m1 -- tnv/methane.py:40 -- _SCAFFOLD_EXTRACTOR_VERSIONS is a brittle string-set

A stale extractor version landing under a different number will silently mark a run as publishable.

Fix: mirror the same suffix-based scheme as model_version (e.g. require extractor_version to be 0.1.0-prod for publishable).

### m2 -- tnv/methane.py:204-205 -- short_id falls back to site_dir.name silently

The short_id lookup falls through to site_dir.name when the [site] block is missing. Other tnv drivers (tnv/analyze.py) assume the same; not strictly worse here, but worth a comment.

Fix: add a comment or surface a warning when falling back to site_dir.name.

### m3 -- ml/inference/oil_gas/methane/_version.py -- flat dict requires downstream string-parsing

The registry is a flat dict, but the version string already encodes a stage suffix. Downstream code (tnv/methane.py:84) parses that suffix by string operation.

Fix: promote to a small NamedTuple (name, semver, stage) and have tnv/methane.py consume the stage attribute directly.

### m4 -- ml/inference/oil_gas/methane/models/ogi_plume_unet.py:341-400 -- dropped detections are silent

_pixel_polygon_to_wgs84 uses small-angle flat-earth with a hardcoded 60-degree diagonal FOV. Documented as placeholder, correct for scaffold, but the function silently returns None when pose is None, which the caller then drops without logging.

Fix: log a warning when dropping a contour due to missing pose, so the audit trail records why a detection that the model produced was discarded.

### m5 -- thermography/extract/methane/quality.py:84-122 -- image-domain quality checks silently skipped

Several quality checks (check_saturation, check_motion_blur, check_low_contrast_background) raise NotImplementedError, which collect_frame_flags then swallows. This means in scaffold runs, image-domain quality flags never fire. Documented but worth a one-line logger.debug in the aggregator so it is visible in logs.

Fix: add a single logger.debug call once per aggregator invocation noting that image-domain quality checks were skipped.

## Info (not actionable now)

- ml/inference/oil_gas/methane/detect.py:74-176 -- the detect exception contract is exactly as documented in the brief: model failure returns empty list, missing tenant/mission/site raises ValueError. tnv/methane.py does not wrap this call in try/except. Confirmed good.
- thermography/extract/methane/contract.py:57-117 -- CapturePose and WindVector are dataclass(frozen=True). No mutation site found in any head. Confirmed good.
- tnv/methane.py uses pathlib.Path throughout; no string-concatenation of paths. Confirmed good for Windows-primary repo.
- ml/eval/oil_gas/methane/metrics.py -- all four metrics are real implementations (IoU, Hungarian-matched instance F1, MAE/MAPE, latency percentiles). No fabricated numbers. Model card metric tables are TODO per scaffold rules.
- ml/inference/oil_gas/methane/__init__.py -- clean public surface (detect, MethaneDetection, MODEL_VERSION_REGISTRY). tnv/methane.py imports only from this surface.
- Cross-package import audit: thermography/extract/methane/ imports nothing from tnv/ or ml/ (confirmed by grep). ml/inference/oil_gas/methane/detect.py imports thermography.extract.methane.contract only. tnv/methane.py does NOT import from tnv/classify.py, tnv/production_loss.py, tnv/punchlist.py, ml.training, or ml.eval. Confirmed good.
- Scaffold-suffix string-check is non-inverted (verified). A dash-prod release will route to deliverable/ as intended.

## Scope acknowledgement

Per the brief, I intentionally did NOT review:

- Unit tests (separate ops task).
- Model architecture choices (cv-ml scaffold; weights do not exist yet).
- Performance (no real data to bench).
- The placeholder numerical values in REGULATORY_CLASS_THRESHOLDS_KG_HR (flagged for compliance).
- The decision to run the pipeline synchronously in tnv/ rather than through a queue or FastAPI (out of scope per explicit user decision).

The findings above are restricted to structural correctness: contract integrity, tenant/CRS/model-version propagation, schema-lock between record.py, to_dict, punchlist headers, and JSON; exception contract on detect; scaffold-suffix routing; and cross-package import discipline.
