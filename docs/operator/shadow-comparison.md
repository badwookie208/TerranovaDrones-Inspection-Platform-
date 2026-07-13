# Shadow comparison — in-house detector vs DJI Terra

`tnv shadow` runs the in-house solar detector's output *alongside* DJI Terra's on
the **same flight** and records how close the two agree. It is an **internal
validation instrument** — it surfaces **nothing** to a customer and does not
touch the deliverable path. It exists to answer one question over time: *is the
(non-`prod`) in-house detector getting close enough to Terra to be worth
promoting?*

This is Phase 0 of the train-detectors arc. Terra is the current production
detection source and is treated here as the **reference oracle** — not ground
truth. So the numbers are framed as *agreement with Terra*, never accuracy; the
honest supervised metric that gates a `-prod` promotion comes later from a
hand-labeled gold set.

## Prerequisites

1. A processed site directory that already has `analysis/raw_anomalies.json` —
   i.e. you have run `tnv detect <site_dir>` on the flight.
2. The DJI Terra output folder for the **same** flight (a `defects.csv` — or a
   `.shp`, if you have `pyshp` installed — plus the orthomosaics).

## Run

```
python -m tnv shadow <site_dir> --terra <terra_output_folder> [--tolerance-m 5.0]
```

- `--terra` — the Terra output folder (required).
- `--tolerance-m` — max centroid separation (metres) to call an in-house
  detection and a Terra anomaly "the same physical spot". Default `5.0` (wider
  than the 2 m intra-run dedup band because two independent detectors'
  georeferencing can disagree by a few metres).

## Output

Writes `analysis/shadow_comparison.json` next to `detect_summary.json` and emits
a `shadow.comparison_written` audit event. The record contains:

- **counts** — `in_house`, `terra`, `matched`, `delta_comparable`,
  `only_in_house`, `only_terra`.
- **agreement_vs_terra** — `precision` (fraction of in-house detections Terra
  corroborates), `recall` (fraction of Terra anomalies the in-house detector
  found), `f1`, and `delta_t_mae` / `delta_t_bias` (ΔT disagreement over pairs
  where **both** detectors report a ΔT). Undefined rates are `null`, never a
  misleading `0.0`.
- **only_terra_by_type** + **non_thermal_only_terra** — the Terra-only misses
  broken down by defect type, and how many carry no ΔT. The in-house detector is
  a thermal hotspot detector, so Terra's non-thermal defects (string outage,
  soiling, vegetation) are structurally out of scope; surfacing them separately
  keeps `recall` interpretable instead of silently dragged down.

## What it is not

- **Not** a customer deliverable, and **not** a promotion decision. Promoting a
  detector past `shadow → prod` is a separate, gated step that needs real
  customer-flight volume and a hand-labeled gold set.
- **Not** wired into `tnv detect` / `tnv analyze` — it is opt-in, so a normal run
  is never slowed or changed by it.
