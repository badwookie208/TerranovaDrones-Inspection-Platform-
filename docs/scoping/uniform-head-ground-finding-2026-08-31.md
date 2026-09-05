# The block-087 module-outage findings are instrument drift, not outages

**Status:** 🔴 **MEASURED, then CORRECTED 2026-09-01.** The conclusion holds and
is now supported by stronger evidence. **The mechanism this memo originally gave
was wrong, and so was the table it rested on.** Read the correction first.
**Date:** 2026-08-31, corrected 2026-09-01
**Domain:** `ml/inference/solar/thermal/uniform_anomaly.py`, `tnv/detect.py`
**Prompted by:** a commercial question — two customers waiting on 200 MW, and
"can I hand them a product they can rely on".

---

## ⚠️ CORRECTION 2026-09-01 — this memo measured the wrong frames

Everything in the original "PANEL excess / non-panel excess / % panel" table was
measured on **the wrong images**, because it resolved each finding's frame from
`extraction_provenance.raw_paths`.

That field was a **run-level constant**. `tnv/detect.py` set `uniform_provenance`
once, on the first frame that yielded modules, and stamped it on every uniform
detection in the run. So every finding claimed `..._0006_T.JPG` regardless of
where it actually came from. `frame_id` — a sha256 of the real source frame —
was correct all along. Two fields disagreeing, and this memo trusted the
readable one. Fixed in #767; the hotspot path was never affected.

**The real frames, by hashing:**

    DJI_20260811141933_0006_T.JPG -> cad2532b2e61   (what this memo measured)
    DJI_20260811142001_0046_T.JPG -> fdac91bf999e   = 38504be2, d16efdfc
    DJI_20260811142002_0047_T.JPG -> 1c8b90514d46   = 29bc764d

Frames 0006 and 0046 are 41 apart, ~28 s, panel medians **51.02 vs 57.76 °C** —
a different patch of array under a different sensor state.

**What changes:**

    quantity                this memo (frame 0006)    correct (0046/0047)
    box is % panel            22.9 / 13.0 / 20.9       55.6 / 60.6 / 61.2
    PANEL excess              -2.40 / -0.64 / -0.64    -1.05 / +1.64 / +1.17

⛔ **So the mechanism below — "each box is only 13–33% panel; every one of the
5–10 K of excess lives OFF-panel" — DOES NOT HOLD.** On the correct frames the
boxes are ~60% panel, and the bounding-box-engulfs-ground story does not carry
them. The panel-fraction check this memo proposed rests on the same bad numbers
and must not be built on them.

**Why the controls did not catch it.** C1 (does the mask find panels) and C2
(inject +8 K and re-measure) both pass *identically in any image*. They tested
the instrument, not the input. A control that cannot fail on the wrong frame is
not a control for frame identity. 🔑 **Testing the instrument does not test that
you pointed it at the right thing.**

---

## ✅ What survives, and why it is now stronger

The conclusion is unchanged: **these findings are not module outages.** Three
independent lines, none of which depend on the retracted table.

**1. Same-frame excess, re-measured on the correct frames through a separate
pipeline.** Raw 16-bit payload reconstructed straight from the APP3 segments
(no SDK — `libdirp` is not installed on this box), Otsu panel mask, independent
raw→°C regression against the production segmenter's own per-frame medians
(R² = 0.964, residual sd 0.43 K, over 766 frames):

    id          frame   independent   2026-08-30 adjudication   panel frac
    38504be2     0046      +1.17 K            +1.19 K             55.6%
    29bc764d     0047      -1.05 K            -1.07 K             60.6%
    d16efdfc     0046      +1.64 K            +2.25 K             61.2%

Two agree to **0.02 K**, the third to one quantisation step (0.585 K, confirmed:
107 unique values across 327,680 pixels). ⭐ The 2026-08-30 measurement was
sound. Only its acceptance threshold was wrong (see 2).

**2. The bar those findings were judged against was ~2× too high.** The
2026-08-30 note refuted the class because a 100% conversion loss "requires
+6 to +10 K". That figure assumes `h ≈ 20–30 W/m²K` — a **still-air**
coefficient — at a site that recorded 3.58 m/s wind. Correctly, from `site.toml`:

    eta_STC   = 405 W / (2.008 x 1.002 m^2) / 1000    = 0.2013
    U_Faiman  = 25.0 + 6.84 x 3.58                    = 49.49 W/m^2K
    eta @ 62.8 C (gamma -0.35%/K)                     = 0.1747
    dT        = 0.1747 x 981.6 / 49.49                = 3.47 K

**Required ΔT at block 087 is 3.5 K central, 2.56–4.50 K over the full envelope**
(G 800–1000, v 2.24–4.02, γ −0.40…−0.30 %/K, Tcell 58–66 °C). Wind dominates.
This sits right beside block 072's 3.9 K, as it should — same modules, similar
wind. The method was already correct in `uniform_anomaly.py:137`; the
adjudication script did not use it.

