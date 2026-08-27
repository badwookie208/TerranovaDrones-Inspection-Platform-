# The hotspot class: the head is not blind, the floor is doing its job

**Status:** ✅ **FINDING + shipped behaviour change.** **Date:** 2026-08-05.
Follows [`stratum-b-finding-2026-08-05.md`](stratum-b-finding-2026-08-05.md), which measured **0 of 39 marked hotspots
found** across both strata and called the class the next thing to attack.

## The premise inverted under measurement

"0 of 39" reads as a blind model. It is not. Every marked hotspot and bad diode was
re-run through the **shipped gate** (`_gated_module_verdict`, with a real `vis_crop` —
passing `None` fails the RGB gates open, which has produced a wrong answer here twice
before), and the outcome recorded per marked polygon:

| | marked hotspots (39) | marked bad diodes (37, control) |
|---|---|---|
| head fired, gate declined (`below_floor`) | **34** | 25 |
| head returned nothing | 5 | 2 |
| **kept** | **0** | **9** |
| pre-gate ΔT p50 / max | **4.6 K / 7.9 K** | 6.5 K / 15.9 K |
| crops reaching the 10 K floor | **0 of 37** | 7 of 43 |

🔑 **The head finds 87% of them. The IEC single-cell floor then declines every one,
because not one reaches 10 K.** The bad-diode control is what makes this readable: same
head, same frames, same gate — diodes carry the ΔT and are kept, hotspots do not and are
not.

## The control that could have refuted it

A sub-floor ΔT could be an artefact: the head measures contrast *inside the crop it is
handed*, and on 2026-08-02 re-centring a crop on the operator's mark moved bad diodes
from 2.4 K to 12.5 K. So the same test was run here — same box geometry, translated so
its centre lands on the mark, both in frame pixels, nothing projected:

| | pipeline crop | re-centred on the mark |
|---|---|---|
| hotspot ΔT p50 | 4.6 K | **4.3 K** |
| hotspot ΔT max | 7.9 K | **8.2 K** |
| ≥ 10 K | 0/39 | **0/39** |
| median change | — | **−0.1 K** |

**Re-centring buys nothing. The sub-floor reading is the module's real contrast.**

