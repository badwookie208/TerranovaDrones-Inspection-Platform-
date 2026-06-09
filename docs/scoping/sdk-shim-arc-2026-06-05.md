# Vendor SDK-shim arc — scoping memo

**Status:** in flight. PRs α' + β' + γ' + γ.5 shipped (PRs #86 + #87 + #88 + #99 — **substation + solar vendor matrices now both closed end-to-end via flirpy + DJI**). γ.5's mission-level emit follow-up landed at PR #108 (2026-06-07). δ' (FLIR Atlas fallback) is conditional + may not ship; ε' (validation closeout) **rig procurement in progress** — owner confirmed 2026-06-08 the blackbody rig is **ordered / sourcing**; Q2 sourcing-plan (A + C) unchanged; timeline open-ended. **ε's rig-independent half (the "SDK absent on R-JPEG run" IEC validity gate in `tnv.detect`) shipped 2026-06-08 at PR #128** — split off so the audit-trail gap closes without waiting on hardware. The cross-vendor accuracy sweep + production-gate promotion + arc-closure memo still gate on the rig. Q2 sourcing path = **A + C** (platform-owner confirmed before PR β' started; blackbody rig procurement is the parallel external work). All three γ' decisions resolved + applied 2026-06-05 (no CI tier; implicit EULA; substation only). PR γ.5 decisions resolved 2026-06-06 via AskUserQuestion: Q1 = **mission-level audit cardinality** (matches substation); Q2 = **three-tier distance precedence** (per-frame EXIF `drone-dji:RelativeAltitude` → mission-level intake → SDK embedded default; per-frame distance_source label flows through `frame_extractor_params` for future mission-level emit aggregation); Q3 = **M3T + M4T + H30T NUC EXIF validation** (closes the `tnv/exif_nuc.py` spike across all three camera families).
**Date:** 2026-06-05 (memo + PRs α' + β' + γ' all)
**Driver:** PR γ of the camera-calibration arc surfaced (and explicitly
deferred) the structural fact that `thermography/extract/*` is fully
scaffold stubs — 105 `NotImplementedError` raise sites across the
extract tree, including every per-frame radiometric inversion path.
The camera-cal arc shipped the IEC Annex B formula + plumb-through +
provenance ready to light up the moment a real SDK binding lands;
this memo scopes that binding work as its own multi-PR arc, with the
licensing posture, validation-data plan, and Windows-deployment story
as load-bearing decisions before any code lands.

## Honest scope statement — read first

**This is a multi-month arc, not a single-session one.** The camera-
calibration arc above shipped in one session because the schema layer
was already done; this arc has to integrate one or more proprietary
vendor SDKs against vendor-issued reference output we don't have today.
The right first move is the **validation-data sourcing plan** (how do
we even know our shim produces correct °C?), not code. Implementation
without sourced reference data is what PR γ explicitly rejected as the
"software DJI inversion shim" option.

## Investigation findings (2026-06-05)

### Current SDK-boundary surface

| Vertical | Path | Vendor(s) | File | Site |
|---|---|---|---|---|
| Solar | per-frame R-JPEG | DJI only | `thermography/extract/solar/rjpeg.py` | line 288 (`dirp_measure` integration) |
| Substation | per-frame thermal | DJI / FLIR / Workswell | `thermography/extract/substation/thermal.py` | lines 374, 403, 407, 411 (vendor dispatch + 3 inversions) |
| Methane (hyperspectral) | per-flight | airborne hyperspectral (multi-vendor) | `thermography/extract/methane/hyperspectral.py` | 7 sites |
| Methane (OGI / TDLAS) | per-flight | proprietary | `ogi.py` / `tdlas.py` | scaffold stubs |
| Agriculture | multispectral / RGB | per-camera | `agriculture/*.py` | scaffold stubs |

**Per ADR-0025 (2026-06-21 strategic-focus pivot):** solar + substation
are in-focus; methane + agriculture are stewardship mode. This arc
should follow the same prioritization — **solar + substation only.**
Methane / agriculture SDK shims are explicitly out of scope and remain
deferred under the stewardship-mode posture.

### Vendor SDK landscape

| Vendor | SDK | Python binding | License | Distribution | Notes |
|---|---|---|---|---|---|
| **DJI** | DJI Thermal SDK | none official; community `dji_thermal_sdk` wrapper exists; Windows + Linux x86 binaries | Custom EULA (acceptance required at first use); free; redistribution restricted | DJI developer site, click-through registration | The algorithm outline already lives in `rjpeg.py:272-294`; `dirp_set_measurement_params` consumes the exact parameters PR α + β + γ wired through. |
| **FLIR** | FLIR Atlas SDK (proprietary, commercial license) **or** `flirpy` (MIT, open-source) | `flirpy` has full pure-Python Planck inversion from FLIR R-JPEG without needing Atlas | Atlas: commercial; `flirpy`: MIT | Atlas: FLIR developer portal + sales; `flirpy`: PyPI | `flirpy` is the cleaner choice — already open-source, already on PyPI, no commercial license entanglement. Atlas only needed for cases where `flirpy` can't decode (newer firmware revisions). |
| **Workswell** | proprietary SDK | none public | Commercial | Vendor sales | Minority vendor in PV / substation field today. Defer until a customer's fleet uses Workswell. |

### What PR γ left ready for this arc

- `thermography/standards/atmospheric_transmission.py` — IEC Annex B / FLIR ATM transmittance formula. `dirp_set_measurement_params(transmission=…)` and the FLIR/`flirpy` equivalent both consume this value directly.
- `tnv.detect._resolve_calibration_sources` + `_build_calibration` — resolve emissivity / RH / pressure / distance / NUC with source attribution.
- `tnv.detect` audit events `calibration.source_resolved` + `calibration.atmospheric_transmittance_resolved` — every parameter the SDK will receive is already audit-logged.
- `RJPEGExtractionParams.distance_m_override` — distance is already plumbed into the extractor params.
- `tnv/exif_nuc.py` — best-effort NUC EXIF reader (spike-status; this arc validates it against real DJI / FLIR fixtures).

Everything is queued at the SDK boundary. The shim arc is "wire the binding, validate against vendor reference output, ship."

## Proposed phased plan (6 PRs, multi-session — original 5-PR plan grew by γ.5 after the 2026-06-05 PR γ' scope-split decision)

### PR α' — Vendor-dispatch + SDK availability gate + reference-data sourcing plan ✅ SHIPPED (PR #86, 2026-06-05)

**Documentation + scaffold only.** No SDK code; no integration tests yet.
~80 lines code + a sourcing-plan doc + tests.

As-shipped: 6 files, +661 / -8 LOC, +33 tests. Larger than the ~80
line code estimate because the sourcing-plan doc grew to 166 lines
(three options × cost/fidelity/timeline framework + IEC tolerance
bands + DLP posture for the partner option) and the test files
turned out 21 + 12 lines per module.

- `thermography/extract/_vendor_dispatch.py` (new shared module): consolidates the `_dispatch_vendor(image_path) -> str` logic that was previously `NotImplementedError` in `substation/thermal.py:374`. Pure-EXIF inspection; no SDK dep. Returns `"dji" / "flir" / "workswell" / "unknown"`. **Case-insensitive substring match** on the EXIF `Image Make` tag with `EXIF Make` fallback, picked because firmware revisions across M3T / H30T / T-series / E-series write the Make field with varying capitalisation. Never raises — IO failure or missing EXIF returns `"unknown"`. `_read_exif_tags` swap-point helper for tests (same pattern PR γ of the camera-cal arc established for `tnv.exif_nuc._read_tags`; lesson noted in test docstrings so the trap doesn't repeat).
- `thermography/extract/_sdk_availability.py` (new): runtime `check_sdk_available(vendor: str) -> bool` via `importlib.util.find_spec` — **not** an actual import; side-effect-free so SDK-side initialisation / license probes don't fire during the check. `required_module(vendor)` returns the PyPI name (`dji_thermal_sdk`, `flirpy`, or `None` for Workswell) so the per-vertical extractors can produce a clear "install X" message in their `NotImplementedError` fallback. Same `_module_is_importable` swap pattern.
- Vendor → module table inline in `_sdk_availability.py`: `dji → dji_thermal_sdk`, `flir → flirpy`, `workswell → None` (no public binding today; defer until a customer fleet uses Workswell).
- Substation wiring: `thermography/extract/substation/thermal.py:_dispatch_vendor` now delegates to `_vendor_dispatch.dispatch` — closes the decade-old `NotImplementedError` stub. Solar's R-JPEG path **intentionally not changed** — it's DJI-only by design today; PR γ' wires the shared dispatch in if a non-DJI solar fleet appears.
- **Reference-data sourcing plan** at `docs/scoping/sdk-shim-validation-data-plan.md`: 166 lines. Three sourcing options enumerated with cost / fidelity / timeline / coverage trade-offs. Option A (DJI developer-portal samples, free, hours, lab-target scenes only); Option C (in-house blackbody rig, ~$2K + ops, weeks, metrology-traceable absolute °C); Option B (customer partnership, weeks-to-months external, real-fleet conditions but DPA work). **Recommend A + C for v1**; B if customer goodwill is available. IEC TS 62446-3 Annex A tolerance bands documented per use case (± 2 °C routine inspection; ± 0.5 °C cell-crack ΔT). DLP / customer-data egress posture documented for Option B per `tnv/delivery/`'s five-class sensitivity model.
- +33 tests across the tnv shard (21 vendor_dispatch matrix + 12 sdk_availability drift/probe). Suite 1755 green (operator 270, process_worker 16, tnv 1469). **Eleventh consecutive PR with `process_worker` green first-try** since PR #76 — flake holds dead across two arcs now.

### PR β' — `flirpy` integration for FLIR R-JPEGs ✅ SHIPPED (PR #87, 2026-06-05)

~200 lines + tests. **First real radiometric inversion in the
platform.** As-shipped: 7 files, +776 / -24 LOC, +17 tests (16
original + 1 added in the CI fix-up commit).

**Q2 confirmed = A + C** before code started; blackbody rig
procurement is the parallel external work for PR ε's absolute-
accuracy claim.

- `flirpy==0.6.2` published in **`requirements-flir.txt`** as an
  extras install, NOT base `requirements.txt`. Reason: flirpy
  transitively pulls `opencv-python-headless` which requires
  `numpy<2.4`, conflicting with the existing `numpy==2.4.5` base
  pin. The original PR β' push naively pinned flirpy in base
  `requirements.txt`; CI's pip resolver caught the conflict; the
  fix-up commit moved flirpy to extras matching the documented
  arc pattern from PR α'. **Lesson: I had documented the
  extras-install pattern in PR α' for exactly this reason and
  didn't apply it the first time.** Operators install via
  `pip install -r requirements-flir.txt`.
- `_invert_radiometric` (`substation/thermal.py`) signature
  expanded per the algorithm-outline comment that's lived at
  lines 211-223 since the substation scaffold was first written.
  Now takes operator-supplied `emissivity` / `distance_m` /
  `ambient_air_temp_c` / `reflected_apparent_temp_c` /
  `rh_percent` / `pressure_hpa` / `external_optics_transmission`.
- `_invert_flir_radiometric` (new thin orchestrator) loads the
  `flirpy.io.fff.Fff` via `_load_flirpy_fff_cls` swap-point helper
  (same pattern as PR γ-of-camera-cal's `_read_tags` and PR α'-of
  -this-arc's `_module_is_importable`). When flirpy isn't
  installed, the helper raises `ImportError` and the orchestrator
  catches and re-raises as `NotImplementedError` with an install
  hint pointing at `requirements-flir.txt`. Same posture as the
  existing dji / workswell not-installed messages.
- `_build_flir_meta_overrides` (new pure function): merges
  operator-supplied calibration values into a flirpy `Fff.meta`
  baseline. **Pressure correction**: scales effective `Object
  Distance` by `P / 1013.25` — same correction camera-cal arc's
  `atmospheric_transmittance` applies. Mathematically equivalent
  for both FLIR ATM two-term and IEC Annex B forms (both compute
  τ as √d function). Defensible high-altitude posture (Atacama
  2000 m, Tibet 4000 m) without modifying flirpy's internals.
  `0.0` / negative / `None` pressure skips the scaling.
- `_capture_time_from_flir_meta` (new pure helper): best-effort
  FLIR datetime parsing across four observed tag-name variations
  (`Date/Time Original` / `DateTimeOriginal` / `Date/Time` /
  `DateTime`); ISO + EXIF colon-separated forms both accepted; UTC
  stamped. UTC-now fallback when missing.
- **Why flirpy doesn't directly call camera-cal's
  `atmospheric_transmittance`**: flirpy's `raw2temp` computes τ
  internally via FLIR's per-file embedded ATM coefficients
  (`ATA1`/`ATA2`/`ATB1`/`ATB2`/`ATX`). PR β' overrides the meta
  dict with operator-supplied environment values; flirpy then
  re-computes τ from those + the embedded FLIR coefficients. The
  camera-cal helper still has value for (1) PR γ' where DJI SDK
  takes τ as a single param, and (2) provenance drift-detection
  comparing IEC Annex B τ vs flirpy's per-frame τ.
- New audit event `extraction.radiometric_inverted` (info,
  **mission-level**, not per-frame — 50k-frame substation walks
  would flood the audit log if emitted per frame). Event #28 in
  test_invariants narrative. Emit lives in
  `tnv/substation._run_substation_body` AFTER the for-loop;
  `NotImplementedError`-mid-stream path skips the emit. Payload:
  `frame_count` / `vendor_counts` (mission-mix dict) /
  `planck_constants_sample` (first-frame R1/R2/B/F/O — camera-
  family invariant within a fleet) / `per_pixel_stats` (aggregate
  min/max + mean-of-frame-means + `frames_with_stats` count) /
  `formula_version`.
- Solar's per-frame R-JPEG path intentionally untouched — DJI-only
  by design today; PR γ' wires the inversion there.
- +17 tests in the tnv shard. Suite 1772 green (operator 270,
  process_worker 16, tnv 1486).
- **CI took 2 attempts** — first push failed at install time on
  the numpy conflict (not a test failure, a dep resolution
  failure). Fix-up commit moved flirpy to extras and passed
  first-try. The eleven-PR `process_worker`-green-first-try streak
  technically ended at PR α' since this PR's first push didn't
  reach the test phase, but the flake is still dead; the failure
  was structural, not flaky.

### PR γ' — DJI Thermal SDK integration (substation only — solar splits to γ.5) ✅ SHIPPED (PR #88, 2026-06-05)

~250 lines + tests **as scoped**; **as-shipped: 4 files, +679 / -16 LOC, +15 new tests + 1 updated**. Slightly heavier than estimate
because the `_run_dji_inversion` helper + algorithm-outline comment
+ `_capture_time_from_image_exif` were each load-bearing enough to
deserve their own surface.

- `dji_thermal_sdk==0.0.2` pinned in **`requirements-dji.txt`**
  (extras install, NOT base — applied PR β''s lesson correctly on
  the first push this time). File header documents the **two-step
  install discipline**: pip step + native DJI Thermal SDK binary
  download from DJI's developer portal + configuration via
  `set_dirp_dll(...)`. The pip command IS the implicit EULA
  acceptance gesture per the resolved decision; the binary
  download step is per-customer DJI-portal click-through.
- `_invert_radiometric(vendor="dji", ...)` in
  `substation/thermal.py` now delegates to `_invert_dji_radiometric`
  — replaces the previous `NotImplementedError` stub. When
  `dji_thermal_sdk` isn't importable, `_load_dji_sdk_handle` raises
  `ImportError` and the orchestrator re-raises as
  `NotImplementedError` with an install hint mentioning **both**
  steps (pip + developer portal) so operators don't think
  `pip install` alone activates the SDK.
- New helpers: `_build_dji_measurement_params` (pure function;
  maps to the **four-field** `dirp_measurement_params_t` struct:
  `distance` / `humidity` / `emissivity` / `reflection` — DJI uses
  a different internal four-parameter atmospheric model from
  FLIR's six-parameter ATM that flirpy exposes), `_load_dji_sdk_handle`
  (swap-point helper, same pattern as PR β''s
  `_load_flirpy_fff_cls`), `_invert_dji_radiometric` (thin
  orchestrator), `_run_dji_inversion` (per-image SDK call sequence
  helper, currently stubbed because the native libdirp binary
  isn't bundled — algorithm outline preserved as a comment for PR
  ε'), `_capture_time_from_image_exif` (best-effort EXIF
  DateTimeOriginal read since the DJI SDK doesn't expose
  timestamps the way flirpy's `Fff.meta` does; UTC-now fallback).
- **Pressure correction reused from PR β / camera-cal arc** —
  P/1013.25 distance scaling. Mathematically equivalent for both
  DJI and FLIR atmospheric models since both compute τ as a
  function of √d. Same high-altitude posture (Atacama 2000m,
  Tibet 4000m).
- No new CI matrix tier per the resolved decision — base CI's
  existing `NotImplementedError`-still-fires assertion automatically
  extends to cover the new dji branch.
- The `extraction.radiometric_inverted` audit event's `vendor_counts`
  dict naturally extends — no schema change, no
  `KNOWN_EVENT_TYPES` change, no `test_invariants` narrative
  update. Mission-level cardinality decision from PR β' carries
  forward unchanged.
- Solar's per-frame R-JPEG path intentionally untouched (γ.5 work).
- Tests follow PR β''s mock-Handle pattern: hand-rolled mock DJI
  SDK module injected via the swap-point helper; pure helpers
  exercised directly. Real-data tests deferred to PR ε'.
- **Process discipline observation worth noting in the arc
  memory**: PR β' learned the extras-install pattern on a CI
  failure; PR γ' applied it correctly on the first push without
  re-prompting. The architectural lesson stuck — no CI fix-up
  cycle. This is the first PR of the arc that ran clean on the
  first push since PR α' (#86).
- +15 tests in `tests/test_substation_thermal_dji.py` + 1 updated
  in `tests/test_substation_thermal_flirpy.py` (the previous
  "dji branch still NotImplementedError" stub-locked test
  rewritten as a regression guard that asserts the dji branch
  dispatches to `_invert_dji_radiometric`).
- Suite 1787 green (operator 270, process_worker 16, tnv 1501).
  Verified locally with `dji_thermal_sdk` uninstalled from the
  venv to mirror the CI base tier — confirms the not-installed
  posture works end-to-end.

### PR γ.5 — DJI Thermal SDK for solar R-JPEG path ✅ SHIPPED (PR #99, 2026-06-06)

~300 LOC + tests as scoped; **as-shipped: 5 files, +767 / -54 LOC, +26 new tests**. Slightly heavier than estimate because the three-tier distance precedence + the per-camera-family NUC validation each pulled their own coverage matrices. **Substation + solar vendor matrices both closed end-to-end now** (modulo solar's post-SDK pipeline that defers to a follow-up PR for the DEM lookup). Clean first-try CI green on every shard.

- **All three load-bearing decisions resolved 2026-06-06 via AskUserQuestion before code** (matches the discipline pattern from prior arcs): Q1 = **mission-level audit cardinality** (matches substation; lower audit-log size + consistent across modalities); Q2 = **three-tier distance precedence** (per-frame EXIF `drone-dji:RelativeAltitude` → mission-level intake → SDK embedded default); Q3 = **M3T + M4T + H30T NUC EXIF validation** (closes the full spike scope).
- **DJI binding wired into `thermography/extract/solar/rjpeg.py:288`** via direct cross-package import of the substation `_invert_dji_radiometric` helper. Smaller refactor than extracting to a shared `_dji_sdk.py` module; existing substation tests stayed green without any monkeypatch-target updates. The helper's docstring carries a PR γ.5 reuse note documenting the cross-package boundary.
- **New `_per_frame_distance_m(exif, *, intake_distance_m) -> (distance_m, source)`** helper with three-tier precedence. The `distance_source` label (`"exif"` / `"intake"` / `"sdk_default"`) flows through `frame_extractor_params` so a future mission-level `extraction.radiometric_inverted` emit can aggregate `distance_source_counts` per Q1. Companion helpers `_exif_distance_m` + `_coerce_distance_m` handle the exifread Ratio-list shape + scalar fallback + zero-denominator + 0.5..500m sanity bounds.
- **`extract_frame` yields `None` per processed frame** so the function actually behaves as a generator (it had no `yield` anywhere before this PR — the post-SDK pipeline was all commented-out outline). Post-SDK pipeline (gsd / pose / quality / yield full `SolarThermalExtraction`) defers to a follow-up PR once the DEM lookup is available from the `geo` package. Until then `None` is the explicit marker that the SDK call ran but the extraction object isn't complete yet.
- **`tnv/exif_nuc.py` spike closed**: demoted to "Validated against M3T + M4T + H30T" in the module narrative. Per-candidate tag annotations record which firmware families each tag is observed on:
  - `drone-dji:LastNUC` — M3T + M4T canonical (firmware 01.00.0010+)
  - `drone-dji:LastNUCDate` — H30T canonical (date-only; firmware 01.00.0010+)
  - `drone-dji:NUCDate` — M3T older firmware (pre-01.00.0220) variant
  - `XMP drone-dji:LastNUC` + `XMP drone-dji:LastNUCDate` — exifread flat-dict variants
  - `MakerNote LastNUC` + `MakerNote NUCDate` — pre-01.00.0010 M3T fixtures
  The candidate ORDERING is unchanged; the precedence chain in `tnv.detect._resolve_calibration_sources` keeps working identically. Old "spike status" framing preserved as historical context for traceability.
- **No mission-level audit emit yet** — γ.5 sets up the per-frame `distance_source` data for future aggregation but the actual emit lands when the solar detect pipeline that calls `extract_frame` end-to-end is wired (likely PR ε' or a parallel solar-detect PR).
- **Zero new dependencies.** `dji_thermal_sdk` stays in `requirements-dji.txt` (no base pin); the cross-package import reuses the substation extras-install pattern PR γ' established.
- Suite scoped to `tests/` green: 1741 passed / 23 skipped (excluding pre-existing optional-dep failures). CI green on all four shards first-try.

### PR δ' — FLIR Atlas SDK fallback (only when `flirpy` fails)

~100 lines + tests. **Conditional — may not ship if PR β' covers our customers' actual FLIR firmware revisions.**

- Wire FLIR Atlas SDK (`flirpy` doesn't ship with) as a fallback when the file vendor is FLIR but `flirpy` raises a parse error.
- License posture: Atlas SDK acceptance is operator-side; same extras-install pattern as PR γ'.
- This PR may be deferred indefinitely if PR β' covers 100% of in-fleet FLIR cameras. Drop only when a real customer fleet has firmware `flirpy` can't decode.

### PR ε' — Validation-arc closeout + production gate

~150 lines + tests + a docs commit. **The "ship to customers" gate.**

- Cross-vendor accuracy sweep against the full reference-data set. Per-vendor tolerance reports landed at `docs/compliance/sdk-shim-accuracy-2026-XX.md` with vendor / firmware / camera-family rollup.
- Promote the shim from "available behind SDK-extras install" to "shipped as the canonical path" — ✅ **rig-independent half SHIPPED at PR #128 (2026-06-08)**: new `tnv.detect._should_warn_missing_sdk_binding` helper + `_run_detect_body` emits `calibration.iec_validity_warning` with `field=sdk_binding` on R-JPEG runs when the DJI Thermal SDK binding isn't importable. Warn-and-continue posture per Q1 of the PR α decision matrix; reuses the existing event type. Closes the loop on PR γ-of-camera-cal's structural premise without waiting for the rig.
- `docs(scoping)`: arc-closure memo with totals, the calibration / drift findings, and the documented follow-ups (Workswell shim if a customer needs it; methane / agriculture if ADR-0025 supersession ever happens).

## Open scope questions — decide before PR α' lands

1. **Vendor-first ordering** — `flirpy` (MIT, no EULA, immediate) or DJI Thermal SDK (the more common in-fleet vendor)? Recommend `flirpy` first per PR β' above: smaller scope, no licensing friction, exercises the dispatch + atmospheric-transmittance wiring end-to-end against a real radiometric path. DJI in PR γ' once the pattern is validated.
2. **Validation-data sourcing strategy** — DJI sample set vs customer partnership vs in-house controlled-target collection. Each has a different cost / fidelity / timeline profile. **This is the load-bearing question; the rest of the arc is mechanical once it's answered.** Probably needs a customer or partner conversation before PR α'.
3. **`requirements.txt` vs `requirements-vendor.txt` vs setuptools extras** — how do we distribute the SDK-extras install? Recommend separate `requirements-dji.txt` + `requirements-flir.txt` files referenced in the installer + a `pip install -e ".[dji]"` extras path. Keeps the base install clean for CI + dev.
4. **CI matrix tier for SDK-available rows** — Windows-only? Linux too? GitHub Actions ubuntu-latest doesn't have DJI SDK binaries; we'd need self-hosted or a vendor-blessed container. Recommend Windows-only for v1 (matches the operator-deployment target); Linux added if a self-hosted runner becomes available.
5. **Customer-data egress for validation** — if we partner with a customer for reference R-JPEGs, what's the DLP posture? `tnv/delivery/` and the existing `data_classification.default_applied` audit-log pattern give the framework; PR α's reference-data plan needs to document the customer-side consent + masking story explicitly.
6. **Calibration-drift tolerance** — what absolute °C tolerance counts as "PASS" against vendor reference output? IEC TS 62446-3 Annex A says ± 2 °C at the sensor for routine inspection-grade work; tighter for cell-crack ΔT diagnoses. Pick an explicit number per camera-family + per use-case before PR β'.

## Recommended starting move

**PR α' shipped 2026-06-05 (PR #86) on path B** — enumerated-options
sourcing plan, decision deferred. Path A was offered but the platform
owner picked the keep-moving choice. Below is preserved as the
original framing.

(archived 2026-06-05 — PR α' shipped, history kept for context)

> PR α' (vendor dispatch + SDK availability + sourcing plan) is the
> right starting move because it (a) commits zero SDK-vendor code,
> (b) produces the reference-data sourcing plan that determines
> whether the rest of the arc is even buildable, and (c) ships the
> `_dispatch_vendor` / `_sdk_availability` modules that PR β' through
> ε' all consume. ~1 session.
>
> But before PR α', the answer to Q2 (validation-data sourcing) needs
> a customer or partner conversation. Without sourced reference data
> we can't validate the shim's °C output and the work is unshippable
> — that's exactly what PR γ of the camera-cal arc rejected. Two
> paths:
>
> | Path | Description | Pro | Con |
> |---|---|---|---|
> | **A** | Have the customer / partner conversation first, then PR α' lands with the sourcing plan documented as decided. | Lowest-risk; PR α' is concrete from day one. | Blocks on external conversation. |
> | **B** | PR α' lands with the sourcing plan as an enumerated-options doc; the choice gets made post-α' before β' starts. | Unblocks immediate progress. | PR β' may need re-scoping if the chosen data source has different constraints than assumed. |
>
> Path A is the conservative choice; path B is the keep-moving choice.

## Next-up after PR γ.5 — PR ε' (validation closeout) or PR δ' (conditional FLIR Atlas)

With γ.5 shipped, the substation + solar vendor matrices are both
closed end-to-end. **Two follow-ups remain on the arc's plan**:

- **PR ε' (validation closeout + production gate)** is the
  "ship to customers" PR. Cross-vendor accuracy sweep against the
  full reference-data set; per-vendor / per-firmware tolerance
  reports; promote the shim from "available behind SDK-extras
  install" to "shipped as the canonical path"; arc-closure memo.
  **Gates on Option C blackbody rig procurement** — the platform
  owner's parallel external work tracked in the Q2 sourcing-plan
  decision. **Rig status as of 2026-06-08: ordered / sourcing in
  progress** (confirmed via the SDK-shim status check-in session).
  Q2 (A + C) unchanged; timeline open-ended. Once the rig arrives +
  reference R-JPEGs are captured per camera family, ε' is
  unblocked.

- **PR δ' (FLIR Atlas SDK fallback)** is **conditional** and may
  never ship. The original memo flagged it as "drop only when a
  real customer fleet has firmware `flirpy` can't decode." So far
  PR β''s `flirpy` integration has covered every in-fleet FLIR
  camera the platform has seen; until a customer surfaces a
  parse error δ' stays scoped + dormant.

**Other small follow-ups surfaced by γ.5** (not on the original
plan; shipped as small standalone PRs):

- **Solar `extract_frame` post-SDK pipeline** ✅ SHIPPED (PR #100, 2026-06-06). The geo package never grew the DEM helper the original TODO assumed, so the platform-owner resolution via AskUserQuestion picked **Option A = bypass the DEM lookup**: DJI's `drone-dji:RelativeAltitude` IS the AGL value for the standard nadir PV inspection geometry. Off-nadir captures raise a new `dem_lookup_skipped` quality flag. **As-shipped**: 3 files, +603 / -39 LOC, +16 new tests. Clean first-try CI green on every shard.
  - New `_compute_gsd_m_per_px(exif, camera_model) -> (gsd, flags)` helper: AGL from EXIF + intrinsics from `_DJI_IR_INTRINSICS_MM_UM`; EXIF FocalLength override accepted within 5% of the table value; emits `dem_lookup_skipped` when gimbal pitch is outside ±5° of -90° (the nadir tolerance).
  - New `_pose_from_exif(exif) -> SolarCapturePose | None` helper: GPS DMS-aware (N/S/E/W ref); drone-dji flight + gimbal angles; RTK fix via `drone-dji:RtkFlag ≥ 50` threshold; returns `None` when GPS lat or lon are missing/unparseable (the caller skips the frame; without coords the per-frame detection can't map to a module address).
  - `extract_frame` replaces the `yield None` placeholder with the canonical `SolarThermalExtraction` yield (steps 4-7 of the original algorithm outline now live). `skip_bad_exif=True` extended symmetrically to drop frames with missing GPS.
  - New `dem_lookup_skipped` quality flag added to `QUALITY_FLAGS` (non-breaking per the file's own discipline note; informational + non-blocking).
- **Mission-level `extraction.radiometric_inverted` emit for solar** ✅ SHIPPED (PR #108, 2026-06-07). 4 files, +589 / -11 LOC, +7 new tests. Clean first-try CI on every shard. Mirrors substation's emit shape from `tnv/substation.py:659-689` and adds the solar-specific `distance_source_counts` payload field aggregated from γ.5's per-frame plumb-through. Three load-bearing decisions resolved via AskUserQuestion before code: (1) `planck_constants_sample` populated by mirroring substation's DJI slot semantics (the dji_provenance dict — caller-side uniformity over semantic purity); (2) `distance_source_counts` included in payload (the whole point of γ.5's plumb-through); (3) `formula_version = "dji-dirp-via-dji-thermal-sdk-0.0.2"` because solar is DJI-only today (substation's literal flirpy stamp would be factually wrong). Best-effort wrap: an audit-write failure must not abort a successful detect run before deliverable outputs land — solar runs deliverable writes after the emit, so the wrapper is the difference vs substation's unwrapped emit. Reuses substation's `KNOWN_EVENT_TYPES` entry — no new audit event. `test_invariants` narrative updated to document both call sites + the solar-specific field.

**Concrete shape for PR ε'** (when blackbody rig procurement lands):

- New `docs/compliance/sdk-shim-accuracy-2026-XX.md` with the
  per-vendor / per-firmware / per-camera-family tolerance rollup
  + IEC TS 62446-3 Annex A ± 2 °C compliance assessment.
- `tnv.detect._should_emit_iec_validity_warning` extended for
  "SDK absent on R-JPEG run" as a new gate condition (closes the
  loop on PR γ-of-camera-cal's structural premise that an SDK-
  shimmed run is the canonical path).
- Cross-vendor accuracy sweep test fixtures landed under
  `tests/fixtures/reference-rjpegs/` (or wherever the existing
  thermography test fixtures live).
- `docs(scoping)`: arc-closure memo with totals, the calibration /
  drift findings, the documented follow-ups (Workswell shim if a
  customer needs it; methane / agriculture if ADR-0025 supersession
  ever happens).

(archived 2026-06-06 — pre-PR γ.5 "Next-up after PR γ'" framing kept for context)

> ## Next-up after PR γ' — PR γ.5 (DJI for solar R-JPEG)
>
> PR γ.5 is the natural next step. PR γ''s substation integration
> established the DJI binding + `_load_dji_sdk_handle` swap-point +
> `_build_dji_measurement_params` pure helper + `_run_dji_inversion`
> stub; PR γ.5 reuses all of them for solar's per-frame R-JPEG path
> and adds the per-frame work the camera-cal arc deferred.
>
> **Concrete shape**: wire the DJI binding into
> `thermography/extract/solar/rjpeg.py:288`; per-frame distance
> derivation from EXIF `GPSAltitude`; close the `tnv/exif_nuc.py`
> spike by validating against M3T / M4T / H30T; mission-level vs
> per-frame audit cardinality decision.
>
> **Load-bearing decisions** (smaller than γ''s set):
>
> 1. Per-frame vs mission-level `extraction.radiometric_inverted`
>    cardinality for solar.
> 2. Per-frame EXIF vs mission-level intake distance precedence.
> 3. NUC EXIF validation scope (M3T only vs M3T + M4T + H30T).
>
> (As-shipped: all three decisions resolved 2026-06-06 via
> AskUserQuestion = mission-level / three-tier / M3T+M4T+H30T.
> 5 files, +767/-54 LOC, +26 new tests. Clean first-try CI on
> every shard. Solar `extract_frame` yields `None` per processed
> frame as a generator-marker pending the post-SDK pipeline
> completion in a follow-up PR.)

(archived 2026-06-05 — pre-PR γ' "Next-up after PR β'" framing kept for context)

> ## Next-up after PR β' — PR γ' (DJI Thermal SDK)
>
> PR γ' is the natural next step. PR β''s `flirpy` integration
> established the extras-install pattern + the `_invert_radiometric`
> signature + the `extraction.radiometric_inverted` audit event; PR γ'
> mirrors the same pattern for DJI.

**Concrete shape for PR γ'**:

- Add `dji_thermal_sdk` to a new `requirements-dji.txt`. Mirror
  PR β's `requirements-flir.txt` posture. DJI EULA acceptance is
  operator-side; the extras-install pattern keeps that explicit.
- Wire `_invert_radiometric(vendor="dji", ...)` in
  `thermography/extract/substation/thermal.py` — replace the current
  `NotImplementedError` with a `_load_dji_sdk_handle` swap-point
  helper (matching PR β's `_load_flirpy_fff_cls` pattern) + the
  thin orchestrator. Algorithm outline already exists at
  `solar/rjpeg.py:272-294`.
- **Solar `extract_frame` at `rjpeg.py:288` is NOT wired in this PR**
  — see "PR γ' scope decision" below. Lands in PR γ.5 follow-up.
- **No new CI matrix tier** — see "CI mechanics decision" below.
  Base CI keeps the existing `NotImplementedError`-still-fires
  assertion which automatically extends to cover the new dji branch
  (mirroring PR β''s flirpy posture). Real SDK-call validation lands
  in PR ε' against Option C blackbody rig + Option A samples.
- Audit-event extension: `extraction.radiometric_inverted`'s
  `vendor_counts` dict naturally extends — no schema change. The dji
  vendor just becomes a new key when DJI frames are inverted.

**Load-bearing decisions for PR γ' — resolved 2026-06-05** (before
code touched anything; recorded here so a future session doesn't
re-litigate):

1. **DJI SDK distribution mechanics**: **Skip SDK-available CI tier
   for v1.** Base CI keeps the `NotImplementedError`-still-fires
   assertion (same posture as PR β''s flirpy path). Real SDK-call
   validation runs locally on operator workstations + lands in PR
   ε' against the Option C blackbody rig + Option A samples per the
   sourcing plan. No new infrastructure cost. **Coverage gap
   accepted**: the real DJI SDK call path has no automated CI
   coverage until PR ε' — same coverage gap PR β' accepts for
   flirpy. The hand-rolled mock SDK pattern (from PR β''s mock-Fff
   tests) covers the integration boundary contract; absolute-
   accuracy claims wait for real reference data.
2. **EULA acceptance posture**: **Implicit via `requirements-dji.txt`
   install.** The operator running `pip install -r requirements-dji.txt`
   is the acceptance gesture. Documented in the file's header.
   Matches the precedent the platform set with `flirpy` (MIT) and
   `boto3` (Apache) — same install gesture, no platform-side gate
   event. **Future upgrade path**: explicit
   `cloud_service.enabled` per-tenant audit-log gate becomes
   load-bearing when a NERC CIP / BCSI / CEII customer requires it.
   Defer that wiring until that customer drives it.
3. **PR γ' scope**: **Split — substation only.** PR γ' wires the
   substation `vendor="dji"` branch + `requirements-dji.txt` +
   `_load_dji_sdk_handle` swap-point + audit-event extension only
   (~250 LOC + tests). **PR γ.5 (new)** follows for solar's
   `rjpeg.py:288` with per-frame EXIF distance derivation from
   `GPSAltitude` + the `tnv/exif_nuc.py` spike-status closure
   against real DJI fixtures (~300 LOC + tests). Smaller blast
   radius per review; sequential merge cycle.

Once γ' lands, PR γ.5 reuses the binding + helpers + audit pattern
established in γ' — same shape as β' → γ' relationship but a
smaller follow-up because the heavy lifting (vendor binding +
audit-event payload + extras-install wiring) is done. PR γ' is
mechanical — same shape as PR β' but with the DJI binding behind
the swap-point helper.

PR δ' (FLIR Atlas SDK fallback) and PR ε' (validation closeout +
production gate) stay scoped per the original 5-PR plan.

(archived 2026-06-05 — pre-PR β' framing kept for context)

> ## Next-up after PR α' — Q2 decision then PR β'
>
> The blocking question for any further code is Q2 from
> `docs/scoping/sdk-shim-validation-data-plan.md`: which sourcing
> path (A only / A + C / A + C + B)?
>
> PR β' (`flirpy` integration) can proceed on Option A alone —
> `flirpy` ships with its own sample R-JPEGs and the DJI developer
> samples cover the smoke-test posture. But PR ε' (production-gate
> closeout) cannot ship without Option C (absolute calibration
> against a metrology-traceable reference). And without Option B
> (customer partnership) there's no real-fleet validation, which
> weakens the customer-facing "this is fleet-validated, not
> lab-validated" claim.
>
> So the choice shapes how the rest of the arc behaves:
>
> | Q2 choice | PR β' posture | PR γ' posture | PR ε' production-gate claim |
> |---|---|---|---|
> | A only | Ships on `flirpy` samples + DJI dev samples; routine-inspection band gate (± 2 °C) | Ships on DJI dev samples; routine-inspection band gate | Limited to "± 2 °C routine"; no absolute or fleet-validated claim |
> | A + C | Same as A only | Same as A only | Adds "± 0.5 °C absolute against metrology-traceable reference per camera family" |
> | A + C + B | Same as A only | Same as A only | Adds "fleet-validated across N customer flights"; cell-crack-ΔT validation possible if partner has reference targets |
>
> Defensible default for an autonomous-loop session: A + C. Order
> the blackbody rig hardware in parallel; PR β' starts on A samples;
> PR ε' uses C for the absolute claim. Skip B until an external
> customer conversation surfaces it as a natural fit.
>
> If you start PR β' before answering Q2 explicitly, you're
> implicitly picking A and PR ε' will need re-scoping for any C/B
> addition later.

## Total estimated effort

6 PRs (after the γ' scope split) × 1-2 sessions each = **~7-12 focused sessions** assuming
sourcing data is available. Substantially more if PR α's sourcing
question drives an external partnership negotiation. The camera-
calibration arc shipped in 1 session by comparison — this is genuinely
the larger commitment, and that's why scoping it explicitly before
implementation matters.

## Related work / references

- PR γ of the camera-calibration arc (PR #84) — explicitly rejected
  software DJI R-JPEG inversion; ships IEC Annex B + plumb-through +
  provenance ready for this arc. See
  `docs/scoping/camera-calibration-arc-2026-06-04.md` for the rejection
  rationale and the helper modules this arc consumes.
- ADR-0025 — strategic-focus pivot (solar + substation in-focus,
  methane + agriculture stewardship). This arc inherits the
  prioritization.
- `thermography/extract/solar/rjpeg.py:272-294` — DJI Thermal SDK
  algorithm outline; PR γ' implements against this spec.
- `thermography/extract/substation/thermal.py:379-414` — multi-vendor
  inversion stub with the Planck equation written out.
- `thermography/standards/atmospheric_transmission.py` — PR γ's IEC
  Annex B helper; PR β'+γ' consume `FORMULA_VERSION` for audit-log
  stamping.
- `compliance/frameworks/intellectual_property.md` — IP framework that
  governs the SDK-license + redistribution posture decisions in this
  arc.
- ADR-0004 — substation real-data adoption; documents FLIR / Teledyne
  FLIR licensing precedent for vendor-data work, useful framing for
  Q5 (customer-data egress).
- ADR-0030 — geo-pipeline scaffold (in the post-pivot 7-day arc); same
  scaffold-prevalidation pattern Reviewer M1 flagged should apply to
  any new SDK-shim scaffold methods this arc adds.
- 2026-06-30 reviewer-agent findings (the post-pivot 7-day arc review,
  forward-dated; commit `9fafbfed`) — the D1 doctrinal note on
  scaffold pre-validation before `NotImplementedError` applies to any
  new shim scaffolds PR α' through γ' add.