⇒ At the true bar, +1.17 K is ~34% of the required signal and −1.05 K is the
wrong sign entirely. An open circuit cannot be **cooler** than its neighbours.

**3. ⚠️ The delivered ΔT values exceed the ceiling — but this leg is
CONDITIONAL, not independent.** 5.66 / 5.30 / 7.53 K against a ~4.50 K ceiling
at 981 W/m² and 3.58 m/s.

⛔ **Applied evenly, this argument refutes the two faults a meter has now
confirmed are open circuits.** Block 072's electrically confirmed LBDs read
**+5.38 and +5.31 K against that block's own 3.78 K derated ceiling — 1.43×
over it.** An argument that would reject proven-real faults cannot be used to
reject suspected-false ones.

The reconciliation is almost certainly wind. `sites/permian-block072-2026-07-31/
site.toml` records `wind_avg_m_per_s = 3.1` and states in its own comment that
it came from **operator recall ("around 7 mph"), not an instrument log**. The
ceiling is inversely proportional to `U = 25.0 + 6.84*v`, so a recalled wind
speed moves it substantially. Block 087's wind was likewise measured 79 minutes
before capture and deliberately not extrapolated.

⇒ This leg is **supporting, conditional on an unmeasured input**. Legs 1 (one
finding is COLDER than its neighbours, which no open circuit produces) and 2
(the same-frame excess is a third of what is required) carry the conclusion
without it.

---

## ⭐⭐ The actual mechanism: the signal and the instrument are the same size

