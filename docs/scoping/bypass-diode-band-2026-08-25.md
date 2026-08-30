# The bypass-diode band, and the 42 faults priced at zero

**Status:** SCOPED. Three owner decisions (D-BD1, D-BD2, D-BD3) — they are
separable and only one of them is about the band.
**Date:** 2026-08-25.
**Reads with:** `config/iec_thresholds.toml`, `tnv/classify.py`,
`ml/inference/solar/thermal/detect.py` (`_gated_module_verdict`),
`docs/scoping/submodule-emitter-dead-path-2026-08-25.md`.

## ⛔ Correction first: changing the band does NOT fix the 42

This memo exists because **all 42 operator-confirmed `bypass_diode` faults ship
as `warm_cell_monitor` / Low / `production_derate` 0.0 / "not a work order", at
confidence 0.95.** That was reported — by me, and by the thermography review — as
a consequence of the `bypass_diode` band's 15 K floor.

**It is not.** Measured:

* All 42 carry `pattern_hint = sub_floor_single_cell` → `sub_threshold_warm_cell`
  → `warm_cell_monitor`.
* `tnv/classify.py::_classify_one` **step 1 returns on the first matching hint**.
  `in_range` modulates only the CONFIDENCE number; class, severity and derate all
  come from the hint regardless of ΔT.
* ⇒ The 42 never reach `fallback_order`, so the band they are compared against is
  irrelevant to them.

Worse, the band change is not even live: **0 of 5,837 anomalies on block 087 are
hint-less**, so `fallback_order` is unreached today.

```
hint distribution, block 087 sortie 1 (5,837 raw anomalies)
  sub_threshold_warm_cell  4286
  single_cell              1408
  multi_cell                140
  module_uniform              3
  (no hints)                  0   <- fallback_order is DEAD CODE today
```

Three separate problems were being treated as one. They are below, in order of
what they are worth.

---

## D-BD2 — why the 42 are priced at zero (the money one)

`_gated_module_verdict` (`detect.py:726`):

```python
is_sub_floor = (
    verdict.pattern_hint == "single_cell"
    and abs(verdict.delta_t_c) < SINGLE_CELL_DELTA_T_MIN_C   # 10.0
)
...
if is_sub_floor:
    return replace(verdict, pattern_hint="sub_floor_single_cell"), "monitor"
```

⚠️ **Narrower than I first claimed, and the narrowness matters.** This is gated on
`pattern_hint == "single_cell"` — it does not overwrite an arbitrary geometry
hint. The head called these modules `single_cell`, and the monitor tier then
correctly applied the IEC sub-floor rule to that claim.

