# `module_width_m = 1.13` was 12.8% too big, and the GSD is per-sortie

**Status:** ✅ **SHIPPED** 2026-08-30, in two PRs — the mechanism (a strict
no-op) then the values.
**Date:** 2026-08-30
**Domain:** `thermography/extract/solar/rjpeg.py::_compute_gsd_m_per_px`,
`thermography/extract/solar/contract.py`,
`ml/inference/solar/thermal/module_crops.py`, `tnv/detect.py`,
`sites/permian-block087-2026-08-11/site.toml` (gitignored, ADR-0032)
**Triggered by:** the owner measuring a module, and then photographing its
nameplate.

## The measurement that started it

Owner tape, frame-to-frame: **39 7/16" × 79" = 1001.7 × 2006.6 mm**.
Owner nameplate photo: **JinkoSolar JKM405M-72HL-V, "Dimension
2008×1002×40(mm)", 405 W** — 144 half-cells, 6 × 166 mm (M6) across, 12 rows
down. The tape agrees with the datasheet to 0.3 mm and 1.4 mm.

    site.toml / platform globals    1130 x 2280 mm
    datasheet                       1002 x 2008 mm      +12.8% / +13.5%

The **aspect ratio was nearly right** (2.0177 recorded vs 2.0032 true), so the
error was pure SCALE — the signature of a wrong GSD, not a wrong module.

## Our own data already proved it, and nobody had a ruler to notice

`#664` derives tracker tilt from `projected_width = module_length * cos(tilt)`.
Against the real 2.008 m module, the recorded projected widths give

    087a  2.125 m -> cos = 1.059     087c  2.149 m -> cos = 1.071
    087b  2.123 m -> cos = 1.058     007   2.046 m -> cos = 1.020

**Four of six flights measured a tilted module as wider than the module
physically is.** That has been sitting in `site.toml` since 2026-08-17. It
needed no new data — only one real length to check against, which is exactly
what the platform never had.

## ⭐⭐ The cause: the altitude reference, per SORTIE

Along-row module pitch measured per flight (`scripts/gsd_ladder.py`). Control
that the instrument is sound: on 087a it returns **37.63 px** where
2026-08-28's prominence peak-finding returned **37.79 px** — 0.4% apart by
unrelated maths.

    2026-08-11 sortie (THE CORPUS)      implied pitch   GSD error
      087a  n=208  22.87 m  37.63 px      1.1361 m       +11.2%
      087b  n= 96  22.87 m  37.42 px      1.1275 m       +10.3%
      087c  n=132  22.88 m  37.55 px      1.1321 m       +10.8%
    2026-08-13 sortie (SAME SPOT, ~25 m away, two days later)
      005   n=180  20.41 m  38.43 px      1.0372 m        +1.5%
      006   n=304  20.12 m  39.73 px      1.0499 m        +2.7%
      007   n= 45  21.05 m  39.08 px      1.0865 m        +6.3%
      008   n= 94  20.38 m  37.87 px      1.0199 m        -0.2%
                                   true pitch = 1.012 m

Same camera, same code, same modules. ⇒ **both hypotheses die**: wrong focal
length or pixel pitch would be a constant on every flight, and a module-plane
offset would apply to both days. `GSD = AGL * pitch_um / (focal_mm * 1000)` is
right about the camera and only as right about the altitude as the barometric
zero it was handed.

⭐⭐ **Why it survived: the three 2026-08-11 flights agree with each other to
0.9%.** That reads as replication and is not — they share a takeoff point and a
barometric zero, so they are ONE measurement made three times. Cross-flight
agreement within a sortie is not validation.

⚠️ `AbsoluteAltitude` cannot adjudicate it: takeoff elevation (`abs - rel`)
varies **4 m between consecutive same-day flights** (087a 922.07, 087b 918.06).
GPS vertical is far too noisy for a 2.3 m question.

## The gap, measured with no GSD anywhere

The calibration is `true_pitch / measured_pitch`, and the pitch is *module +
gap*. The gap was measured **dimensionlessly** (`scripts/gap_fraction.py`): in
the RGB frames, `module_period_px / cell_period_px` is a ratio of two lengths
in one image, so `pitch_mm = 166.0 * ratio`.

    087a  gap 11.8 mm      005  gap  8.0 mm
    087c  gap 10.2 mm      006  gap  1.7 mm

⚠️ **The bootstrap CIs are far too narrow** — they price sampling noise while
the real between-flight systematic is ~1% on the ratio (about 10 mm of gap). So
the honest figure is **10 +/- 6 mm**, true pitch ~1012 mm, calibration in
[0.889, 0.899]. It is nonetheless decisive against the alternative branch,
which required a **41 mm** gap: that is refuted.

⇒ **Both sorties need calibration** — 08-11 by ~11%, 08-13 by ~3%. The
barometric reference is loose in general, not on one bad flight.

## 🔴🔴 Why dims, GSD and gap had to ship in ONE commit

