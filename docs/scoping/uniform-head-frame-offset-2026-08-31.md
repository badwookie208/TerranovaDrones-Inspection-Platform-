# The uniform head is measuring when the frame was taken

**Status:** 🔴 **ROOT CAUSE FOUND AND VERIFIED.** No code changed. Scoped below.
**Date:** 2026-08-31
**Domain:** `ml/inference/solar/thermal/uniform_anomaly.py` (`rolling_baseline`,
`find_uniform_anomalies`), `ml/inference/solar/thermal/detect.py` (`module_sink`
at :1057), `tnv/detect.py` (frame medians at ~:1951)
**Found by:** a three-agent review of the 11 operator-adjudicated outage
findings on block 072, discovered on the external drive 2026-08-31.

## The finding

`excess_k` is not a panel-vs-panel temperature difference. It is
**absolute module temperature minus a near-constant**, so it ranks findings by
**when in the flight they were captured**.

Three independent routes agree:

    corr(excess_k, frame_module_median_c)  = +0.907   R2 = 0.823
    corr(excess_k, same-frame contrast)    = -0.023
    Spearman(excess_k, measured panel excess) = 0.082

⇒ **82% of the headline number is explained by which frame you are in.** Its
relationship to how hot the flagged modules are *relative to their healthy
neighbours in the same frame* is zero.

The implied rolling baseline is **flat at 61.0 ± 0.95 °C across all 11
findings** — three sorties, 42 minutes — while those frames' own module medians
run **62 → 74 °C**. A ±20-frame window is ±14 s at the measured 1.43 fps. It
cannot be flat to ±1 K while the thing it tracks moves 12 K.

## 🔴 The mechanism, measured directly

Two consecutive frames, 0.7 s apart, sortie `003_072b`:

    frame                            p25     p50     p75     p90
    DJI_20260731133542_0024_T.JPG   59.3    65.3    70.0    72.3
    DJI_20260731133542_0025_T.JPG   48.4    54.4    59.3    61.7
                            delta  -10.8   -10.8   -10.7   -10.6

**Every percentile drops by the same ~10.7 K.** A scene change alters the SHAPE
of a distribution; a rigid shift of the whole distribution is a radiometric
event — an uncooled-microbolometer NUC / flat-field step. Ruled out by the
review: `RelativeAltitude` constant 22.80–22.88 m, `GimbalPitch` −90.0° nadir,
`DigitalZoomRatio` 1, `LRFTargetDistance` 0.000, no SDK input changed.

⇒ The celebrated **"70-module outage"** is a frame offset that switches on at
frame 18 and off at frame 25. Module count across 7 seconds:

    6 -> 17 -> 32 -> 42 -> 52 -> 70 -> 68 -> 2 -> 2

A 26 m outage cannot exist for seven seconds. `outage_01_70modules.png`'s own
header already flagged the contradiction: *"70 modules seen in one frame | 23
from extent/pitch — THEY DISAGREE."*

## What the operator's verdicts actually say

