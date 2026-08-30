# Make every flight check its own GSD against the module it flew

**Status:** ✅ **SHIPPED** 2026-08-30.
**Date:** 2026-08-30
**Domain:** `tnv/lattice_check.py`,
`ml/inference/solar/thermal/module_crops.py::measure_row_periods`,
`ml/inference/solar/thermal/detect.py` (`lattice_sink`),
`tnv/detect.py` (`_summarize_lattice`, `summary["lattice_check"]`)
**Owner decisions 2026-08-30:** warn and record, never auto-apply; statistical
rather than a fixed threshold.

## Why

A ~11% GSD error survived six weeks and made `module_width_m` 12.8% wrong.
Nothing caught it because **nothing ever compared a computed length against a
known one.** Once a site names its module
([`module-catalogue-2026-08-30.md`](module-catalogue-2026-08-30.md)), the module
lattice is a ruler in every frame: the along-row pitch is a fact about the
hardware, so measuring it and dividing by what the datasheet predicts audits the
GSD on every flight, for free.

## What it does, and refuses to do

It **warns and records**. It never blocks and it never writes
`gsd_calibration`, because:

* a disagreement means EITHER a wrong module OR a wrong altitude, and it cannot
  tell which;
* ⭐ a check that writes the calibration it validates **can never disagree
  again** — it would absorb any error and report success forever.

`None` means *no verdict*, never *agrees*. A run with under 30 usable rows has
no claim to make, and rendering that as a pass is the platform's signature
defect.

## Measured on all seven real flights

    flight  sortie      n   factor      z    verdict
    087a    08-11     208   1.1227   23.1    WARN
    087b    08-11      96   1.1141   11.4    WARN
    087c    08-11     132   1.1187   39.2    WARN
    005     08-13     180   1.0249   27.6    quiet
    008     08-13      94   1.0078    2.7    quiet
    007     08-13      45   1.0736   34.9    WARN
    ladder  08-13     304   1.0374   13.9    quiet

The sortie that was ~11% out is caught on all three of its flights; the sortie
that was ~2–3% out stays quiet. **007 warns at 7.4%** and that is correct — it
is a genuine outlier among its own sortie-mates (1.008–1.037).

On a 12% disagreement it suggests `gsd_calibration` **0.892**, against the
**0.894** derived by hand from the module lattice. Independent agreement.

⚠️ The constants were **chosen first** — 3σ is conventional; the 5% floor
clears the estimator's own offset plus the observed good-sortie spread with
margin — and the table is what they then did. Validation, not the fitting
procedure. Seven flights on one site cannot price how they travel.

## ⚠️ Which gate actually binds, and where I was wrong

The floor and `z` do **different** jobs and they are not equal partners.

Over 100+ rows the bootstrap SE of a median is tiny, so `z` clears 3 for almost
any real flight (2.7 to 39 across the seven). **The effect-size floor is what
separates the sorties.**

🔑 I wrote a test asserting `z` would suppress a noisy 17% discrepancy. **It
failed:** at 355 rows even a scatter of 0.9 gives z = 4.1. `z`'s real envelope
is a *modest* discrepancy the rows disagree about on a *smallish* sample — a
median that lands above the floor by luck. On a large tight sample `MIN_ROWS`
does more of the thin-data work than `z` does. Both the test and the docstring
now say that rather than what I assumed.

## ⛔ The estimator's ~1.4% offset — three refuted mechanisms

`estimate_row_period_px` reads **~1.4% below** two independent methods on the
same frames (37.13 px vs 37.63 Fourier-band and 37.79 prominence peak-finding,
which agree with each other to 0.4%).

Three mechanisms were proposed and **all three refuted by measurement**:

| hypothesis | fix tried | result |
|---|---|---|
| integer-lag quantisation | parabolic sub-pixel interpolation | 37.00 → 37.05 |
| biased autocorrelation | overlap (unbiased) normalisation | 37.05 → 37.13 |
| low-frequency row gradient | detrend before autocorrelating | 37.13 → 37.12 |

**Every edit was reverted.** Each carried a plausible mechanism in its comment,
and shipping code whose stated justification has been refuted is exactly the
pattern the fabrication audit exists to prevent.

⭐ The useful question was a different one: **is the offset constant?** It is —
−1.67% on one sortie, −1.12% on another — and the signal here is a 9-point
separation, so the floor absorbs it. **No estimator change was needed.** It is
documented so a future reader comparing this `factor` to a hand measurement is
not puzzled by a systematic 1.4%.

⛔ `estimate_row_period_px`'s **confidence** is deliberately not used as a gate:
this codebase already records that it detects low-frequency power rather than
periodicity (a plain +2 K gradient scores 0.925).

## It is actually called

⭐ The codebase already carries one estimator that *"exists, is exported, is
tested, and is called NOWHERE in production"* (`estimate_row_phase_px`). Three
tests pin the wiring — the frame detector accepts and fills `lattice_sink`, the
run passes it, and the summary carries the verdict — so this cannot quietly
become the second.

Cost is one autocorrelation per row, on a mask and an array the frame already
holds. Collection is best-effort in both layers: a diagnostic must never be able
to sink an inspection.

## Tests

19, six verified RED by mutation: thin data returning a pass, removing either
gate, counting unusable rows, accepting a scalar expectation, and inverting the
suggested calibration. Full suite **5597 passed, 1 skipped**.

## ⏭️ Open

* The verdict is in `summary["lattice_check"]` and the log. It does **not** yet
  reach the operator GUI or the deliverable.
* Sites other than block 087 declare no `module_model`, so they get no verdict —
  correctly, and silently. Worth surfacing as a nudge once a second site exists.
* The floor and z have been exercised on **one site**. Contrast polarity and
  module type both change at a new site; see `project-multi-site-generalisation`.

## Related

- [`module-catalogue-2026-08-30.md`](module-catalogue-2026-08-30.md) — what supplies the expectation.
- [`gsd-per-sortie-calibration-2026-08-30.md`](gsd-per-sortie-calibration-2026-08-30.md) — the error this exists to catch.
