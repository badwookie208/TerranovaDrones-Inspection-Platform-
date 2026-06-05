# Camera-calibration arc — scoping memo

**Status:** ✅ COMPLETE. All four legs shipped on 2026-06-05 in a single session (PRs #82 / #83 / #84 / #85). 21 source files touched, +2225 / -69 LOC, +80 tests, suite 1722 green. Plus four `docs(scoping)` commits tracking as-shipped deltas.
**Date:** 2026-06-04 (memo); 2026-06-05 (arc complete)
**Driver:** technician role-play assessment (2026-06-04 conversation),
flagged as the biggest unaddressed gap after the 24-PR session that
closed the customer-PDF / delivery / field-tablet arcs.

## What the technician said

> Camera calibration workflow is thin. Intake captures ambient °C and
> reflected °C — good. I don't see module emissivity, distance-to-target,
> atmospheric transmittance being captured. For non-trivial diagnoses (PID,
> cell cracks via subtle ΔT) the radiometric math falls over without those.

## Investigation findings (2026-06-04)

The thermography pipeline has the calibration concepts **fully modeled at the
schema layer**:

- `thermography.extract.solar.contract.SolarCalibration` carries `emissivity`,
  `reflected_apparent_temp_c`, `sensor_calibration_id`, `calibration_date_utc`,
  `camera_model`, `nuc_last_done_utc`.
- `SolarAmbient` carries `rh_percent` and `pressure_hpa` (specifically for
  atmospheric-transmission correction on the per-frame R-JPEG path).
- `tnv.detect` reads `[detect].emissivity` from `site.toml` (defaults to 0.85).
- `config/iec_thresholds.toml` defines `emissivity_pv_glass = 0.88` with
  ASTM E1933 provenance.
- Substation already has `distance_to_target_m` plumbed through
  `thermography/extract/substation/thermal.py`.

The **gap is at the operator HMI**:

`IntakeDraft` (`terranova_operator/services/intake_draft.py`) currently
captures:
- ambient (takeoff/landing), wind (avg/gust), reflected_temp_c, irradiance_readings

`IntakeDraft` does **not** capture:
- **emissivity** — falls back to 0.85 every inspection
- **rh_percent** / **pressure_hpa** — atmospheric transmission silently skipped
- **sensor_calibration_id** / **calibration_date_utc** — no per-inspection traceability
- **nuc_last_done_utc** — non-uniformity correction state lost
- **distance_to_target** (solar) — not collected; substation parallel field exists

So the technician was right but for a more specific reason: the schema is fine;
the intake UI doesn't expose any of it. The operator can't enter the values,
so detect always defaults. The gap is at the HMI surface, not the thermography
library.

## Proposed phased plan (4 PRs, ~1–2 sessions)

### PR α — Capture calibration fields in intake schema + acquisition panel ✅ SHIPPED (PR #82, 2026-06-05)

~150 lines + tests. **No change to detect** — just captures.

- `IntakeDraft` gains: `emissivity`, `rh_percent`, `pressure_hpa`,
  `sensor_calibration_id`, `calibration_date_utc`, `nuc_last_done_utc`,
  `distance_to_target_m` (added late per Q2 decision below).
- Defaults: `emissivity=0.88` (IEC PV-glass; superseded the memo's
  `0.85` after Q5's "align defaults" sub-decision), others empty/0.
- Round-trip through draft TOML + promote to `site.toml [acquisition]`.
- `AcquisitionPanel` got a new "Calibration (camera + atmosphere)" card
  under the existing acquisition card.
- Validation: emissivity range-clamped at the spin box to `[0.80, 0.95]`;
  stale calibration date (> 2 years) drives a non-blocking warning label.
- Backward-compat: `_toml_dict_to_draft` reads missing fields as defaults
  (mirrors PR #79's `review_state` `from_dict` handling). Pre-arc draft
  TOML + `site.toml` files round-trip cleanly — covered by tests.
- **As-shipped delta from memo:** 7 fields not 6 (distance-to-target was
  promoted from PR γ scope per Q2). `_apply_draft_to_site_dict` omits
  empty string-typed calibration keys to keep `site.toml` diffs clean;
  numeric fields always write (the `0.0` sentinel is real content PR β
  reads to gate its `"default" vs "captured"` audit-log marker).
- +12 tests across the operator shard. Suite 1654 green
  (operator 263 / process_worker 16 / tnv 1375).

### PR β — Wire intake → site.toml → detect ✅ SHIPPED (PR #83, 2026-06-05)

~80 lines + tests (as-shipped: 4 files, +438 / -31, larger than estimate
because the source-attribution helper + IEC threshold loader + invariant-
test narrative entry weren't in the original line-count).

- `tnv.detect._build_calibration` precedence chain landed for four fields:
  `emissivity` / `sensor_calibration_id` / `calibration_date_utc` /
  `nuc_last_done_utc`. The chain is `[acquisition]` → `[detect]` →
  per-field final fallback (`iec_thresholds.emissivity_pv_glass = 0.88`
  / `"unknown"` / `2000-01-01` + log warning / `None`).
- **0.85 / 0.88 divergence closed.** The hard-coded `0.85` literal in
  `_build_calibration` is gone. New `_load_iec_thresholds` walks up
  from `site_dir` to find `config/iec_thresholds.toml` and reads the
  IEC PV-glass value directly. `_EMISSIVITY_HARD_FALLBACK = 0.88` is
  the last-resort safety net only (matches IEC).
- New audit event `calibration.source_resolved` (info, always) carries
  the per-field source map (`acquisition` / `detect_legacy` /
  `iec_default` / `missing`) + the resolved emissivity value.
- New audit event `calibration.iec_validity_warning` (warning,
  conditional) fires only when `emissivity_source == "iec_default"`
  AND `source_type == "rjpeg_frame"`. Ortho path never trips. The
  gate condition is a 5-line `_should_emit_iec_validity_warning`
  helper so the policy is unit-testable without mocking `run()`.
- **As-shipped delta from memo:** NUC EXIF preference deferred from
  PR β to PR γ. The DJI thermal NUC EXIF tag needs a spike that's
  better placed in PR γ's atmospheric-correction work where the
  per-frame EXIF read is happening anyway. PR β plumbs only the
  intake-entered NUC value through to `SolarCalibration.nuc_last_done_utc`.
- New `_resolve_calibration_sources` is independent from
  `_build_calibration` — keeps the latter's single-return signature
  stable so existing test imports didn't fan out beyond value updates.
- Drift guards: both new event types added to `KNOWN_EVENT_TYPES` and
  documented as events #25 / #26 in `test_audit_log_known_event_types
  _documented`'s narrative, matching the existing entries' format.
- +20 tests across the tnv shard (4 update existing `_build_calibration`
  coverage; 5 new for nuc / sensor id / acquisition date-only string;
  4 for `_resolve_calibration_sources`; 7 for the IEC validity gate
  matrix + event-type drift guard). Suite 1674 green (operator 263,
  process_worker 16, tnv 1395). Eighth consecutive PR with
  `process_worker` green first-try since PR #76's sync-start fix.

### PR γ — Atmospheric transmission correction ✅ SHIPPED (PR #84, 2026-06-05)

~200 lines + tests (as-shipped: 9 files, +1113 / -36, larger than
estimate because the formula module was new + the NUC EXIF spike
shipped alongside + helper-boundary tests + invariant-narrative
entry).

**Pre-code scope finding that reshaped the PR (Option A vs B vs C):**
the `thermography/extract/*` tree is fully scaffold stubs that raise
`NotImplementedError` at every vendor-SDK integration boundary. The
memo's original "recompute ΔT downstream" can't actually demonstrate
end-to-end on real numbers today because there's no extraction path
that returns numbers. The right shape (Option A, recommended +
selected) was to ship the IEC Annex B formula + plumb-through +
provenance as **load-bearing helpers ready for the SDK boundary**.
A software DJI R-JPEG inversion shim was considered (Option C) and
**explicitly rejected** — forbidden by `rjpeg.py:288`'s docstring and
would need its own scoping memo + sourced DJI reference data +
calibration validation before any code lands. **Decision recorded
inline so the next session doesn't re-litigate.**

- New `thermography/standards/atmospheric_transmission.py` — pure-Python
  FLIR Atmospheric Transmission Model as the operational realisation
  of IEC TS 62446-3 Annex B. Two-term LOWTRAN-derived fit. Optional
  pressure correction scales effective path length by `P / 1013.25`.
  Clamps τ to `[0, 1]` (the empirical fit can numerically overshoot
  at very short distances). `FORMULA_VERSION` constant
  (`"iec-ts-62446-3-annex-b-flir-atm-v1"`) stamps every audit event so
  a future coefficient swap can't silently drift historical records.
- New `tnv/exif_nuc.py` — best-effort DJI thermal NUC EXIF reader.
  Walks a documented priority-ordered list of candidate XMP /
  MakerNote tag names (`drone-dji:LastNUC` etc.). **Spike status**:
  no vendor-certified tag contract from DJI; real-M3T/M4T/H30T
  R-JPEG validation is a follow-up. Lazy `import exifread` lifted
  into a `_read_tags` helper so tests have a single swap-point
  (lesson learned: `patch.object` doesn't shadow late imports
  resolving through `sys.modules`; documented in test docstrings).
- `tnv.detect` wiring:
  - `_resolve_calibration_sources` and `_build_calibration` take an
    `exif_nuc_value` kwarg. Third state added: `nuc_last_done_source
    ∈ {"exif", "acquisition", "missing"}`. New `nuc_last_done_value`
    field on the source map carries the resolved datetime as ISO
    string so the source-resolved event is one-stop.
  - `_peek_exif_nuc` resolves a representative R-JPEG from the
    `frames_dir`, reads NUC EXIF, returns the value (or `None` on any
    IO failure). Mission-level representative — per-frame override
    deferred until the SDK shim lights up.
  - `_resolve_distance` walks `[acquisition].distance_to_target_m`
    with PR α's `0.0`-sentinel contract (zero treated as missing,
    since PR α's promote-merge always writes the numeric).
  - Distance is plumbed into `RJPEGExtractionParams(distance_m_override
    =…)` so the extractor has the right value when the SDK lands.
  - `_should_warn_missing_distance` (same pattern as PR β's
    `_should_emit_iec_validity_warning`) is a small pure helper —
    policy matrix testable without running the body.
- Two audit-log surfaces extended:
  - **New** `calibration.atmospheric_transmittance_resolved` (info,
    R-JPEG only — event #27). Carries `rh_percent` / `air_temp_c` /
    `pressure_hpa` / `distance_m` / `distance_source` / `transmittance` /
    `formula_version`. When required inputs are missing,
    `transmittance` + `formula_version` are emitted as `None`
    (compliance can count "skipped because input missing" runs without
    inferring from absence). Skipped on ortho path because Terra /
    Pix4D bake atmospheric correction in.
  - `calibration.iec_validity_warning` **generalises** via the `field`
    payload key — PR β fired for emissivity; PR γ extends for
    `field="distance_to_target_m"` when distance is missing on R-JPEG.
- +41 tests across the tnv shard (15 formula, 10 NUC EXIF, 12 EXIF
  precedence wiring, 5 distance resolver, 4 gate matrix, 4 peek
  dispatch, 1 drift guard). Suite 1715 green (operator 263,
  process_worker 16, tnv 1436). **Ninth consecutive PR with
  `process_worker` green first-try** since PR #76.

### PR δ — Field-tablet calibration panel ✅ SHIPPED (PR #85, 2026-06-05)

~150 lines + tests (as-shipped: 4 files, +247 / -0, close to estimate
— smallest leg of the arc, no scoping cliff).

- `IntakeSubmissionPayload` gains the seven calibration fields
  mirroring PR α's `IntakeDraft` defaults (emissivity 0.88,
  numerics 0.0 sentinel, strings empty). `DEFAULT_EMISSIVITY_PV_GLASS`
  imported from `intake_draft` so 0.88 lives in one place across
  schema + server + form + JS.
- Handler follows the existing tablet contract documented inline:
  numerics always overwrite the office-typed value (pilot
  measurement wins for RH / pressure / distance — pilot's tablet
  is authoritative for measured values); strings only overwrite
  when non-empty (pilot leaving sensor cal ID blank doesn't wipe
  the office-typed value).
- New "Calibration" card in `index.html` under "Acquisition
  conditions". HTML emissivity input clamped to `[0.80, 0.95]`
  via `min`/`max` attributes mirroring PR α's spin-box range —
  out-of-band entry impossible at the tablet layer too. Date
  inputs for the two date strings; free-text for sensor cal ID.
  Muted text reminds the pilot that submitting overwrites office
  values — confirm before sending.
- `gatherPayload` in `app.js` extended with the seven new field
  names. Emissivity uses `parseFloat(...) || 0.88` (not `|| 0`) to
  match the form default — the asymmetry vs the other numerics'
  `|| 0` fallback is documented inline so a future cleanup doesn't
  accidentally drop the IEC default.
- **PR #81's localStorage offline queue rode the new fields for
  free** — `gatherPayload`'s output IS the queue entry, so no PR δ
  changes were needed in `app.js`'s queue plumbing.
- +8 tests across the operator shard: payload round-trip, default
  emissivity, preserve-empty-strings, always-overwrite-numerics,
  HTML regression (markup present + emissivity clamped), JS
  regression (gatherPayload field names). Suite 1722 green
  (operator 270, process_worker 16, tnv 1436). **Tenth consecutive
  PR with `process_worker` green first-try** since PR #76 —
  the flake is decisively dead.

## Arc summary (post-merge, 2026-06-05)

| PR | Subject | Files | LOC | Tests added |
|---|---|---|---|---|
| #82 (α) | intake captures 7 calibration fields | 4 | +427 / -2 | +12 |
| #83 (β) | source-attributed precedence in `tnv.detect` | 4 | +438 / -31 | +20 |
| #84 (γ) | IEC Annex B transmittance + NUC EXIF spike | 9 | +1113 / -36 | +41 |
| #85 (δ) | field-tablet calibration form | 4 | +247 / -0 | +7 |
| **arc** | | **21** | **+2225 / -69** | **+80** |

Single session. All four PRs green first-try on every CI shard. Plus
four `docs(scoping)` commits on main tracking as-shipped deltas.

**Provenance chain end-to-end:** operator/pilot enters values →
`IntakeDraft` → `site.toml [acquisition]` → `tnv.detect` resolves
with source attribution → audit log records
`calibration.source_resolved` + `calibration.atmospheric_transmittance
_resolved` + (conditionally) `calibration.iec_validity_warning` per
run. Compliance can query "which fleet sites have intake-driven
calibration coverage" and "which R-JPEG runs fell back to defaults"
directly without joining against per-frame extraction records.

**Known follow-ups (none blocking; all documented in individual PR
bodies):**

- DJI thermal NUC EXIF tag (`tnv/exif_nuc.py`) needs real-M3T /
  M4T / H30T R-JPEG validation before production trust. Audit-log
  `"exif"` source name is the marker compliance uses to find frames
  where the spike fired vs. intake-supplied.
- Software DJI R-JPEG inversion shim was explicitly rejected during
  PR γ scoping; would need its own scoping memo + sourced DJI
  reference data + calibration validation. Not on the roadmap.
- Substation parallel for the distance plumb-through pattern in
  `thermography/extract/substation/thermal.py` — pick up when the
  substation arc gets touched again.
- Per-frame distance from EXIF `GPSAltitude` minus DEM lookup +
  per-frame NUC EXIF override during extraction — both depend on
  the vendor SDK shim being real first.
- `tnv/ingest.py` docstring "0.85-0.90 for PV" and `tnv/report.py`
  conditions-table literal `"0.85 - 0.90"` — display copy worth
  widening to the IEC valid band `[0.80, 0.95]` when the report
  content gets its next pass. Non-algorithmic.

## Open scope questions — decided 2026-06-05

1. **Per-flight vs per-section emissivity** — fleets with mixed AR-coated and
   non-AR modules need different emissivity per bay. Recommend single
   per-flight in v1; per-section override as a follow-up if a customer asks.
   → **Decided: per-flight only in v1.** Per-section override is a clean
   additive change later (`emissivity_overrides: dict[str, float]` keyed by
   section_id) — not designed for in PR α, will land if/when a fleet asks.
2. **Distance-to-target for solar orthos** — substation has it; solar derives
   from flight altitude × cos(gimbal pitch). Add explicitly or compute from
   telemetry?
   → **Decided: single explicit `distance_to_target_m` field uniform across
   verticals.** Field shipped in PR α (operator enters nominal AGL). Per-frame
   override from EXIF `GPSAltitude` lands in PR γ for the per-frame R-JPEG
   path; ortho path stays unchanged (Terra / Pix4D bake atmospheric effects in).
3. **NUC source** — pilot-entered (subjective; easy to forget) vs read from
   M3T EXIF metadata (cleaner but adds per-frame processing). EXIF is the
   IEC-aligned answer.
   → **Decided: both.** PR α ships pilot-entered `nuc_last_done_utc` on the
   intake. PR β prefers M3T EXIF NUC when available, falls back to the intake
   value, audit-logs the source (`exif` / `intake` / `missing`).
4. **Validation strictness** — fail submit if emissivity is missing, or
   warn-and-allow with audit-log marker? Recommend warn-and-allow (mirrors
   PR #79's `review_state` `PENDING` default — old data stays submittable).
   → **Decided: warn-and-allow.** Emissivity is spin-box-clamped to
   `[0.80, 0.95]` in PR α so out-of-band entry is impossible at the UI layer
   (no submit-time validator needed). Stale cal date (> 2 y) drives a
   non-blocking warning label on the Acquisition card itself. Submit-time
   audit-log marker (`emissivity_source: "captured" | "default"`) lands in PR β.
5. **Backward compatibility** — sites with `site.toml` written before this arc
   have no emissivity field. Read-with-default in promote-merge (same as PR
   #79's `from_dict` handling)? Recommend yes.
   → **Decided: yes.** PR α's `_toml_dict_to_draft` reads missing keys as
   defaults; backward-compat fixture test covers pre-arc draft TOML.
   **Sub-decision: emissivity default 0.88 not 0.85.** `tnv.detect`'s `0.85`
   literal stays inconsistent in PR α (out of scope); PR β reconciles by
   making `detect.py` read the IEC threshold from `iec_thresholds.toml`
   directly rather than carrying its own literal.

## Recommended starting move

Start with **PR α** alone next session. It's the schema + UI change that
unblocks the others:

- PR β (detect wiring) is mechanical once α is in.
- PR γ (atmospheric correction) is the biggest of the four and probably wants
  its own focused session.
- PR δ (field tablet) is parallel to α once the schema lands.

Total estimated effort: 1–2 sessions, depending on whether γ ships in the
same session as β.

## Arc closed (2026-06-05) — preserved next-up sections below for history

PR δ shipped + merged as PR #85. See the arc summary table above. The
next-up sections that follow are the historical record of how each
session picked up from the previous PR; keep them intact rather than
delete so future readers can see the iterative scoping in context.

## (archived) Next-up after PR γ — the final leg

PR δ (field-tablet calibration panel) is the only remaining leg and the
smallest of the four. PR γ's `calibration.atmospheric_transmittance_resolved`
event already lights up for any R-JPEG run; PR δ just lets the pilot
populate the inputs from the tablet during the flight instead of having
the office operator back-fill afterwards. Concrete shape:

- Add a "Calibration" section to `terranova_operator/field_tablet/static
  /index.html` mirroring the seven AcquisitionPanel inputs (emissivity,
  RH%, pressure, distance, sensor cal ID, sensor cal date, last NUC).
  Match the existing pilot/aircraft/irradiance/acquisition section
  styling (navy-on-white plaque, mobile-first form layout).
- Extend `terranova_operator/field_tablet/server.py`'s
  `IntakeSubmissionPayload` with the seven fields.
- Wire through `/api/intake-submit`: the server's existing
  `intake_draft.save_draft` path already accepts the IntakeDraft schema
  PR α extended, so the server-side handler just maps payload to draft.
- Office-side: no work needed — the office `IntakeDraft` already loads
  the values whether the operator typed them in the office
  AcquisitionPanel or the pilot typed them on the tablet (same draft
  TOML, same schema).
- Validation: range-clamp emissivity in the HTML input (mirror PR α's
  `[0.80, 0.95]` spin-box range). Stale-cal-date warning is a
  nice-to-have but skip for v1 to keep the form tight on a phone.
- Localstorage offline queue from PR #81 already buffers offline
  submits; the new fields ride that path for free.
- ~150 lines + tests as originally estimated. Tests follow PR #53 / #55
  / #68's pattern in `tests/operator/test_field_tablet_server.py`
  (httpx TestClient + payload-round-trip assertions).
- Single focused session; no cliff like PR γ's scoping-finding.

The DJI NUC EXIF tag spike that landed in PR γ as `tnv/exif_nuc.py`
still needs real-DJI-image validation before production trust; that's
independent of PR δ and would be its own follow-up session if a fleet
ever brings an issue.

## Archived: original "next-up after PR β" plan (PR γ shipped 2026-06-05)

PR γ was the natural next step — the biggest of the four PRs and the one
that finally lights up the radiometric math the calibration fields exist
to feed. PR β's `calibration.source_resolved` already records the inputs
γ needs; γ just consumes them. Concrete shape:

- For the per-frame R-JPEG path only, plug `[acquisition].rh_percent` +
  `[acquisition].pressure_hpa` + per-frame distance (EXIF `GPSAltitude`
  minus panel terrain altitude — or `[acquisition].distance_to_target_m`
  fallback) into the atmospheric transmission formula from IEC TS
  62446-3 Annex B. Recompute ΔT downstream.
- **DJI thermal NUC EXIF tag spike** is in scope for γ — the
  per-frame EXIF read is already happening for `GPSAltitude`, so
  consume the NUC tag at the same time. Add the EXIF-prefers-intake
  precedence to `_resolve_calibration_sources` (one extra source name
  `nuc_last_done_source: "exif"`) and extend `_should_emit_iec_validity
  _warning` if the policy generalises.
- Ortho path untouched (Terra / Pix4D bake atmospheric effects in).
- Likely ~200 lines + tests as originally estimated.
- Deserves its own focused session — heaviest math + new per-frame
  data path. Don't bundle with PR δ.

PR δ (field-tablet calibration panel) stays scoped as originally
described and is parallel to PR γ — can land in
either order once β is in.

## Related work / references

- `thermography/extract/solar/contract.py` — `SolarCalibration` schema (don't touch)
- `thermography/standards/atmospheric_transmission.py` — IEC Annex B
  / FLIR ATM formula module (PR γ); `FORMULA_VERSION` stamps every
  audit event
- `tnv/detect.py` — `_build_calibration` / `_resolve_calibration_sources`
  / `_should_emit_iec_validity_warning` / `_load_iec_thresholds` (PR β)
  / `_peek_exif_nuc` / `_resolve_distance` /
  `_should_warn_missing_distance` / `_emit_atmospheric_transmittance
  _event` (PR γ)
- `tnv/exif_nuc.py` — DJI thermal NUC EXIF tag reader (PR γ spike;
  real-image validation pending)
- `terranova_operator/services/intake_draft.py` — `IntakeDraft` dataclass
  with PR α's 7 calibration fields
- `terranova_operator/screens/intake_panels/acquisition.py` — UI surface
  with PR α's Calibration card
- `config/iec_thresholds.toml` — `emissivity_pv_glass = 0.88` (the
  default detect.py now reads directly, post PR β)
- PR #79 — `review_state` field add with backward-compat `from_dict` default;
  same pattern this arc should follow for emissivity
- Memory: `terranova-inspection-platform.md` — PR ledger through PR #81
