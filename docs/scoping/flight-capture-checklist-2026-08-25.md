# Capture checklist — Permian block 087, Tuesday 2026-08-25

**Purpose:** clear the extractor `-prod` criterion in ONE short site visit.
**Status:** planned. Every clause below is quoted from
`thermography/extract/solar/rjpeg.py`, which is the authority — if this
disagrees with it, that file wins.

## Why this document exists

Three probe pairings have already been attempted and **all three failed on a
detail, not on effort**: one on the backsheet, one that never reached thermal
equilibrium, one shot at 65.5° off-nadir. The site window on the 25th is short.
The failure mode is arriving, working hard, and coming back with data that
misses one clause — which is indistinguishable from not having gone.

## ⏰ THE CLOCK — everything hangs off this

**Solar noon: 13:50 local (CDT), sun elevation 68.5°.**

A single-axis N-S tracker follows the sun's AZIMUTH, so its tilt passes through
**~0° at solar noon** — nadir IS the module normal, which is the cheap way to
satisfy clause 1c. Tracker rotation is ~15°/hr, so:

| window | tracker tilt | verdict |
|---|---|---|
| 13:10 – 14:30 | within ~±10° | ideal |
| 12:50 – 14:50 | within ~±15° | acceptable (clause 1c calls ~21° "defensible") |
| outside that | >20° | this is what invalidated the previous pairings |

⇒ **The probe must be bonded and settling by 13:30 at the latest.** Work
backwards from there, not forwards from arrival.

## Timeline

| time | action |
|---|---|
| **~13:15** | probe bonded to FRONT GLASS, aluminium X marker placed, ambient + RH + irradiance taken |
| **13:15 – 13:35** | settling. **Do not shortcut this** — τ = 162 s, so 3τ ≈ 8 min is the floor and more is better. Two previous attempts failed here. |
| **~13:35** | launch, establish nadir hover over the marked module |
| **13:40 – 13:50** | **hover ≥ 4 min continuous** (NUC period 33 s ⇒ ~7 complete cycles) |
| **~13:52** | re-take ambient + RH at the hover, not from earlier |
| after | nameplate photos, then anything else |

## The probe

- **FRONT GLASS.** Not the backsheet. The backsheet sits in the module's own
  shade with convective coupling to ambient and read **13.3 K low** (49.44 vs
  62.76 °C) in an otherwise impeccable pairing. It is the standard place to
  measure T_mod, which is exactly why it was done and why it wasted a trip.
- **Bond with aluminium tape** and **mark the module with an aluminium X**. Both
  worked last time: the X reads ~38.9 °C (reflected sky, its ~0.04 emissivity)
  and locates the probe in the imagery to a few pixels. Keep doing this.
- **Insulate the probe's back and shield it from wind.** A bead on sunlit glass
  shades its own contact patch and equilibrates with a MIXTURE of air and glass.
- **Contact probe only** (`tnv.ground_truth.METHOD_CONTACT`). An IR gun shares
  this extractor's emissivity assumptions and proves nothing.

## The hover

- **Nadir**, over the marked module, continuous ≥4 min.
- Do not reposition mid-hover. The comparison is a mean over whole NUC cycles;
  a reposition mid-sequence breaks the cycle accounting.
- Log the start and end times against the probe log so the clocks reconcile.

## 🔑 The acceptance test is CORRELATION, not flatness

A flat probe trace can be a probe that has stopped responding. A probe that
**tracks the camera through a real change in surface temperature** is coupled.
Last attempt: camera drifted −0.163 K/min while the probe drifted +0.657 K/min,
correlation −0.284 — they did not track, so the probe was still chasing.

If the traces do not correlate, the pairing has failed regardless of how close
the numbers look.

## ⛔ GO / NO-GO — check before driving out

These are hard gates in `thermography/extract/solar/contract.py`, not
preferences. A flight that misses them produces a run the pipeline refuses.

| | threshold | source |
|---|---|---|
| Plane-of-array irradiance | **≥ 600 W/m²** | `IEC_MIN_IRRADIANCE_W_PER_M2` |
| Wind | **≤ 4 m/s** | IEC 62446-1 §10.2 |

🔴 **Wind is the one that has already cost a trip** — the 2026-08-08 flight was
scrubbed for gusts. Solar noon in late August also tends to be the windier half
of the day, so check the forecast for 13:00–14:30 specifically, not the daily
average.

If wind is marginal, the pairing hover is the part that suffers: it needs 4
continuous minutes of stable nadir position over one marked module.

## IEC measurements — required every flight

- **Irradiance** (±5%, ≥600 W/m²)
- **Ambient air temp** (±2 K) — **re-take at the hover.** The site drifts
  +0.94 K/h, and a stale ambient is what pushed sortie 3 of the 2026-08-11
  flight to a 46.53% plausibility flag.
- **Wind** (≤4 m/s)
- Emissivity + reflected temp: a typical value is acceptable, but record it.

## While you are standing there — 2 minutes, no flying

- **Photograph a module nameplate** and **the NEXTracker label.**
  The 2.278 m module width underpinning the whole tracker-tilt measurement is
  **inferred from row pitch, not read off a datasheet** — the criterion flags it
  as "one assumption deep". A datasheet settles it permanently, and it is only
  obtainable on site.

## What success looks like

Back at the desk you should be able to enter, through the intake:
temperature · module · time · instrument · **method = contact** · **surface =
front glass** — and have the recorded values compare to a ≥4-minute nadir hover
of that same module, with probe and camera traces that correlate.

That, plus the nameplate photo, closes the extractor criterion's flight-shaped
clauses in one visit.

## What this does NOT clear

The **detector** `-prod` gate. That is blocked on adjudication and a decision,
not on data — see the sub-module arc and the count-stability memo. Delivery
needs both gates; this trip clears one.
