# Cross-frame phase pooling — the last route to a registered crop grid

**Status:** SCOPED, **not started**, and **gated on a cheap experiment that can
kill it** (§2). Do not begin §4 until §2 has run.
**Date:** 2026-08-30
**Domain:** `ml/inference/solar/thermal/module_crops.py`,
`ml/inference/solar/thermal/frame_match.py`, `tnv/detect.py`
**Estimate:** 2–4 weeks of build, **preceded by ~1 day of measurement.**

## 1. Why this is the only route left

The crop grid places module boundaries no better than chance. Measured
2026-08-30 with corrected dimensions, every arm on the same held-out half of
each row:

    current (mask-snapped step)   9.8% within 2 px
    physical pitch (config)       9.4%
    + phase, HELD OUT             9.0%
    random shift                 10.6%     <- nominally the best

The signal is not the problem. The lattice is real (detected boundary spacing
36–37 px, stable across a prominence/distance sweep; depth 5.34 K) and a **best
rigid per-row fit reaches 63–67% within 2 px**. The gap between 10% and 65% is
the whole arc.

Every cheaper route is closed, and each was closed by measurement:

| route | verdict | why |
|---|---|---|
| fix `step` to the physical pitch | ⛔ **no-op** | 9.8 → 9.4. #741/#742 already made `derive_pitch_px` correct at source; `step` snapping to mask extent no longer dominates. |
| global/per-row phase (`estimate_row_phase_px`) | ⛔ **refuted** | −0.8 pts held out, against a recorded +2.1 that did not survive corrected dims. Per-half fundamental SNR ~2.5 ⇒ best-case phase sd 1.7–2.4 px. |
| per-row lattice fit (phase **and** period) | ⛔ **refuted** | per-row pitch scatters ±5% against a pooled 1σ of 0.4%; the SNR gate does not select recoverable rows; split-half scoring of a fitted period is circular. |
| `ROW_PERIOD_CONFIDENCE_MIN` as a gate | ⛔ **refuted** | scores 0.925 on a plain gradient — it detects low-frequency power, not periodicity. |

What is left is the one thing that adds **power** rather than re-arranging the
same underpowered estimate: **each module is seen ~25 times** at 80/80 overlap,
so pooling phase across frames should cut phase error ~5×.

## 2. 🔴 RUN THIS FIRST — the experiment that can kill the arc

**Nobody has measured what a correct grid buys.** Two to four weeks is a large
bet on an intermediate quantity, and the arc's own history is of intermediate
quantities that did not move the outcome.

**The experiment.** Take the ~150 frames that already carry adjudications.
Construct the **best rigid per-row grid by brute-force search** — the 63–67%
oracle from §1, which needs no pooling and no new code. Re-cut the crops on that
oracle grid and re-run the two RGB gates and the artifact rejector's features.
Then measure, against the existing labels:

* ground-artifact false-positive rate (today: **80% of all false positives**);
* population precision (today: **30.6%**);
* `is_ground_crop` / `is_specular_reflection` precision and recall.

**Kill criterion.** If an *oracle* grid — better than anything pooling can
deliver — does not move ground-FP rate or precision by more than the
label-noise floor, **the arc is not worth building.** The registration would be
better and the deliverable unchanged, and the effort belongs on recall instead.

⚠️ Design the comparison so it cannot flatter itself: same frames, same labels,
same feature code, and the crops re-cut rather than re-scored. And the oracle
grid is fitted to the boundaries it is then scored against — that is fine here
*because it is deliberately an upper bound*, but it must never be quoted as an
achievable number.

## 3. What the method is

Phase is a per-module property observed many times. For each module the array
sees, gather every frame that contains it, express each observation's phase in a
common frame of reference, and take a circular mean.

The blocker that used to make this impossible has opened. Raw
`cv2.phaseCorrelate` locks onto **fixed-pattern noise** — measured 5.6 px where
GPS says 101.7 — but **band-passed at σ 2–25 px it recovers**: `|image − GPS|`
median 3.2 px, 91% within 10 px. That is enough to say which frames overlap and
by roughly how much, which is all the pooling needs; the phase itself is then
measured per frame, not inherited from the registration.

## 4. Shape of the work

Four bites, each with its own measurement. **Stop at any bite whose measurement
does not clear its bar** rather than proceeding on the strength of the plan.

1. **Frame-to-frame overlap map.** Band-passed phase correlation, GPS as the
   prior and the sanity check. *Bar:* recovers GPS displacement to the measured
   median 3.2 px on a held-out set of pairs.
2. **Module identity across frames.** Which observations are the same glass.
   ⚠️ This is the hard one, and it is circular if done naively — module identity
   today comes from the very grid being fixed. Use the overlap map plus the
   detected boundary positions, never `module_id`.
   *Bar:* on frames where the same module is independently visible, identity
   agrees with the boundary-derived match on ≥90%.
3. **Pooled phase.** Circular mean over each module's observations, with a
   confidence from the concentration (Rayleigh R). *Bar:* held-out grid quality
   beats the 10.6% random baseline by more than the label-noise floor — and is
   measured on rows excluded from the pooling.
4. **Ship it, gated.** Apply only where the pooled phase is confident; leave the
   rest exactly as they are. `CROP_GRID_VERSION` bump, backfill, verdict-join
   refusal — the machinery for this already exists and is proven.

## 5. Constraints that must not be forgotten

* 🔴 **Any grid change re-keys `module_id`.** 1,425 adjudications and 1,274
  verdict stamps join through it. The version stamp and the refusing join exist
  and work; the backfill script round-trips. This is handled, not free.
* ⚠️ **The ceiling is not 100%.** 27% of ground-truth boundaries lie >4 px off
  *any* rigid lattice. Nobody has characterised that irregularity, and it caps
  every arm including this one.
* ⚠️ **Polarity is hard-coded.** `estimate_row_phase_px` assumes the inter-module
  gap is the darkest phase. True here; at a site or hour where the strip reads
  hot it returns a *confident* half-module error — worse than today's random.
  Any pooled estimator inherits this unless it checks.
* 🔴 **26% of adjudications sit in rows carrying fewer than 6 modules**, which
  every measurement on both sides has excluded. They would receive the
  correction untested.
* ⚠️ **One site, one flight, one time of day.** Contrast polarity is already
  named as the top thing to measure at site #2.

## 6. What would make this unnecessary

* **The §2 experiment comes back flat** — the grid is not what limits the
  deliverable. Most likely outcome worth planning for.
* **RTK.** Sub-metre absolute geolocation would let the grid be anchored to
  ground coordinates rather than inferred per row. It is already a blocking term
  on every run for other reasons.
* **A different crop strategy entirely** — e.g. cropping to *detected*
  boundaries rather than to a lattice at all. Not scoped here, and it sidesteps
  the phase problem rather than solving it.

## Related

- [`crop-grid-version-stamp-2026-08-28.md`](crop-grid-version-stamp-2026-08-28.md) — the refutation this memo starts from, and the label-safety machinery.
- [`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) — the arc, and seven approaches that failed.
- [`gsd-per-sortie-calibration-2026-08-30.md`](gsd-per-sortie-calibration-2026-08-30.md) — why the period half is already done.
