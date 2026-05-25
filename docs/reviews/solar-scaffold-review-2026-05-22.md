# Solar PV thermal scaffold review

Date: 2026-05-22
Reviewer: reviewer agent (Claude Opus 4.7, 1M context)
Scope: `thermography/extract/solar/`, `ml/{inference,training,eval,cards}/solar/thermal/`, `tnv/detect.py`, `tnv/methane_punchlist.py`-style integration, `bin/tnv-detect.ps1`, `sites/acme-energy-bighorn-2-2026-05-15/site.toml` (additions).

Note on origin: this document was persisted by the parent agent from the reviewer's findings. The reviewer's own protocol forbids it from writing report `.md` files; verbatim findings copied below.

## Verdict

FIX — merge with fixes required before any real run.

The contract surface, tenant cross-checks, CRS preservation, the quality-gate `[]` semantics, the `detect()` exception contract, `ModelVersion` duplication, the `_load_raw_anomalies` round-trip field set, Windows path discipline, audit summary completeness, and the cross-package import topology are all structurally correct. **One critical defect breaks the integration boundary that this entire scaffold exists to honour**: the `pattern_hint` literal set on `SolarDetection` does not match any string that `tnv/classify.py::PATTERN_TO_CLASS` will consume (except `single_cell`), so every refined hint that flows through `to_raw_anomaly()` falls through the IEC classifier's hint path and lands in the ΔT-only fallback. Two majors plus minors below.

## Critical

| Where | Finding | Suggested fix |
|---|---|---|
| `ml/inference/solar/thermal/record.py:59-82` and `tnv/classify.py:33-46` | `SolarDetection.pattern_hint` literals are `{single_cell, sub_string, full_string, full_module, hotspot_cluster, linear, random, unknown}`. `tnv/classify.py::PATTERN_TO_CLASS` keys are `{angle_dependent, string_uniform, module_uniform, substring, single_cell, multi_cell, edge_gradient, junction_box, soiling, shadow_match, irregular_diffuse}`. Only `single_cell` overlaps. `to_raw_anomaly()` emits `[pattern_hint]` and `classify._classify_one` walks `raw.pattern_hints` looking up `PATTERN_TO_CLASS.get(hint)`; for every solar pattern except `single_cell` the lookup returns `None`, the hint path is skipped, and the IEC classifier falls through to the ΔT-only assignment. The IEC classifier will never see a learned bypass-diode / full-string / soiling / cluster signature. This is the exact contract that the projection method exists to honour, and it is broken. | Decide one direction and align: either (a) extend `tnv/classify.py::PATTERN_TO_CLASS` with the solar literals, or (b) translate inside `SolarDetection.to_raw_anomaly()` to the strings `tnv/classify.py` already consumes (`sub_string -> substring`, `full_string -> string_uniform`, `full_module -> module_uniform`, `hotspot_cluster -> multi_cell`). Option (b) is smaller and respects the "locked schema" assertion on `RawAnomaly`. Cite the chosen mapping in `record.py` so future renames stay synchronised. |

## Major

| Where | Finding | Suggested fix |
|---|---|---|
| `tnv/detect.py:259-273` | Docstring on `_is_publishable_model_version` describes a "belt-and-suspenders" check on the refiner's stage for `"hotspot_unet-0.1.0-prod+refine:pattern_classifier-0.1.0-scaffold"` → False. The code only checks the originating (left) component, so that input actually returns True and a prod-hotspot record refined by a scaffold-stage pattern classifier gets marked publishable. Behaviour and docstring disagree. | Either implement the refiner check (split on `+`, also verify the right side's suffix when `+refine:` is present) or fix the docstring example to match what the code does. The cv-ml report indicates the refiner SHOULD also be gated; pick the safer behaviour and align the doc. |
| `ml/inference/solar/thermal/detect.py:107-145` | The orchestrator's quality-gate branch (L119-130) returns `[]` BEFORE the tenant-isolation guard runs (L132-145). If an extraction with a blocking flag is built with missing/empty tenant/site/mission (a real bug in the upstream extractor builder), `detect()` silently returns `[]` instead of raising — the audit log loses the programming error. Working agreement #2 (non-negotiable) deserves precedence. | Run the tenant-isolation guard FIRST, then the quality gate. |
| `ml/inference/solar/thermal/detect.py:48-78` | `_HEADS` is a module-level mutable dict shared across processes/threads. `_get_head` is not thread-safe and the heads themselves carry parameters / device state. In a queue/worker context two concurrent `detect()` calls on the same worker may race the lazy construction. The methane equivalent has the same shape and is not fixed yet; flagging here since this scaffold ships heavier heads (PyTorch nn.Modules). | Either wrap construction in a threading.Lock or construct the heads up front in a process-init hook. Not blocking for scaffold merge but should land before backend wires queue workers. |
| `thermography/extract/solar/rjpeg.py:235-238` | Camera-model EXIF vs. mission-`calibration.camera_model` mismatch path is empty — the `pass` branch silently drops the disagreement without raising or flagging. The audit-log claim ("the audit log can show which frames disagreed") is not implemented. | Emit a `camera_model_mismatch` quality flag (add to `QUALITY_FLAGS`) and `logger.warning` with frame path + both model values so the audit trail records the disagreement. |
| `thermography/extract/solar/contract.py:393` | `provenance.setdefault("model_version", None)` mutates the caller's provenance dict from inside `__post_init__`. | Either snapshot the dict (`self.provenance = dict(self.provenance); self.provenance.setdefault(...)`) or stop setting the default in `__post_init__`. |
| `tnv/detect.py:340-470` | `tnv/detect.py:run()` lacks a job-idempotency check. Re-running on the same site overwrites `analysis/raw_anomalies.json` / `solar_detections.json` / `detect_summary.json` without backup. Working agreement #6 ("audit log everything") is at risk. | Either (a) write outputs to a timestamped subfolder and update a `current/` symlink, or (b) refuse to overwrite if `detect_summary.json` exists unless `--force` is passed. |

