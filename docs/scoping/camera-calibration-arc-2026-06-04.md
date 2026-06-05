# Camera-calibration arc — scoping memo

**Status:** in flight. PR α + β shipped (PR #82, #83 on 2026-06-05). PR γ / δ open.
**Date:** 2026-06-04 (memo); 2026-06-05 (PR α + β shipped, scope questions resolved)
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

### PR γ — Atmospheric transmission correction

~200 lines + tests.

- For the per-frame R-JPEG path, plug `rh_percent` + `pressure_hpa` +
  `distance_to_target` into the atmospheric transmission formula
  (IEC TS 62446-3 Annex B).
- Recompute ΔT downstream.
- Ortho path largely unchanged (Terra / Pix4D bake this in).

### PR δ — Field-tablet calibration panel

~150 lines + tests.

- Pilot enters calibration values on the tablet during the flight.
- New section in `terranova_operator/field_tablet/static/index.html`.
- Wired through `/api/intake-submit` — the server's `IntakeSubmissionPayload`
  gets the new fields.
- Office-side `IntakeDraft` reflects what the pilot typed.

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

## Next-up after PR β

PR γ is the natural next step — the biggest of the four PRs and the one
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
- `tnv/detect.py` — `_build_calibration` / `_resolve_calibration_sources`
  / `_should_emit_iec_validity_warning` / `_load_iec_thresholds` (PR β)
- `terranova_operator/services/intake_draft.py` — `IntakeDraft` dataclass
  with PR α's 7 calibration fields
- `terranova_operator/screens/intake_panels/acquisition.py` — UI surface
  with PR α's Calibration card
- `config/iec_thresholds.toml` — `emissivity_pv_glass = 0.88` (the
  default detect.py now reads directly, post PR β)
- PR #79 — `review_state` field add with backward-compat `from_dict` default;
  same pattern this arc should follow for emissivity
- Memory: `terranova-inspection-platform.md` — PR ledger through PR #81
