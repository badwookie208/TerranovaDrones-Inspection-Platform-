# The probe reads 10-14 K low, three attempts running

**Status:** SCOPED. Needs an owner decision (D-PC1) before a fourth flight.
**Date:** 2026-08-25, after the third pairing attempt.
**Reads with:** [`flight-capture-checklist-2026-08-25.md`](flight-capture-checklist-2026-08-25.md),
`thermography/extract/solar/rjpeg.py` (clause 2b), `tnv/probe_pairing.py`.

## The pattern

| date | surface | probe | imaged | gap |
|---|---|---|---|---|
| 2026-08-12 (a) | backsheet | 49.44 °C | 62.76 °C | **13.3 K** |
| 2026-08-12 (b) | front glass | — | — | **10-14 K** |
| **2026-08-25** | **front glass** | **50.29 °C** | **61.35 °C** | **11.06 K** |

Three attempts, three biases in the same direction, of the same magnitude. The
2026-08-12 note already drew the conclusion: *"that the bias survived changing
the surface points at the probe, not the placement."* The third attempt confirms
it — and this time nothing else was wrong.

🔴 **The 2026-08-25 flight was otherwise clean, which is what makes this
diagnostic rather than ambiguous.** Camera clock corrected (offset −5.012 h,
self-anchoring). Module angle MEASURED for the first time: 9.9° east falling to
6.1°, retiring clause 1c. RH measured for the first time (17.3 → 19.3%, against
the impossible 0.0 that had been clamping every frame). 429 frames, 5m06s
continuous nadir hover, 6 NUC events, 5 whole cycles. Irradiance 985.2 W/m²,
wind 1.79 → 3.58 m/s, both inside the IEC gate. Front glass, as specified.

**Every clause of the criterion is now met except probe coupling.**

## The physics says the camera, not the probe

At 985 W/m² with 1.8-3.6 m/s wind, a NOCT-style estimate puts a sunlit module at
**60-65 °C**. The camera's whole-cycle mean was **61.35 °C**. The probe's 50.29 °C
is only **10 K above the 40.3 °C ambient**, which a front glass under that
irradiance cannot be.

⇒ The camera's absolute output looks *right*. It simply cannot be PROVEN right
against a reference that is itself wrong — which is the whole reason the
criterion demands coupling be established rather than assumed.

## What the gap's shape tells us

Per whole cycle: 10.54, 10.57, 13.63, 9.96, 11.10 K. **Mean 11.16 K, sd 1.28 K.**

A stable offset across every cycle is a *systematic* bias, not noise or a
mis-timed comparison. Combined with the correlation being weak
(`+0.430` over 5 cycles — see below), the picture is a sensor sitting at a
temperature between air and glass and largely staying there.

⚠️ **The correlation figure is not yet trustworthy either way.** The tool was
correlating raw traces, where the camera's variance is ~90% its own NUC
sawtooth; that gave +0.073 for what cycle means put at +0.430. Fixed
2026-08-25, and it now REFUSES to report a correlation below 8 whole cycles.
The 5-cycle flight therefore has **no coupling measurement at all**, only an
11 K gap.

## ⛔ What NOT to do

**Do not fly a fourth time with a bonded bead and expect a different number.**
Three attempts have produced the same bias. The checklist's existing advice —
insulate the back, shield from wind, bond with aluminium tape — was followed on
2026-08-25 and did not close a 11 K gap.

## Options (D-PC1 — owner decision)

**(a) Change the sensor, not the technique.** A bead thermocouple has a tiny
contact patch, shades it, and sits in moving air. A **surface RTD patch or
adhesive-backed film sensor** presents a large flat area bonded flush to the
glass, with far more conduction and far less exposure. This is the standard fix
for surface thermometry and is a consumables purchase, not a redesign.

**(b) Insulate the sensor from the AIR, not just its back.** Cover the bonded
bead with an opaque insulating patch so it cannot exchange with the air stream
or see the sky. ⚠️ This changes the surface's own energy balance under the
patch, so it measures a shaded spot rather than the sunlit glass the camera
images — arguably solving the coupling and breaking the comparison.

**(c) Stop trying to validate absolute temperature with a contact probe.**
Compare instead against a *reference surface of known emissivity and known
temperature* placed in-frame — the aluminium X marker is already half of this
idea. A high-emissivity reference patch at a measured temperature would let the
camera be checked without any contact reading of the glass at all.

**(d) Accept ΔT-only operation and drop the absolute claim.** Everything the
platform actually delivers is ΔT-based; absolute temperature is required only by
this promotion criterion. ⚠️ Re-read what that costs before choosing it — the
IEC severity bands are ΔT-based, so this may cost less than it appears.

## Recommendation

**(a) first, then (c) if it fails.** (a) is cheap, keeps the existing method, and
directly addresses the measured failure mode. (c) is the more robust answer but
needs design work and a reference of characterised emissivity.

⏭️ **Whatever is chosen, the next hover must be ~9 minutes, not 5.** Clause 2b
now needs 8 whole NUC cycles at ~62 s each before a correlation is reportable.
The 2026-08-25 flight produced 5.

## What is NOT open

The rest of the criterion. Surface, angle, clock, hover length, IEC conditions
and NUC cycle count were all satisfied or exceeded on 2026-08-25. A fourth
flight needs to fix ONE thing.
