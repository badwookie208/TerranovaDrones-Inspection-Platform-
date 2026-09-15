# Measurement review — 8 headline conflicts, settled by measurement — 2026-09-15

(Specialist report, verbatim. Scratch scripts h1.py / h2.py were in the session scratchpad and are not durable.)

## 1. THE HOLDOUT — **04 is CORRECT; 03 is CORRECTED, and the error was reproduced exactly**

[measured] `tnv/holdout.py` opens **no path** — the holdout file is a CLI argument (`train_artifact_rejector.py:304-316`; `review_queue.py:981,1022` takes `holdout_path`).

**The canonical draw is `holdout_v2_2026-09-04.json`**, named by the built queue: `sites/permian-block087-2026-08-11/review_queue/queue.json:10216` → `"holdout_source": "…\data\holdout_v2_2026-09-04.json"`, `"holdout_prefix_target": 200`.

**True prefix today: 300 of 300** (the v2 draw is n=300). [measured] `adjudicated_prefix` → `prefix_len 300, usable 293, ambiguous 0, unkeyable 0`; verdicts 257 rejected / 36 confirmed / 7 unsure. Superseded draws: `holdout_uniform600_2026-09-04.json` gives prefix **0** (157 scattered labels); `holdout_uniform400.json` is a legacy bare list.

**03's numbers are an artifact of the join key.** Joining by `detection_id` ONLY reproduces 03 to the digit (171 of 200, prefix 19, the identical 29 missing positions). `tnv/holdout.py::verdict_for` tries `module_id` FIRST ("detection_id survives 0 of 102 re-runs and module_id survives 101 of 101"). ⇒ **The "29 adjudications remaining" line is void. The 200-prefix target was met and exceeded; the adjudication blocker on 087 is CLOSED.**