All 11 were adjudicated (2 real / 2 not real / 7 can't tell). Against the
same-frame healthy reference the card itself prints:

* the two called **"real"** measure **+0.6 K and +1.1 K** — mid-pack;
* `#11`, headlined **13.72 K**, is **+1.1 K** against its own neighbours. It is
  the hottest FRAME, not a hot cluster, captured latest at 14:03;
* `#7`'s "hottest modules" include two that are **colder** than the reference;
* `#8` ("real") and `#5` ("suns reflection") are the **identical** value, +1.17 K.

⇒ **64% "can't tell" was the correct answer.** The inspector was asked to
confirm a 5 K anomaly on modules 0.3–0.9 K from their neighbours. No
thermographer can call that, and calling it would have been wrong.

⚠️ Both "real" calls landed on the 2nd- and 4th-smallest same-frame contrast in
the set. The card headlines the baseline-relative figure in large type and
buries the contradicting same-frame delta below it. That is anchoring, not
seeing.

## ⛔ Two claims in this repo that are WRONG, and were repeated today

**1. "A real outage should run 10–20 K."** The excess is exactly the electrical
power no longer exported: `ΔT = η·G/U`. At block 072's recorded conditions
(G = 1012 W/m², T_amb = 33.9 °C, wind 3.1 m/s, Faiman `U = 25.0 + 6.84·v`):

    wind m/s     U      healthy      open-circuit excess
      0.0      25.0     63.0 C            7.3 K
      1.0      31.8     56.8 C            5.7 K
      3.1      46.2     49.7 C            3.9 K
      4.0      52.4     47.8 C            3.5 K

⇒ **4.4–8.9 K is the physically correct band, and `DEFAULT_EXCESS_K = 4.0` is
SOUND. Do not raise it.** 10–20 K is the signature of a reverse-biased/shunted
element dissipating power from the rest of the string, not of an open circuit;
20 K would need U ≈ 9 W/m²K, impossible for an open-rack module in moving air.
The magnitude was never the problem. The reference is.

**2. "The head found 4 of 4 operator-marked regions."** None of these 11
findings falls inside any of the four ground-marked fault bboxes in
`sites/block072_fault_regions.json`. Nearest is 29 m; seven are 100–120 m away.
⚠️ The 4/4 in `uniform_anomaly.py`'s docstring may describe a different run —
**that needs re-checking before it is quoted again.** It has been quoted twice
today.

## The fix, in priority order

**1. Reference against the SAME FRAME, with the candidate excluded.**
Leave-one-cluster-out: median of that frame's module population minus the
candidate's own modules. The docstring's objection — a fault larger than the
19.3 × 15.4 m footprint lifts the median it is measured against — is answered by
the exclusion and by geometry: at 22.8 m AGL the frame holds ~3 rows and a string
outage runs along one. Any per-frame offset then cancels identically for signal
and reference.

Gate: require **same-frame excess ≥ 3.0 K AND** the existing rolling-baseline
excess ≥ 4.0 K. 3.0 K sits below the 3.9 K physical floor at recorded wind, with
margin for the ~0.5 K crop noise the reference strips show. A detection-stage
false-positive filter — it does not touch `tnv/classify.py` or
`config/iec_thresholds.toml`.

**2. A frame-level radiometric-step guard.** Nothing looks for one today:
`baseline_span_c` (`:447`, `:555`) records min/max of the baseline and **is read
by nothing** — verified. Track the per-frame module-mask median in capture order;
|Δ| between consecutive frames > 2.5 K ⇒ suspect, > 5.0 K ⇒ hard discontinuity.
**Split the rolling window there rather than smoothing across it**, and drop
those frames from baseline construction.

**3. A module-mask plausibility gate.** A frame's module median must be BELOW
that frame's p50 (panels are the cool population under desert sun) and inside
`T_amb + (0.90 − η)·G/U` for U ∈ [25, 55] — 47–63 °C on block 072. Frame 0047's
claimed 74.2 °C fails both, i.e. its mask is picking up ground. Frames failing
it emit no uniform findings and stay out of the baseline.

**4. Require persistence.** Reject any cluster whose per-frame module count
varies more than ~2x across the frames it appears in, or that vanishes between
adjacent frames. `outage_01` goes 68 → 2 in 0.7 s. Label-free, and the
frame-to-frame consistency machinery already exists.

**5. Route uniform observations through the artifact rejector.** Verified: the
glint/ground/shadow gates fire at `detect.py:752` and `:787` on
`verdict.peak_temp_c`, i.e. the hotspot crop path only; `_sink_module_observation`
(`:1057`) runs BEFORE `_gated_module_verdict` (`:1073`), and `uniform_anomaly.py`
contains **zero** mentions of reflection/specular/ground/rgb. So uniform findings
pass through NO RGB gate at all. Lower value than 1–4 but it is a real hole.
⚠️ Production `is_specular_reflection` anchors on a thermal peak within 2 °C of
the crop max; a uniform finding has no such peak, so it needs a peak-free variant
— and that would rest on **2** labelled glints, so gather more before choosing a
constant.

**6. Card fix.** Headline the same-frame delta. Never print a figure the
operator's own reference strip contradicts.

## By-products worth keeping

* ⚠️ **Contrast polarity flips between blocks of the same site.** 072 panel
  63.40 vs non-panel 55.96 (vegetated inter-row, cooler); 087 panel 53.39 vs
  60.20 (bare sand, hotter). Any control of the form "panels must be cooler"
  encodes a SITE ASSUMPTION. Use a polarity-free control — mask-vs-RGB-darkness
  AUC passed 7/7 where the temperature control failed 6/7.
* ⚠️ **Extraction is quantised at ~0.62 K** (103–111 distinct values over ~60 K),
  on both blocks. Any effect under ~1.2 K is 1–2 quanta. Report effects in quanta.
* ⭐ **A systematic thermal↔visible boresight offset of dy ≈ −23 px**, recovered
  independently on all seven frames (~0.7 m on the ground). The production FOV map
  does not model it, so it is shifting EVERY RGB module crop — touches the ground
  gate and the crop-registration arc.

## What is NOT broken

**The radiometry.** The four ground-marked faults measured +5.3 to +8.7 K against
control, matching the open-circuit energy balance to better than 1 K. The camera
works, the threshold is right, and deciding on the RUN rather than the module is
the correct design. One measurement is wired to the wrong reference.

## Until 1–4 land

⛔ **No uniform finding may be quoted to a customer**, including the two called
"real". The head stays `-candidate`. Nothing here moves the gold set.

🔑 **The reusable half:** a detector that baselines against OTHER frames inherits
every per-frame instrument artifact as signal. Any rolling reference over time
needs a discontinuity guard, or a NUC step becomes a fault.