## Minor

| Where | Finding | Suggested fix |
|---|---|---|
| `ml/inference/solar/thermal/models/pattern_classifier.py:332-333` | `_with_refined_hint` uses `object.__setattr__` to preserve `detection_id` and `created_at_utc` on a dataclass that is not declared frozen. Misleading convention. | Pass `detection_id` and `created_at_utc` as constructor kwargs. |
| `ml/inference/solar/thermal/models/pattern_classifier.py:258` | `_crop_window_around_local_peak` finds the LOCAL PEAK OF THE WHOLE TILE rather than the peak inside the detection's bbox. With multiple hotspots in one tile, every detection gets refined against the SAME crop. | Document as "single-hotspot-per-tile" approximation or accept the pixel polygon from `HotspotUNet.predict`. |
| `tnv/detect.py:445-457` | `any_blocking_gate_fired` is captured but the per-extraction blocking flag set is not — only the union of flags across all extractions lands in `detect_summary.json`. | Track `blocking_extractions_count` and add to `detect_summary.json`. |
| `thermography/extract/solar/ortho.py:242-244` | Capture timestamp falls back to file mtime when the mission planner does not provide it. `tnv/detect.py` never passes a capture timestamp to `extract_tiles`. | Add an optional `capture_utc` parameter to `extract_tiles` and propagate from `tnv/detect.py`. |
| `sites/acme-energy-bighorn-2-2026-05-15/site.toml:36-41` | `[acquisition]` values are 0 (operator unfilled). Detection still runs but with meaningless severity (irradiance unknown, ambient_too_cold fires at 0°C < 5°C). | Ship example with realistic placeholders and a comment that they MUST be replaced. |
| `bin/tnv-detect.ps1:45` | Falls back to `C:\Users\badwo\.claude\thermo-venv\Scripts\python.exe` if no local venv. Hardcoded personal-home path. | Drop the personal-home fallback or move it behind a `$env:TNV_PYTHON` override. |

## Info / confirmations

- Tenant-isolation chain is intact end-to-end (extraction provenance → `_provenance_for(model_version)` deep-copy → head `predict(... tenant_id=...)` keyword-only → `SolarDetection.__post_init__` non-empty check → `to_dict()` includes tenant_id in `solar_detections.json`). Confirmed.
- `RawAnomaly` correctly NOT carrying `tenant_id` is preserved on `SolarDetection.to_dict()` — the rich record is the audit anchor. Confirmed.
- CRS default `"EPSG:4326"` on `SolarDetection` propagates through `to_dict()`. Confirmed at `record.py:126, 272`.
- `ModelVersion` is independently defined in `ml/inference/solar/thermal/_version.py` and `ml/inference/oil_gas/methane/_version.py`. No cross-domain import. Confirmed.
- Cross-package import topology: `ml/inference/solar/thermal/` imports `tnv.classify.RawAnomaly` ONLY in `record.py:56`. `thermography/extract/solar/` imports only from `tnv.ingest` and `tnv.validate`. `tnv/detect.py` imports only from `thermography.extract.solar` and `ml.inference.solar.thermal`. No violations.
- `tnv/detect.py` exception contract: `try/except NotImplementedError` wraps only the generator iteration; `detect(extraction)` is called inside that block but `ValueError` is NOT caught and will propagate. Confirmed.
- `raw_anomalies.json` round-trip: every field `_load_raw_anomalies` reads (`id`, `lat`, `lon`, `delta_t_c`, `module_id`, `inverter_id`, `string_id`, `pattern_hints`, `rgb_thumbnail`, `thermal_thumbnail`) is emitted by `tnv/detect.py`. Confirmed.
- Summary file is written regardless of detection count. Confirmed.

## Scope acknowledgement

Per the brief, intentionally NOT reviewed:
- Unit tests (separate ops task; scaffold).
- Stubbed bodies inside `ortho.extract_tiles` rasterio window read, `rjpeg.extract_frame` DJI SDK call, the `from_pretrained` methods, the image-domain quality checks (`check_saturation`, `check_motion_blur`, `check_partial_module`).
- Model architecture choices for `HotspotUNet` / `PatternClassifier`.
- Performance / batching for scaled runs.
- Numerical thresholds inside `iec_thresholds.toml` (compliance domain).
- Eval / training / cards subtrees.
