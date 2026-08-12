# Absolute temperature stability — block 087, 2026-08-11

**Status:** FINDING, closed. No code behaviour changes; the extractor stays
`0.1.0-candidate`. What changed is the *criterion* for taking it off that pin,
and the discovery that the reason written into the code was the wrong one.

**One line:** the rjpeg extractor's absolute temperatures are worth **±3 K**,
because the camera's own scale drifts and steps by ~5 K on a scene that cannot
change — and no reflected-temperature value fixes that.

---

## What this flight was for

The extractor has been pinned at `-candidate` since 2026-08-06 with a specific
reason written at `thermography/extract/solar/rjpeg.py`: the
reflected-apparent-temperature (Trefl) input shifts every absolute °C, and
nothing had ever checked those temperatures against an independent reference.

Block 087 was the first flight able to close that. It produced:

* three nadir mapping sorties — 3,638 thermal frames at 22.9 m AGL, gimbal −90°;
* a fourth short flight, hovering, imaging a single module;
* a **Fluke 1587FC contact-probe log** on that module's backsheet — 335 readings
  over 82 s, **48.44–48.78 °C**, in full sun on a connected module.

A contact probe is the only method that counts here. An IR spot thermometer
applies the same emissivity and reflected-temperature assumptions the extractor
applies, so it would agree with the extractor while both were wrong. See
`tnv/ground_truth.py`.

## The measurement that mattered

The paired imagery let us read the same module the probe was on. Across three
frames spanning **17 seconds**:

| Frame | drone clock | module median | vs Fluke 48.61 °C | implied emissivity |
|---|---|---|---|---|
| 0044 | 18:51:38 | 48.84 °C | **+0.23 K** | 0.896 |
| 0056 | 18:51:46 | 52.99 °C | +4.38 K | **1.194** |
| 0068 | 18:51:55 | 52.60 °C | +3.99 K | **1.166** |

A module cannot change 4 K in 17 seconds, and **an emissivity above 1.0 is
physically impossible** — that is the tell that the radiance model was being
asked to absorb something that is not radiometry.

So the scene was held still and the camera watched on its own. Drone hovering
(`FlightXSpeed`/`Y`/`Z` all 0.0), gimbal fixed at −24.5°, static desert scene:

```
18:50:13   46.57 °C   ⎫
18:50:15   46.17      ⎬  drift DOWN, ~0.2 K/s
18:50:19   45.36      ⎪
18:50:21   44.95      ⎭
18:50:23   50.35      ←  +5.40 K STEP
```

Full-frame range across the two-minute hover: **44.95 – 50.37 °C — a 5.4 K
sawtooth on a scene that could not change.**

### Why this is the sensor and not the framing

At each step the **entire distribution translates rigidly**: at 18:50:23,
p05 +5.43, p50 +5.40, p95 +5.07.

Changing what a camera is pointed at changes the *shape* of its histogram.
Only a change in the camera's internal reference translates the whole thing.
That is an uncooled microbolometer closing its shutter and re-referencing
(NUC / flat-field correction) — the reason `check_nuc_age` already exists in
`quality.py`.

⚠️ **Stated as the best explanation, not a confirmed one.** Confirming it means
finding a shutter-event timestamp in the R-JPEG metadata. The *measurement* — a
5.4 K rigid sawtooth on a static scene — stands regardless of what causes it.

## What this changes

1. **The diagnosis in `rjpeg.py` was wrong.** The pin blamed Trefl. The first
   independent check found no Trefl error; it found sensor drift. Tuning Trefl
   against this would be fitting an instrument artifact.
2. **`ABSOLUTE_TEMPERATURE_UNCERTAINTY_K = 3.0`** now exists in `quality.py`
   with the measurement above, is exported from `thermography.extract.solar`,
   and is written into both `detect_summary.json`'s `scene_temperature` block
   and `scene_temperatures.json`. A retained absolute temperature prints to
   0.1 K and looks that good; it is not, and now it says so where it is read.
3. **The promotion criterion is a BAND, not agreement.** `rjpeg.py` now states
   what `-prod` requires: a contact reading taken during a **nadir** pass,
   agreement within the band evaluated **over several frames spanning a step**,
   and every surface showing an absolute °C carrying the ±band.
4. **ΔT is untouched, and that is the important part.** A rigid offset cancels
   exactly in a within-frame difference. Detection, severity and the IEC calls
   all key off ΔT, which is why they have been sound throughout on this same
   extractor — and why this pin has never blocked the product.

## Traps this flight walked into, recorded so the next one does not

* **The pairing was shot at 65.5° off-nadir, at 5 m AGL.** The mapping sorties
  are nadir at 22.9 m. Emissivity is viewing-angle dependent and 0.88 is IEC's
  *perpendicular* value, so the oblique frames carry an extra error the frames
  we actually care about do not. **Take the next contact reading during a nadir
  pass.**
* **A single frame proves nothing.** Frame 0044 agreed to +0.23 K. That was one
  draw from a 5 K sawtooth, and quoting it would have manufactured confidence in
  exactly the number under suspicion.
* **Ambient was measured 79 minutes before the first sortie and never re-taken.**
  Sortie 3 flew 3.1 h after the reading and flagged **46.53%** of frames on the
  scene-plausibility check — against a 50% blocking gate. Aged forward at the
  site's own recorded +0.94 K/h drift it falls to **8.80%**. The gate is sound;
  its reference goes stale, and a good flight came within 3.5 points of being
  refused for a bookkeeping reason.
  **Fix is operational: measure ambient at landing as well as takeoff.** With
  two measured endpoints, interpolating to a frame's capture time is honest
  arithmetic between real readings — unlike extrapolating one reading forward,
  which invents a measurement.
* **The scene-plausibility flag is a per-frame WARNING, not a run verdict.** The
  audit log shows `blocking_flags: ["scene_temps_implausible"]` frame after
  frame, which reads exactly like a refused flight. It is fraction-gated at 50%
  (`FRACTION_GATED_FLAGS`) and the loop continues past it. Read the fraction
  before concluding a run was blocked.

## Status of the two `-prod` halves

| Half | Before | After |
|---|---|---|
| scene check run against flights beyond the two it was derived from | unmet — zero such flights | ✅ **met** — block 087, 3 sorties, 4.96% / 7.25% / 46.53% against a 50% gate, none blocking |
| absolute temperatures stood behind | unmet — no reference existed | 🔴 **still unmet**, but now for a KNOWN reason with a stated tolerance and a defined test |

The remaining work is one contact reading during a nadir pass, compared over
several frames. Nothing in the code blocks it.