**12.3% vs 29.6% base rate is NOT a selection red flag.** Prefix real rate 36/293 = **12.29%, Wilson 95% CI 9.0–16.5%**. The 29.6% was measured on **1,551 reportable** detections (2026-08-19); the v2 population is **4,034** (post-#812 re-detect). Conserved defect count ⇒ implied rate 0.296 × 1551 / 4034 = **11.4%**, inside the CI. The base rate fell because the reportable population tripled.

**The single timestamp is a write-time, not a decide-time.** 299/300 carry `2026-09-05T22:43:58Z`; across 1,532 verdicts, 314 timestamps resolve to 13 instants. Per-verdict labour timing is unrecoverable; it does not imply the 300 were decided without looking.

⚠️ Latent: passing the wrong draw file makes the trainer print "the holdout is EMPTY … Training will proceed with no held-out evaluation and no threshold" and **continue** (`train_artifact_rejector.py:360-364`). Loud in the log, not a hard gate.

## 2. THE "6 REAL M3T FRAMES" — **04 CORRECT; MEMORY.md's index line is misleading**

`project-substation-data-blocked.md:337`: "6 real DJI M3T `_T.JPG` frames (**from the block-087 solar flight** — exercises the CODE PATH only, no number from it is a substation measurement)". `docs/scoping/substation-path-to-deliverable-2026-09-06.md:46`: three frames, each extracted twice (fixed #798). The only substation site on disk has `IR_0001.JPG` = **0 bytes** and `flight_log.csv` = **0 bytes**. ⇒ **Zero substation imagery has ever been processed.**

## 3. ORTHO EXTRACTOR — **memo CORRECT; 04 is CORRECTED**

`thermography/extract/solar/ortho.py:343` **does** raise `NotImplementedError` on the first tile; lines 267-341 are the per-tile body commented out (`# TODO: implement`). It validates, opens the ortho, computes the grid — then refuses. **It cannot produce a tile.** No test exercises it. ⚠️ It is a generator, so the raise fires only on iteration.

## 4. DEMO FIXTURE ΔT SIGN — **01 CONFIRMED, and it reaches the rendered report**

`anomalies.json`: A-001 `string_outage` ΔT **−11.2**, A-002 `module_outage` ΔT **−8.5**, `confidence 0.4`, `severity High`, `withheld False`, `delta_t_in_class_range: None` on all 17 rows. `iec_thresholds.toml`: both classes 3.0–25.0. The shipped HTML punch-list renders `A-001 | String / combiner outage | -11.2 °C | 15.40 kW | $1,457 | P0 High` and `A-002 | Module outage | -8.5 °C | $52` — **$1,509 of the $1,599 headline**. The customer portal launders the sign (`data-delta-t-abs="11.2"`).

## 5. 73.3% AND AUC 0.963 — **CORRECTED: 73.3% is stale and mis-labelled; 0.963 is sound but pre-#812**

Served checkpoint `artifact_rejector-0.3.0-candidate.joblib`: `n_train 673`, `holdout_n 392`, `holdout_auc 0.96292`, `holdout_base_rate 0.30612`, `suppression_threshold 0.73432`, `holdout_artifacts_caught 0.9522`, **`holdout_precision_after 0.8926`**, re-derived 2026-08-23.

- **AUC 0.963 CONFIRMED**: clean design (673 selected-corpus train, 392 uniformly-drawn fully-adjudicated holdout). Population = 1,551 reportable detections of the 2026-08-19 run.
- **73.3% is two different statistics that coincide.** Card `:190` = top-150-of-392 precision; card `:360/:380` "29.6% → 73.3% at 85.5% caught" matches **neither** operating point in its own cost table. ⇒ **The POPULATION CAVEAT block is stale against the shipped threshold.** The shipped number is **89.3% precision at 95.2% artifacts caught, reportable tier, n=392**.
- **Both are PRE-#812** (registration fix commits dated 2026-09-04; holdout drawn 2026-08-18/19; threshold 2026-08-23).
- Quoting 73.3% for the 150 delivered findings is a category error: every delivered entry is human-confirmed, so its precision is 100% by construction.
- `artifact_rejector-0.4.0-candidate.joblib` unusable: `holdout_ids = []`, cv on its own training rows, `permuted_auc 0.504`.

## 6. ADJUDICATION COUNTS — **CONFIRMED**

1,532 records: **516 / 988 / 28**. `screening/entries.json` → **150 entries, 150 distinct `module_id`**. Block 072: no `adjudications.json` ⇒ 0. Sites with `review_queue/` and no adjudications: **exactly 6** (072 ×3, 087-seg2, 087-seg3, r1-full). 087 is the only adjudicated site.

## 7. AMBIENT TEMPERATURE — **01 CONFIRMED**

`_validate_iec` (`preflight.py:961-1029`) checks exactly irradiance, wind avg, wind gust, sun elevation — **no ambient clause**; `report.py` mentions ambient only inside the reflected-temperature comment; `report.html.j2` 0 hits. Recorded, never gated, never printed.

## 8. `PROD_VALIDATED_LOCATION_PREFIXES` — **CONFIRMED**

`tnv/detect.py:181` `("2w-permian-",)`; enforced at `:1079-1086`; fails closed on a missing `location_id`; `tests/test_prod_scope_limit.py`. **Screening bypasses it** (never references the constant; gated by `assert_no_money_or_count` instead).

## Verdict for the synthesis

1. **The holdout adjudication backlog does not exist.** Prefix 300/300. The real bottleneck for site #2 is block 072's **0** adjudications.
2. **73.3% must not be quoted.** Shipped: 89.3% / 95.2% on n=392 reportable, pre-#812.
3. **The ortho extractor is a stub.**

Quotable as-is: 1,532/516/988/28; 150 distinct delivered modules; 6 unadjudicated flown sites; the ambient gap; the `2w-permian-` scope lock and its screening bypass; the demo ΔT sign contradiction; AUC 0.963 with its pre-#812 and one-site caveats. The 12.3% base rate is explained by population growth.