`derive_pitch_px` used `short_m / gsd`, i.e. the module WIDTH as a PITCH
(recorded 2026-08-28). The old width was ~13% too large, which absorbed the
gap, and the old GSD was ~11% too large — **two errors in opposite directions
that nearly cancelled.** Against the real 37.63 px lattice at 22.87 m:

    today (1.130, uncalibrated)               37.47 px    -0.43%
    HALF-FIXED (datasheet dims + calibration) 37.16 px    -1.24%   <- WORSE
    whole (dims + calibration + gap)          37.54 px    -0.25%

A half-fix un-cancels the pair, makes the grid worse, and still forces a re-key
of 1,425 adjudications. Pinned by
`test_correcting_the_dims_without_the_gap_would_make_the_grid_WORSE`.

## What survives

✅ **Everything measured in PIXELS.** The `step` error (p50 4.4%, p90 10.6%),
the phase arm's held-out +2.1 pts, the 56.2% rigid-fit ceiling, the 3,293
detected gaps, 8 modules per table, the joint-ratio test. Only the *metres*
were wrong.

✅ **`#664`'s conclusion.** Numerator and denominator were both inflated, so the
angles barely moved: **18.9 / 19.1 / 16.9°** re-derived against ~21° recorded —
still inside IEC's 0.85-0.90 perpendicular emissivity band. The 5,837
detections and 1,425 adjudications are not compromised on that axis.

## 🔴 What was wrong, and the reusable lesson

The 2026-08-28 entry claiming the RGB cell grid **confirmed** `1.13`
(6 x 182 mm M10 + 2 x 21 mm = 1134 mm) is **refuted**. The cell is 166 mm.

Two failures stacked:

1. ⭐ **A quantised value matching a catalogue entry is weak evidence when the
   catalogue has several entries in range.** The EXIF GSD was rejected because
   it implied a 198 mm cell "nobody manufactures" — correct. 182 mm was then
   accepted because it *is* manufactured, without asking which other
   manufactured sizes fit inside the error bar. 166 mm was one.
2. **The cross-check was circular.** The "independent" RGB GSD was derived as a
   ratio to the thermal GSD, so it inherited the same error.

## The design

* `[array].gsd_calibration` — per-sortie multiplier, applied at the single
  point the GSD is produced, so crop pitch, row plausibility, crop area and
  geolocation all see one number. `detect()` receives it only to stamp the grid
  identity; nothing multiplies twice (#601 was a double-application).
* `[array].module_gap_m` — the pitch is `module_width_m + this`.
* `normalised_gsd_calibration` in `contract.py`: `ml` imports `thermography`
  and never the reverse, and one validator means the factor cannot be believed
  by one caller and rejected by another. Refuses booleans — TOML `true` is a
  Python `int` and would otherwise multiply by 1.0 and read as a deliberate
  no-correction calibration.
* `crop_grid_version` gains `+gsd:` and `+gap:` components, **omitted at their
  defaults** so an undeclared site's identity is byte-identical to before and
  no adjudication goes stale for a feature not in use. "Calibrated, and it
  needed no correction" stays distinguishable from "nobody looked".

Eleven tests, each verified RED by mutation.

## ⏭️ Open

* 🔴 **Detection geolocation is unverified.** Detections carry lat/lon polygons;
  if those derive from the GSD they were ~11% over-spread on the 087 corpus
  (~1.4 m at a frame corner). The call chain has not been traced.
* The 2026-08-12/13 site directories need their own `gsd_calibration` (~3%).
* `tnv.cluster.MODULE_WIDTH_M` / `module_crops.MODULE_SHORT_M` remain the
  IRSAD-derived platform globals for a **different site**. Deliberately
  untouched.
* ⛔ **CORRECTED 2026-08-30: the "switched-off laser rangefinder" was my error.**
  This memo originally proposed enabling the M3T's LRF as the permanent fix, on
  the strength of `LRFStatus="Normal"` in the XMP. **The M3E/M3T has no laser
  rangefinder** — DJI ships LRF hardware on the M30/M30T, M300/M350 and
  Matrice 4T; the Mavic 3 Enterprise line carries a short-range infrared/vision
  sensor for obstacle avoidance (~0.3–18 m down), which is neither survey-grade
  nor usable at a 20 m mapping altitude. The LRF XMP block is written across the
  Enterprise camera line regardless of hardware: measured over 360 frames from
  three flights on two dates, `LRFStatus` is `"Normal"` on every one and
  `LRFTargetDistance`/`Lat`/`Lon`/`Alt` are exactly `0.000` on every one.
  🔑 **I read a field NAME as a hardware inventory.** "Normal" beside four
  zeroes is the not-equipped sentinel, and in any case an all-zero field was
  never evidence the hardware was there — only that it had produced nothing.
  ⏭️ Ranging remains the right permanent fix; it needs an LRF-equipped airframe,
  not a settings change. Verify in DJI Pilot 2 (does this airframe expose
  laser ranging / PinPoint?) before planning around it. And once a site records its module
  MODEL, the module lattice is a free ruler in every frame, so each flight can
  check its own GSD.

## Related

- [`crop-grid-version-stamp-2026-08-28.md`](crop-grid-version-stamp-2026-08-28.md) — the prerequisite this depends on.
- [`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) — the arc; all its pixel results stand.
- [`bypass-diode-band-2026-08-25.md`](bypass-diode-band-2026-08-25.md) — its dollar figures follow `module_w_dc`, corrected 400 -> 405.
