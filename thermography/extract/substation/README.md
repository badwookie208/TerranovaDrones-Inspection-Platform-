# thermography/extract/substation

Substation multi-modality extraction. Takes raw drone / handheld sensor data
across three modalities — thermal radiometric, UV / corona, visual RGB —
and produces calibrated, georeferenced, model-ready records for `cv-ml` to
detect defects on.

## Files

| File | Purpose |
|---|---|
| `__init__.py` | Public API. Re-exports `SubstationExtraction`, the three `extract_*` entrypoints, quality enums, the emissivity table, and NERC CIP / standards constants. |
| `contract.py` | **Canonical data contract** — `SubstationExtraction`, `SubstationCapturePose`, `SubstationAmbient`, `SubstationLoadContext`. cv-ml imports only from here. |
| `thermal.py` | Thermal radiometric extraction. FLIR / DJI per-frame, plus ortho-tile sweep. Yields one `SubstationExtraction` per frame / tile. |
| `uv_corona.py` | UV / corona extraction (Ofil DayCor, CoroCAM). Yields one `SubstationExtraction` per integration window. |
| `visual_rgb.py` | Visual-RGB extraction (DJI H30T / P1 / zoom). Yields one `SubstationExtraction` per image. |
| `quality.py` | Frame-level quality-flag detection + `BLOCKING_FLAGS` enum used by cv-ml to skip bad frames. |
| `emissivity.py` | Substation-component emissivity table + unreliable-material gate. |

## The contract cv-ml relies on

`SubstationExtraction` (see `contract.py`):

- `modality`: `"thermal_radiometric" | "uv_corona" | "visual_rgb"` — branch on this for `data` shape and unit semantics.
- `data`:
  - thermal — `np.ndarray (H, W) float32` in °C
  - uv — `np.ndarray (H, W) float32` photon-count map
  - visual — `np.ndarray (H, W, 3) uint8` (or float32 linear)
- `units`: one of `ALLOWED_UNITS[modality]`.
- `capture_timestamp_utc`, `capture_pose`, `ambient`, `load_context`, `calibration`, `quality_flags`, `provenance`.
- `has_blocking_quality_issue()` — convenience for cv-ml's filter.

All fields validated in `__post_init__`. Required-key violations raise at
construction time. `provenance["nerc_cip_classification"]` defaults to
`"unknown"` if caller omits — and the `nerc_cip_unclassified` flag fires
for the downstream compliance scrub.

## Three modalities, one contract — why

Thermal, UV, and visual are physically very different signals (LWIR
Planck-inverted to °C, solar-blind UV photon counts, sRGB pixels) but they
share identical *context* requirements: pose, ambient, load context,
calibration, NERC CIP classification, and full provenance. A single
contract means cv-ml only branches on `modality` for the `data` shape — the
review-UI badges, the compliance scrub, and the audit log work identically
across all three.

## Algorithmic choices and one-line rationale

- **Emissivity two-pass.** The thermal extractor applies a uniform ε
  (selected by mission-level `assumed_emissivity_table_id` pointing into
  `DEFAULT_UNIFORM_EMISSIVITY`) at radiometric inversion time. cv-ml
  RE-derives per-component °C downstream using the per-component ε from
  `SUBSTATION_EMISSIVITY` once it has segmented the frame. The pass-one
  assumption is recorded on every extraction so the pass-two derivation
  is reproducible and auditable.

- **UV photon-count normalisation.** Vendor SDKs (Ofil, CoroCAM) report
  integrated counts per integration window. The extractor divides by the
  window duration and multiplies by 60 to produce photons / minute. This
  makes camera outputs comparable on the same ΔIntensity scale downstream.
  When the vendor SDK exposes linear gain, gain normalisation is opt-in
  via `normalise_by_gain=True`.

- **Solar reflection check (ASTM E1934 §7.3).** When solar elevation is
  above 30° on glossy hardware, the thermal extractor runs a specular-
  highlight detector before emitting calibrated °C. If the operator
  skipped the check via `run_solar_reflection_check=False`, the omission
  is recorded in `extractor_params` for audit. Stubbed for now (no
  pysolar binding yet); the gating logic returns None (= "do not run
  check") when solar elevation cannot be estimated.

- **Quality gating.** See `quality.BLOCKING_FLAGS`. Hard-blocks include
  `wind_too_high` (ISO 18434-1 5 m/s ceiling), `nuc_stale`, `saturated`,
  `rtk_lost`, `target_emissivity_unreliable`, `solar_blind_window_violation`.
  Soft flags (`ambient_too_hot`, `humidity_too_high`, `bay_id_missing`)
  propagate but do not block — they de-rate severity downstream or trigger
  operator review.

- **NERC CIP overlay.** Every `SubstationExtraction` carries
  `provenance["nerc_cip_classification"]`. Default `"unknown"` raises
  `nerc_cip_unclassified` (non-blocking). Caller should set this
  explicitly from the mission's data-handling plan; the compliance scrub
  refuses to export anything still tagged `"unknown"`.

## Standards basis

- **NETA MTS-2019 Table 100.18** — severity tiers vs phase reference at
  similar load. Live in `thermography/classify/substation.py` (not in
  this scaffold). The contract surfaces `load_context` so the classifier
  has what it needs.
- **ISO 18434-1 §6.4** — 5 m/s sustained wind ceiling for quantitative
  thermography. `ISO_18434_MAX_WIND_M_S` constant; `wind_too_high`
  blocking flag.
- **ASTM E1934-99a §7.3** — solar-reflection check requirement near solar
  noon. `ASTM_E1934_SOLAR_REFLECTION_CHECK_REQUIRED` constant.
- **NETA load floor** — 30% nameplate. Below this, ΔT-vs-similar-component
  is not a quantitative severity basis. `NETA_LOAD_REFERENCE_PERCENT`
  constant; `load_too_low` flag.
- **NERC CIP-011** (BCSI) / **FERC CEII** — data classification overlay
  on the imagery itself. Enforced as a literal in `__post_init__`.

## Substation is NOT solar and NOT methane

- Solar's reference is *plane-of-array irradiance + module-vs-baseline ΔT
  per IEC TS 62446-3*. Substation's is *phase-vs-phase ΔT at similar load
  per NETA Table 100.18*. Different standards basis, different reference
  frame, different required ambient fields.
- Methane is *absorption-based* — no emissivity field, no ΔT. Substation
  is the opposite end of the spectrum: ε is central, and reflective
  hardware (polished copper / aluminium with ε < 0.40) is a first-class
  failure mode of the inspection itself, not just the equipment.

If you find yourself bridging from `tnv/` (which is PV-thermal-specific)
or from `methane/` (absorption-based) — stop. This module is canonical
for substations.

## Status

Scaffold only. Function bodies contain algorithm outlines as comments and
raise `NotImplementedError` at the integration points (FLIR Atlas SDK,
DJI Thermal SDK, Ofil / CoroCAM SDK, rasterio ortho tile iteration,
pose interpolation, solar-elevation estimation, vendor dispatch).
Behaviour will be locked once cv-ml writes its detector against the
contract.
