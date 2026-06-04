# Camera-calibration arc — scoping memo

**Status:** open. Not started.
**Date:** 2026-06-04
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

### PR α — Capture calibration fields in intake schema + acquisition panel

~150 lines + tests. **No change to detect** — just captures.

- `IntakeDraft` gains: `emissivity`, `rh_percent`, `pressure_hpa`,
  `sensor_calibration_id`, `calibration_date_utc`, `nuc_last_done_utc`.
- Defaults: `emissivity=0.85`, others empty/0.
- Round-trip through draft TOML + promote to `site.toml [acquisition]`.
- `AcquisitionPanel` gets a new "Calibration" section under the existing
  irradiance / ambient / wind rows.
- Validation: emissivity in `[0.80, 0.95]`; cal_date within 2y (warning).
- Backward-compat: read missing fields as defaults (mirrors PR #79's
  `review_state` handling).

### PR β — Wire intake → site.toml → detect

~80 lines + tests.

- `tnv.detect` prefers `[acquisition].emissivity` over `[detect].emissivity`
  over the 0.85 fallback.
- Audit log emits emissivity source: `"captured"` / `"site_toml_legacy"` / `"default"`.
- IEC validity gate: if emissivity is default AND ortho is per-frame R-JPEG,
  flag warning.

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

## Open scope questions to decide before coding

1. **Per-flight vs per-section emissivity** — fleets with mixed AR-coated and
   non-AR modules need different emissivity per bay. Recommend single
   per-flight in v1; per-section override as a follow-up if a customer asks.
2. **Distance-to-target for solar orthos** — substation has it; solar derives
   from flight altitude × cos(gimbal pitch). Add explicitly or compute from
   telemetry?
3. **NUC source** — pilot-entered (subjective; easy to forget) vs read from
   M3T EXIF metadata (cleaner but adds per-frame processing). EXIF is the
   IEC-aligned answer.
4. **Validation strictness** — fail submit if emissivity is missing, or
   warn-and-allow with audit-log marker? Recommend warn-and-allow (mirrors
   PR #79's `review_state` `PENDING` default — old data stays submittable).
5. **Backward compatibility** — sites with `site.toml` written before this arc
   have no emissivity field. Read-with-default in promote-merge (same as PR
   #79's `from_dict` handling)? Recommend yes.

## Recommended starting move

Start with **PR α** alone next session. It's the schema + UI change that
unblocks the others:

- PR β (detect wiring) is mechanical once α is in.
- PR γ (atmospheric correction) is the biggest of the four and probably wants
  its own focused session.
- PR δ (field tablet) is parallel to α once the schema lands.

Total estimated effort: 1–2 sessions, depending on whether γ ships in the
same session as β.

## Related work / references

- `thermography/extract/solar/contract.py` — existing schema (don't touch)
- `tnv/detect.py` — current calibration loading + fallback (line ~184)
- `terranova_operator/services/intake_draft.py` — `IntakeDraft` dataclass
- `terranova_operator/screens/intake_panels/acquisition.py` — UI extension point
- `config/iec_thresholds.toml` — emissivity default + provenance
- PR #79 — `review_state` field add with backward-compat `from_dict` default;
  same pattern this arc should follow for emissivity
- Memory: `terranova-inspection-platform.md` — PR ledger through PR #81