The per-frame panel median on this flight is a **sawtooth**: a monotonic ramp of
~+1 K/frame, then a rigid reset of 6–13 K, period ~36 frames.

    frame  panelC   scene_med_C
       35   49.85      58.93   <- reset
       41   54.89      65.37
       47   57.76      67.47   <- top of ramp  (a delivered finding's frame)
       54   50.44      61.15   <- reset
       78   49.27      61.15   <- reset

The whole-frame median moves with it, ground included. Ground does not warm 8 K
in six seconds and cool 8 K instantly — this is **FPA drift with periodic
flat-field correction, present in the raw sensor data**, not introduced by the
SDK or the segmenter.

Measured against the same ±20-frame rolling baseline the detector uses:

    drift-only pseudo-excess   sd 3.34 K   p95 +5.38 K   max +7.61 K
    frames where drift ALONE >= 3.5 K (the real signal):   29.6%
    frames where drift ALONE >= 5.3 K (a delivered dT):    10.4%

🔴 **A real outage produces 3.5 K. The instrument produces ≥3.5 K of apparent
uniform warmth on 30% of frames.** The class is not separable on this flight
against a cross-frame baseline, at any threshold. Only a same-frame comparison is
usable, and that is drift-immune by construction.

Consistent with #763's measurement on block 072: `corr(rolling excess, frame
median) = +0.907`, `corr(rolling excess, same-frame contrast) = −0.023`.

**Both delivered frames sit near the top of a ramp**, and all three boxes are
jammed against the left frame edge — which is the array edge. Findings that
appear only at the sensor's edge, on two consecutive frames, at the top of a
drift ramp, are a geometry signature, not a fault signature.

Clipping (real, but not disqualifying on its own): 3.4% / 7.2% / 14.4% of box
area off-frame; each box still retains 20k–49k panel pixels.

---

## ⚠️ Still true, and still worth acting on

* All findings carry `confidence: 0.95` — the saturation cap at
  `uniform_anomaly.py:752`. Constant; carries no information.
* All carry `thermal_thumbnail: None`. **There is no image to look at**, which is
  why none had ever been adjudicated — and why "queue them for review" is not
  yet actionable. Giving uniform findings thumbnails is the unblocking task.
* The three MACHINE-ADJUDICATED notes (2026-08-30) reached the right verdict
  through a wrong bar. They remain `unsure`, are **not** inspector verdicts, and
  must not be counted as any. Their own prescription — *"settle with a clamp
  meter at the combiner"* — has still never been done, on this or any finding.

### The bounding-box observation stands on its own

`uniform_anomaly.py:684-687` builds `pixel_polygon` as the bounding box over
scattered same-frame members, so it is the finding's **extent**, not its area.
That remains true and still inflates any area-based statistic — including the
gold-set recall: a `deadstring` polygon spans ~17.7 module boxes and the matcher
uses `min(pred, gt)` as the denominator, so any one flagged module inside it
scores a hit. A spatially blind flagger at the same 26.4% flag rate scores 92.2%
where the detector scores 92.0%.

⚠️ But at ~60% panel fill, **"the box is mostly ground" is not what is wrong with
these findings.** Do not build a panel-fraction gate on the retracted numbers.

---

## 🟢 ELECTRICAL GROUND TRUTH, 2026-09-01 — and it sharpens this memo

A clamp meter read **0 A at the combiner box on the two dead LBDs** at block
072. Those two are **open circuits verified with an instrument** — not thermal
inference, not a visual mark. First electrical ground truth this platform has
ever had.

⚠️ **n = 2, not 4.** The operator marked four faults on 2026-07-30 — two dead
LBDs and two partial string outages. Only the two LBDs were clamped. The
partials remain thermally-inferred, and 0 A would not be the expected reading
for them anyway; a partial should draw reduced-but-nonzero current.

⚠️ **Measured at the combiner.** That establishes the circuit is open. It does
not localise the fault to particular modules, so it does not validate the
per-module extent, count or geolocation of any finding.

⭐ It makes the contrast in this memo quantitative rather than argued:

    block 072, electrically confirmed faults   same-frame excess  3.78 .. 8.47 K
    block 087, the three delivered findings    same-frame excess -1.05 .. +1.64 K
    physics, a 100% outage at 087                                    ~3.5 K

A real one, on hardware confirmed dead with a meter, reads **+5 K** at this site
(+5.38 / +5.31 / +5.39 / +8.74 K against a 2,274-module control). The block-087
findings read ±1 K. The conclusion of this memo now rests on a measured positive
class rather than only on physics and drift statistics.

⚠️ **What it does not do.** It confirms four TRUE POSITIVES. It says nothing
about how often the head fires on something that is not a fault — the
false-alarm rate remains unmeasured, because that needs the negative side and
the platform still has none. n=4, one site, one aircraft. It is not a
validation of the detector, and must not be quoted as one.

✅ **The pairing IS recorded** — in `uniform_anomaly.py:22-28` and
independently in `tests/test_uniform_anomaly.py:465`. I twice wrote that it was
not, while editing the very file that holds it:

    region 1  dead LBD        632 modules  +5.38 K   ← CONFIRMED 0 A
    region 2  dead LBD        990 modules  +5.31 K   ← CONFIRMED 0 A
    region 3  partial string   53 modules  +5.39 K
    region 4  partial string   66 modules  +8.74 K

⭐ **The anchor is +5.31 to +5.38 K** — 0.07 K apart across two independent
faults, which is itself corroborating. The geometry agrees independently: the
two LBDs span 99.6 × 37.5 m and 107.2 × 45.7 m — blocks of six to eight complete
rows, the footprint of a trunk bus. Regions 3 and 4 are 39.0 × 7.0 m and
34.1 × 7.9 m — one row each. Two-dimensional versus one-dimensional.

🔴 **+8.74 K is unclamped AND physically impossible as an open circuit.** The
zero-wind ceiling at block 072 — no cooling at all — is 6.98 K derated. Nothing
purely open-circuit reaches 8.74 K at any wind speed, so something is
*dissipating* there. That is the fire-risk end of the fault space, and it is the
one region with no meter on it.

⚠️ **The clamp has no control.** 0 A is also what an AC-mode meter on a DC
conductor returns, what a clamp around both poles returns, and what a healthy
string returns while the inverter is offline or locked out. No meter model,
mode, irradiance, conductor or healthy-string comparison is recorded. And WHICH
CONDUCTOR changes the scope by ~30×: the LBD output implies the open is in the
box, often with zero defective modules; a single string input implies one string.

## ⛔ What this does NOT overturn — and one correction

**Block 072's 4-of-4 stands.** Four operator-marked outage regions from a
ground/air recon on 2026-07-30, identified *before* any analysis, all found.

⚠️ **Correction:** this memo said block 072's "source frames are no longer on any
drive". **That is false** — they are on `G:`, 1455 / 2017 / 1307 thermal frames
for seg1 / seg2 / seg3, and the site.toml paths were repointed on 2026-09-01
(they had pointed at a dead `D:` drive letter). Block 072 **is** re-analysable
without a re-fly. The 12 seg2 anomalies of which only 3 fall inside a marked
region can now actually be looked at.

⇒ The honest position is not "the uniform head does not work". It is: **on one
block it found the outages a crew already knew about; on another, its findings
are indistinguishable from the sensor's own drift.**

## ✅ The gate, re-measured 2026-09-01 — and the "blocker" was a stale number

An earlier version of this section, and the comment on
`DEFAULT_SAME_FRAME_EXCESS_K` itself, said the gate **rejects all 11 block-072
findings (+0.3 to +2.8 K) including the four the crew confirmed**, and called
that an unresolved blocker. ⛔ **That is false.** Re-measured with the shipped
code:

    block 072, in an operator-marked region  (7)   3.78 .. 7.66 K   PASS
    block 072, NOT in a marked region        (4)   6.47 .. 8.47 K   PASS
    block 087, the three delivered artifacts (3)  -1.05 .. +1.64 K  REJECT
                                           gap:    1.64 -> 3.78 K

**The 3.0 K gate keeps 11 of 11, including 7 of 7 in the four marked regions,
and rejects 3 of 3 artifacts.**

⚠️ **But it separates block 087 from block 072 — not marked from unmarked
within block 072.** An earlier version of this table gave both block-072 rows as
`3.78 .. 8.47`; the 8.47 is an UNMARKED finding, and the unmarked group runs
*hotter* (mean 7.61 vs 5.60). So the "two-sided validation" is
artifact-vs-finding, which is what a false-positive filter should do. It is
**not** evidence that the marked regions are separable from the unmarked ones —
the 4 unmarked are simply unadjudicated, not negatives.

The +0.3 to +2.8 K figure was measured against the FIRST cut of the reference
population, which excluded only the candidate's own members. The shipped code
excludes every flagged observation, so the reference is the healthy population
and the excess is correspondingly higher. 🔑 **A threshold's justifying
measurement must be re-run when the quantity it measures changes** — this stale
number was quoted as a blocker for a full day.

### What was real, and is now fixed

The gate was **site-blind**, and that half stands. A real outage produces
`eta*G/U` with Faiman `U = 25.0 + 6.84*v`, so the signal SHRINKS as wind rises:

    eta derated       G=1012  v=3.10  ->  3.90 K   (072, gate is 77% of it)
                      G= 982  v=3.58  ->  3.47 K   (087, gate is 87% of it)
                      G= 982  v=5.00  ->  2.90 K   (gate EXCEEDS it)

Above ~5 m/s a genuine 100% outage falls under the flat constant. Block 087's
wind was measured 79 minutes before capture and deliberately not extrapolated,
so the wind at capture is unknown.

`expected_outage_excess_k()` and `same_frame_gate_for()` now derive the gate
from the site's own conditions at `SAME_FRAME_FRACTION_OF_EXPECTED = 0.77`,
anchored at block 072 as 3.0/3.90 — chosen where the confirmed positives are,
not fitted at 087. The gate is only ever **lowered**, never raised: this is a
false-positive filter, not a detection threshold. Missing inputs fall back to
the flat constant and **say so**, because an unmeasured wind is precisely when
the constant is most likely to be wrong.

## ⏭️ What would settle it

1. ⭐ **Clamp-meter DC string current at the combiner** on the strings under
   frames 0046/0047, against two adjacent healthy strings on the same combiner,
   under ≥600 W/m² (IEC TS 62446-3 §7). Open string ≈ 0 A; healthy ≈ Impp.
   Five minutes, no re-fly, binary. All three findings sit within ~16 m of each
   other — one combiner visit covers them:
   `38504be2` 32.1199699,-102.5334265 · `29bc764d` 32.1199923,-102.5333432 ·
   `d16efdfc` 32.1199622,-102.5335060
   ✅ **DONE for block 072 on 2026-09-01 — 0 A on the dead LBDs.** Still not
   done for block 087, which is what this item is about.
2. **Re-analyse block 072** now that its frames are reachable, and measure
   same-frame excess on the four confirmed regions. That is the missing positive
   half, and it directly answers the gate question above.
3. **A 30 s hover over one known-good row**, spanning ≥2 NUC cycles, on the next
   flight. That gives drift amplitude on a *static* scene and separates sensor
   drift from scene change definitively — enabling a drift correction instead of
   a gate. ⭐ `G:/tests/hover/` already holds 9 such captures; check them first.
4. **Give uniform findings thumbnails** (see above).
5. **Do not ship a uniform finding to a customer until 1 or 2 is done.**

## Related

- [`gold-set-block072-2026-08-03.md`](gold-set-block072-2026-08-03.md) — the 4/4 region result, and the 92% recall statistic this finding contextualises.
- [`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md) — 80% of block 087's adjudicated false positives are already `ground`.
- [`multi-site-generalisation-2026-07-30.md`](multi-site-generalisation-2026-07-30.md) — site-specific constants here fail open.

🔑 **The reusable halves.**

1. A detector whose output polygon is a BOUNDING BOX over scattered members will
   always look like it covers more than it detected, and every area-based
   statistic computed from it inherits that inflation.
2. ⭐⭐ **Testing the instrument does not test that you pointed it at the right
   thing.** Both controls here were rigorous, both passed, and both were blind to
   the input being the wrong image — because they pass identically in *any*
   image. When a measurement depends on selecting a record, verify the
   SELECTION with the same rigour as the measurement.
3. When two fields identify the same thing and disagree, the readable one is not
   automatically the right one. `frame_id` was a hash and was correct;
   `raw_paths` was a filename and was wrong.