🟢 **Side finding: the crop-misalignment debt appears already paid.** Crop-centre-to-mark
offsets are now **p50 0.33 m** against the 1.77 m measured on 2026-08-02, and re-centring
no longer helps bad diodes either (−0.1 K vs +10.1 K then). That is consistent with the
segmenter retrain (#498) having fixed it. ⚠️ Different mark sets, so not a clean A/B —
but it means **PR-1 of the phase-alignment scope (#505) is probably moot** and should be
re-measured before anyone builds it.

## What ships: a monitor tier, floored at 4 K

The platform was silent on 34 things a human could see. It now reports them as a
**distinct low-severity class** — never as an IEC single-cell hotspot.

⚠️ **The volume decides the floor, and the volume is large.** Measured over stratum A's
2,068 modules (41 frames sampled by position, so representative of the block):

| monitor floor | operator's 39 marks kept | items / 41 frames | vs the 18 kept today |
|---|---|---|---|
| none (2 K) | 39 | 259 | **14.4×** |
| **4.0 K — shipped** | **23** | **121** | **6.7×** |
| 5.0 K | 14 | 88 | 4.9× |
| 6.0 K | 7 | 69 | 3.8× |

🔴 **No ΔT value separates the marks from the background.** The marks run p50 4.6 K; the
259 sub-floor modules run p50 3.8 K. Same distribution. 4.0 K is a **volume/recall trade
made by the owner**, not a discriminator — it keeps a little over half of what a human
marked while multiplying findings ~6.7×. If a real separator is ever found, it belongs
here instead of a larger number.

### How it is kept from contaminating anything

Five places this could have leaked, each closed deliberately:

1. **A distinct gate outcome.** `_gated_module_verdict` returns `"monitor"`, never a
   second flavour of `"kept"`. The gold-set scorer keys on `"kept"`, so monitor records
   **cannot enter the precision/recall numbers** — which would have multiplied the
   measured flag rate ~7× and destroyed the metric the detector is judged by. Pinned by
   `test_monitor_is_not_counted_as_a_kept_detection_by_the_eval_scorer`.
2. **The hint is rewritten** to `sub_floor_single_cell` at the gate. Routed downstream as
   `single_cell` it would be tiered as an IEC single-cell hotspot, claiming a severity
   the measurement does not support.
3. **Its own IEC class** — `warm_cell_monitor`, severity Low → P3, action *"Monitor;
   re-inspect next cycle. Below the IEC single-cell threshold — not a work order."*
4. **`production_derate = 0.0`.** `tnv/production_loss.py` multiplies by this, and a
   6.7× increase in findings must not move a dollar figure shown to a customer.
5. **Never a training target.** `warm_cell_monitor` is deliberately absent from
   `IEC_TO_GOLD_SET`; mapping it to `single_cell` would teach the head that sub-floor
   texture is a reportable hotspot — manufacturing the over-calling the floor exists to
   prevent. Pinned by a test so a later completeness pass has to argue with it.

**The 10 K IEC floor itself is untouched.** Nothing here changes what qualifies as a
single-cell hotspot.

## Verified, not assumed

* Stratum A re-scored after the change: the seg-head's numbers must be **unchanged**
  (18 kept, 33.3% recall, 18.2% strict precision). A monitor record that moved them would
  mean the isolation above leaked.
* Two pre-existing tests encoded the old drop-at-7.5 K behaviour and were updated
  deliberately, with the reason written into them, rather than being made to pass.

## ✅ The 5 no-detection hotspots: chased, and there is no model work in them either

The one place a model change still looked justified. Each mark was re-run through
`predict()` with **its own log records captured** rather than ΔT recomputed — recomputing
what the code does is how this arc produced two wrong answers — plus the mask pipeline's
intermediate state, guarded by a control crop `predict()` *did* accept (guard passed: 2
usable components, max sigmoid 1.000).

| mark | crop contrast | what actually happened |
|---|---|---|
| 0101 #0 | 2.5 K | mask never lit — max sigmoid **0.026** |
| 0101 #1 | 2.1 K | component found → **ΔT < 2.0 K signal-noise floor** |
| 0101 #1 (2nd crop) | 3.3 K | component found but **COLDER** than its surround → cold-drop |
| 0351 #0 | 3.6 K | lit **1 pixel** (0.513) → morphological opening erased it |
| 1087 #4 | 4.9 K | component found → **ΔT < 2.0 K signal-noise floor** |
| 1449 #2 | 2.7 K | mask never lit — max sigmoid **0.214** |

🔑 **The decisive number is the middle column.** Crop contrast (max − median) is an upper
bound on any ΔT the head could report from that crop, and it runs **2.1–4.9 K, with 4 of
the 5 marks at or under 3.6 K — below the 4.0 K monitor floor.** So a perfect head would
change the outcome for **at most 1 of these 5**, and only into the monitor tier; **none
can become an IEC-reportable finding.** Two are genuine model non-response (max sigmoid
0.03 and 0.21) — and fixing those buys findings at 2.5 and 2.7 K, beneath even the tier
just created for faint ones.

⇒ **There is no model work worth doing in the hotspot class.** It is floor-limited end to
end: 34 of 39 declined by the IEC 10 K floor at p50 4.6 K, and the remaining 5 sitting at
or under the 2 K radiometric noise floor.

⏭️ **The lever for this class is DATA, not the model** — a block carrying genuinely
≥10 K single-cell hotspots. Note what that does NOT re-open: dead strings are already
served at 79–92% recall, so "data-blocked" now applies to *one class*, not the platform.

⚠️ n=5. This names mechanisms; it does not support a rate.

## Not done
* ⚠️ Calibrated on **one block, one operator**. The 12.5% sub-floor population is a
  property of block 072 in July; re-measure before trusting the volume at a new site.
* No customer has seen a monitor-tier report yet. The 6.7× increase is in *findings*, not
  in work orders, but it will change how a deliverable reads.

## Related

- [`stratum-b-finding-2026-08-05.md`](stratum-b-finding-2026-08-05.md) — the 0-of-39 measurement this explains
- [`uniform-scorer-finding-2026-08-05.md`](uniform-scorer-finding-2026-08-05.md) — the other detector's side
- `ml/inference/solar/thermal/config.py` — `SUB_FLOOR_MONITOR_MIN_DELTA_T_C`, with the
  scoreboard that set it