So the defect is not the monitor tier. **The defect is that the head calls a
sub-string band `single_cell`, and 42 human verdicts say otherwise.** The monitor
tier is doing exactly what it was built to do (#e7db62e7, "report sub-floor warm
cells as a MONITOR tier, not silence") on an input that is wrong.

🔴 **And the class cannot escape by getting hotter.** A bypassed sub-string stops
converting, which adds η·G ≈ 128 W/m² over the band; at h ≈ 20–30 W/m²K that is
**4.3–6.4 K**. `SINGLE_CELL_DELTA_T_MIN_C` is **10.0 K**. ⇒ **a real bypass-diode
fault can never clear the single-cell floor**, so as long as the head labels it
`single_cell`, every instance of this class lands in the monitor tier at zero
derate. This is structural, not a tuning miss.

**What it is worth**, on this block alone:

```
module 405 W, 1820 kWh/kW, $0.035/kWh -> $25.80 per module-year
  42 modules @ derate 0.000 (today)         =   $0.00 /yr
  42 modules @ derate 0.333 (one substring) = $360.82 /yr
```

🔴 **CORRECTED 2026-08-27. This block said $21.15 and $295.78, and both
had the PERFORMANCE RATIO applied — which is the #601 regression, in prose.**
`tnv/production_loss.py` states it in terms: *"There is no performance-ratio term
in that chain, on purpose - the specific yield already carries it"*, and
`LossModel.performance_ratio` adds *"anything that reintroduces it into the
arithmetic is a regression - see `test_production_loss_pr_not_applied`"*. #601
was exactly this defect in the code, where it made every dollar in every
delivered report ~17% low.

The code has had a guard since. **Prose had none**, so the same error walked back
in through a memo, in the one place no test was looking. `tests/test_diode_memo_loss_figures.py`
now derives both figures from `site.toml` through the real model, so the memo
cannot drift from the arithmetic it claims to describe.

⚠️ The **0.333 derate** is the one number in this block that IS sourced:
Sitemark publishes "Single Bypassed Substring = one-third (33.33%)" and Raptor
Maps' glossary carries *Diode - "typically 1/3 of the module"*. The `delta_t_c_min`
band below still has no source; do not let the two borrow each other's authority.

Modest here, and 42 is only what one queue tier surfaced. PR-1 put the geometry
at **1.26% of 9,092 modules ≈ 115** on this block.

### Options

**(a) Give the class a geometry-derived hint that the magnitude tier cannot
overwrite.** This is what the sub-string rule was for — ⛔ **but it does not
reach these modules**: the emitter runs on the `no_detection` branch and all 42
are head-detected (`reason == "monitor"`). Making it reach them means running the
geometry check on the monitor branch too, which needs the crop-registration fix
first (see the emitter memo) or it will fire on two-module crops.

**(b) Exempt the sub-floor rule when the geometry says sub-string.** Same
dependency: something has to say "sub-string", and today nothing does.

**(c) Feed the operator's verdict back — see D-BD3.** The only option that works
with the platform as it stands today, because the verdicts already exist.

**Recommendation: (c) now, (a) once registration is fixed.** (c) is the only one
that does not wait on crop registration, and 42 confirmed verdicts are sitting
unused.

---

## D-BD3 — a human verdict cannot correct the deliverable

`load_adjudications` has exactly three consumers: the operator panel, the queue
summary, and `tnv/screening.py`. **Nothing in `tnv/analyze.py`,
`tnv/production_loss.py` or the report path reads a verdict.**

⇒ The platform can hold 42 human verdicts saying `bypass_diode` and ship a
report saying `warm_cell_monitor, $0, do not dispatch`, with no contradiction
visible anywhere. The screening product is the *only* surface where a verdict
changes what the customer sees — and it deliberately states no dollar figure.

This generalises well beyond this class: **every adjudication is currently a
training label and nothing else.** 488 confirmed findings on block 087 have no
effect on that block's deliverable.

### Options

**(a) A verdict overrides the model's class in the deliverable.** Honest — a
human looked at it. ⚠️ Needs care: verdicts are per-`detection_id`, `detection_id`
is `uuid4` and a re-run of detect mints new ones, so the join is fragile by
construction (the reason `rescore` exists instead of re-running detect).

**(b) A verdict is reported ALONGSIDE the model's class**, not instead of it —
the report gains an "inspector-confirmed" column and the loss model uses the
verdict class where one exists. Preserves the audit trail of what the model said.

**(c) Leave it.** ⚠️ Then the answer to "we confirmed 42 diode faults, why does
the report say monitor?" is "the platform has no way to tell you that", which is
not a defensible answer to a customer or to an owner.

**Recommendation: (b).** It is the smallest change that makes a verdict matter,
it keeps both numbers on the record, and it is the natural home for the
`verdict_class` field that already exists in `adjudications.json`.

⚠️ **Do it as its own PR**, not folded into a threshold change — it alters what
the deliverable and the dollar figure are computed from, which deserves its own
before/after.

---

## D-BD1 — the band itself (latent, but wrong)

`[anomaly_classes.bypass_diode] delta_t_c_min = 15.0 / max = 30.0`.

Three independent reasons it is wrong:

1. **Provenance.** `git log` on that block: **untouched since the initial
   commit**, no citation, no measurement, no audit note — while `string_outage`
   was sign-corrected against four measured faults, `single_cell_hotspot` cites
   the IEC floor, and `warm_cell_monitor` cites the block-072 gold set. It is
   `_GROUND_FOOTPRINT_FRAC` again: a hypothesis wearing a number's clothing.
2. **Physics.** η·G/h ≈ **4.3–6.4 K** at this site's measured conditions. Reaching
   15–30 K over a full sub-string's area would need 375–750 W/m² of extra
   dissipation — more than the module's entire convertible fraction. 15 K is
   reachable only by a *localised* event (a shorted diode dumping string current,
   a cell in deep reverse bias), which is a small-area feature, not a band.
3. **Internal contradiction.** `string_outage` and `module_outage` are **3.0–25.0
   K** for the *same* mechanism over a *larger* area with *less* edge conduction,
   derived from four operator-located faults at +5.31/+5.38/+5.39/+8.74 K. A
   bypassed third cannot be hotter than a fully dead module.

⛔ **What is NOT evidence, and I used it twice:** "all 42 labels sit at 4.06–9.97
K, zero in the 15–30 band". Every one of the 42 carries
`sub_floor_single_cell`, which exists only below 10 K. **The range is guaranteed
by the sampler.** It cannot refute a band.

### The blast radius, measured

`bypass_diode` is **first** in `fallback_order`, so its floor decides everything
below it:

| ΔT | today (floor 15) | floor 4.0 | |
|---|---|---|---|
| 3 K | pid, d=0.150 | pid, d=0.150 | |
| 5 K | pid, d=0.150 | **bypass_diode, d=0.333** | 2.2x |
| 7 K | pid, d=0.150 | **bypass_diode, d=0.333** | 2.2x |
| 9 K | glass_crack, d=0.050 | **bypass_diode, d=0.333** | 6.7x |
| 11 K | multi_cell, d=0.100 | **bypass_diode, d=0.333** | 3.3x |
| 14 K | multi_cell, d=0.100 | **bypass_diode, d=0.333** | 3.3x |
| ≥16 K | bypass_diode | bypass_diode | — |

⇒ Any floor below ~10 K makes `bypass_diode` **swallow `pid`, `glass_crack`,
`multi_cell_hotspot` and `junction_box` entirely** in the hint-less path.

🔑 **Latent, not live: zero hint-less anomalies exist today.** Same shape as the
unreachability already documented above `fallback_order` for `string_outage` —
harmless now, arms when trained pattern-classifier weights ship and hints start
being dropped.

### 🔴 And the statistic must move with the band

`delta_t_c` means **three different things** in one field:

| producer | `delta_t_c` is |
|---|---|
| hotspot head | peak − **crop-local** median baseline |
| `_emit_submodule_candidate` (`detect.py:307`) | `nanmax(whole crop)` − **frame** panel median |
| what the class *means* | the **bulk ΔT of the band** |

`record.py:187` documents the field as "vs a *local* panel baseline"; the emitter
puts a frame-wide median in it. Any band chosen against one of these is wrong for
the other two. **The band and the statistic have to land in the same PR.**

### Options

**(a) Set the band to 4.0–25.0, matching `string_outage`.** Same mechanism, and
the outage band is the one in this file that actually earned its numbers.
⛔ Requires moving `bypass_diode` out of the head of `fallback_order` in the same
PR, or it re-prices every hint-less finding from 5–14 K.

**(b) Set it to 10.0–30.0.** Keeps `bypass_diode` above `multi_cell`'s floor so
the ordering hazard is smaller, and matches the competitor's same-site
distribution (sub-module/diode median 20.2 K, 82% ≥ 10 K) — which is consistent
with a peak-based statistic. ⚠️ But it still excludes every fault the physics
predicts, so it fixes the provenance problem and not the class.

**(c) Leave the band and fix the ordering only** — move `bypass_diode` behind the
narrower classes so a hint-less finding is not priced as a diode fault by
default. ⚠️ Leaves an unsourced, physically impossible number in a config file
that every other entry documents.

**Recommendation: (a), with the ordering change and the `delta_t_c` definition in
the same PR.** ⚠️ But it is worth **less** than D-BD2/D-BD3 and it is currently
dead code — so do it *after* them, not before, and do not let it be mistaken for
the fix to the 42.

---

## Suggested order

1. **D-BD3(b)** — verdicts reach the deliverable. Unblocks the 42 today, needs no
   detector change, and is the piece that generalises to all 488 confirmed
   findings.
2. **D-BD2(a)** — a geometry hint the monitor tier cannot swallow. ⛔ Blocked on
   crop registration; see the emitter memo.
3. **D-BD1(a)** — the band, the `fallback_order` position and the `delta_t_c`
   definition, in one PR. Latent today; do it before pattern-classifier weights
   ship, which is when `fallback_order` comes alive.

## What is NOT open

The monitor tier itself. It is doing what it was built to do, on an input that is
wrong. Do not "fix" this by raising `SUB_FLOOR_MONITOR_MIN_DELTA_T_C` or by
narrowing the monitor class — that would suppress 4,286 findings on this block to
paper over a labelling problem in 42.
