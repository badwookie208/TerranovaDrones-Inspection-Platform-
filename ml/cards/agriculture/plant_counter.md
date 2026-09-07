# Model card: `plant_counter`

> ## Stewardship status (2026-06-21)
>
> Agriculture is in platform stewardship mode per [ADR-0025](../../../docs/adr/ADR-0025-platform-focus-solar-substation.md). This head's promotion paths (per ADR-0005 / ADR-0006 / ADR-0014 / ADR-0018) remain valid + cite-able but are NOT actively advancing. The `0.2.0-candidate` (GWHD Stage 1) stays operational. Reactivation requires ADR-0025 supersession.

Registry key: `plant_count`
Canonical version string: `plant_counter-0.2.0-candidate`

> ## Cross-team held-out evaluation (GWHD train.csv + val.csv, 2026-05-25)
>
> The agriculture analogue of the methane EMIT V002 cross-instrument
> eval (57th audit-doc follow-up). The platform's training corpus used
> only GWHD's `competition_test.csv` (1,382 source images / 18 domains).
> The unused 79% of GWHD (`competition_train.csv` 3,657 images / 18
> domains + `competition_val.csv` 1,476 images / 11 domains = 5,133
> images / 29 fully non-overlapping domains) is a clean cross-team
> held-out:
>
> - Training domains: ARC, CIMMYT (Mexico), KSU (Kansas State), NAU_2/3,
>   Terraref, UQ_7-11 (Queensland sessions 7-11), Ukyoto.
> - Held-out domains: Arvalis (France ×12), ETHZ (Switzerland), Inrae,
>   NMBU (Norway ×2), Rres (UK), ULiège-GxABT (Belgium), NAU_1, UQ_1-6
>   (different sessions than UQ_7-11), Usask (Saskatchewan), Utokyo_1-3
>   (different team than Ukyoto). **Spans 4 continents; 0 institutional
>   overlap with training; cross-session at the 2 shared institutions.**
>
> Script: `scripts/eval_agriculture_plant_counter_gwhd_held_out.py`.
>
> | Metric | In-distribution (val of test.csv) | **Cross-team held-out (train.csv + val.csv)** |
> |---|---|---|
> | Tile MAE | **1.130** | **1.4783** (corrected σ=6) |
> | Degradation | — | +0.35 MAE (31% worse) |
> | Images | (training-internal val) | 5,133 |
> | Tiles | 2,224 | 82,128 |
> | Domains | (single sample of test.csv) | 29 non-overlapping |
>
> **Eval-corpus σ correction (69th-follow-up M1+M2)**: the original
> 2026-05-25 eval used `DENSITY_SIGMA = 4.0` (a copy from the synthetic
> dataset), not the GWHD adapter's σ=6.0. Re-ran 2026-05-28 with the
> imported `SIGMA_PX_DEFAULT = 6.0` so ground truth density matches what
> the model was trained against. Empirically the impact at aggregate
> scale was negligible (1.4803 → 1.4783, ~0.002 MAE shift) because the
> Gaussian kernel is mass-normalised so per-centroid mass = 1.0
> regardless of σ; only boundary-straddling centroids see different
> tile-fraction allocation. The "+0.35 / 31% worse" framing is robust
> to the σ fix. Pre-existing finding: the v0.2.0 IRSAD eval (59th
> follow-up) carries an analogous TRAINING_SUBSET_N_TARGET mismatch
> (eval reconstructs n=5001 vs adapter trained on n=5000); flagged but
> NOT fixed per 65th-follow-up "preserve cross-referenced baseline
> metrics" discipline.
>
> **Per-domain tile_mae range: 0.73 (Arvalis_5) → 4.03 (NMBU_1 Norway).**
> Median per-domain MAE ~1.4, in line with global 1.48. The best
> domains (Arvalis_5, Inrae_1, Arvalis_10) have MAE *better* than the
> in-distribution baseline — the held-out is harder on average but
> easier on some sub-populations.
>
> **Worst-performing sessions are northern-European (NMBU Norway, ULiège
> Belgium, Arvalis_9 France).** Failure mode is systematic
> UNDER-counting: NMBU_1 GT tile mean = 5.60, pred = 1.64 (predicts
> ~29% of actual plant count). Likely cause: cultivar / growth stage
> / lighting differences from the training distribution. The CNN
> learned features tuned to the training Asia / Mexico / Australia /
> US wheat sessions; northern-European wheat field morphology is
> visually distinct enough to confuse the head.
>
> **Both metrics belong in the model card**. In-distribution MAE=1.13 is
> the optimistic ceiling for in-distribution wheat varieties matching
> training. Cross-team MAE=1.48 is the realistic floor for
> "different-team-but-same-task" deployment scenarios within the
> wheat-counting use case. Real customer deployments fall between
> depending on overlap with training distribution.
>
> **Honest scope**:
> 1. Wheat-only. Cross-CROP held-out (corn, soy, rice) is a separate
>    workstream — requires a different supervised label distribution
>    and likely a different model anyway.
> 2. Same dataset family (GWHD). Different-dataset-entirely held-out
>    (Agriculture-Vision, TasselNet, etc.) is harder + would require
>    license re-verification per ADR-0005 (those datasets have varying
>    license posture).
> 3. Stage stays at `-candidate`. The cv-ml hard rule's "different
>    site than training data" is satisfied at the per-team level but
>    NOT at the customer-site level. `-shadow` advancement still gated
>    on per-tenant Candidate 6 operator UAV imagery + ground-truth
>    counts per ADR-0005.
>
> Full per-domain metrics: `ml/training/agriculture/checkpoints/eval_gwhd_held_out.json`.

---


> ## Sibling head — `PointPlantCounter` (per-instance + Hungarian, 2026-05-24)
>
> A per-instance point-detection sibling of `PlantCounter` lands 2026-05-24
> under registry key `plant_count_points`. The density-map `PlantCounter`
> remains the canonical head; the sibling is the architectural-hypothesis
> response to the count_mae=1.130 plateau + the post-hoc-calibration
> negative result (41st audit-doc follow-up).
>
> ### Hypothesis
>
> Density-map regression suffers from the overlapping-canopy mass-sharing
> problem at the per-tile level. Per-instance point detection with
> optimal-transport (Hungarian) matching does not share mass; each
> predicted point either matches one ground-truth or it doesn't. The
> training-run summary at
> `ml/training/agriculture/checkpoints/training_run_points.json` records
> whether this hypothesis was validated.
>
> ### Pipeline
>
> - Adapter: `scripts/adapt_gwhd_to_npz_points.py` — reads GWHD's
>   `competition_test.csv` (1,382 source images), converts each bbox to
>   a centroid, applies the SAME 4x4 tiling + SAME stratified-by-domain
>   seeded split as the density-map adapter so the corpora are directly
>   comparable. Output: 19,888 train + 2,224 val tiles at
>   `ml/training/agriculture/data/plant_counter_points_v1/`.
> - Model: `ml/inference/agriculture/models/plant_counter_points.py`
>   (`PointPlantCounter`). Same CNN tower as `PlantCounter` followed by
>   a single cross-attention layer between learned queries and pooled
>   image tokens, then three MLP heads for `(x, y, score)`.
> - Trainer: `scripts/train_agriculture_plant_counter_points_gwhd.py`
>   — DETR-style Hungarian matching loss
>   (`scipy.optimize.linear_sum_assignment`); matched pairs contribute
>   L1(xy) + BCE(score, 1); unmatched contribute BCE(score, 0) downweighted
>   by `lambda_no_object=0.5`.
>
> ### Promotion rule
>
> The candidate filename
> `ml/training/agriculture/checkpoints/plant_counter_points-0.1.0-candidate.pt`
> is written ONLY if best-epoch `integrated_count_mae` < 1.130 (the
> density-map baseline). Otherwise the registry stays at `-scaffold` and
> `from_pretrained()` raises `FileNotFoundError`. Diagnostic
> per-epoch checkpoints are preserved as `plant_counter_points_epoch_*.pt`.
>
> ### Training outcome (2026-05-24) — NEGATIVE RESULT
>
> Adapter ran cleanly: 1,382 source images -> 19,888 train + 2,224 val
> point-detection tiles. Same stratified-by-domain seeded split as the
> density-map adapter so the corpora are directly comparable. Per-tile
> point distribution: min=0, median=3.0, mean=3.05, max=41. Smoke tests
> all passed (forward shape, Hungarian-matching loss decreases over 5
> steps on a fixed batch).
>
> Real training was killed by the harness after 3 of 10 planned epochs
> (~51 min wall-clock). The 3 completed epochs are recorded honestly in
> `ml/training/agriculture/checkpoints/training_run_points.json` and
> show a monotonically WORSENING trajectory:
>
> | Epoch | train_loss | xy_l1 | score_pos_bce | score_neg_bce | count_mae | pred_mean | gt_mean |
> |---|---|---|---|---|---|---|---|
> | 0 | 14.536 | 13.64 | 0.385 | 1.023 | **141.21** | 144.28 | 3.06 |
> | 1 | 12.289 | 11.36 | 0.395 | 1.058 | 156.83 | 159.89 | 3.06 |
> | 2 | 11.912 | 10.98 | 0.397 | 1.063 | 176.95 | 180.02 | 3.06 |
>
> Best (epoch 0) count_mae = 141.21 — **two orders of magnitude WORSE
> than the density-map baseline of 1.130.** Registry stays at
> `plant_counter_points-0.1.0-scaffold`; `from_pretrained()` raises
> `FileNotFoundError`; density-map `plant_counter-0.2.0-candidate`
> remains canonical.
>
> ### Bayesian density loss attempt (2026-05-25, NEGATIVE result, back-burnered)
>
> After three failed per-instance runs, attempted Liu et al. (2019)
> **Bayesian Loss for Crowd Count Estimation with Point Supervision**
> on the existing density-map `PlantCounter` architecture (only loss
> changed). Two attempts:
>
> 1. **Cold-start**: trained from random init.
>    - Epoch 0: train_loss=76.5 (fg=8.59, **bg=67.95**) — initial bg huge
>      because random density has lots of mass in non-plant pixels.
>    - Epoch 1: train_loss=3.05 (fg=3.05, **bg=0.0008**) — model rushed
>      to predict zero everywhere to kill bg loss; collapsed by epoch 1.
>    - val_count_mae stayed at 3.064 (= gt_mean, the predict-zero
>      baseline). User killed at epoch 1 (~30 min wall-clock).
> 2. **Warm-start from canonical 0.2.0-candidate**: loaded the
>    count-aware-MSE weights (which produce realistic non-zero density),
>    then ran 10 epochs of Bayesian loss.
>    - Epoch 0: train_loss=3.0480 (fg=3.047, **bg=0.0013**) — at
>      warm-start, bg loss already near-zero because canonical
>      predictions are small per-pixel (~4e-5/px); model immediately
>      collapsed remaining mass to zero.
>    - Epochs 1-9: **flat** at train_loss=3.0473 (fg=3.047, bg=0.000) —
>      stuck in zero-everywhere local minimum; no gradient signal to
>      escape. val_count_mae=3.064 throughout. Wall-clock 160 min.
>
> **Promotion rule held both times**: best_count_mae=3.064 ≥ density-map
> baseline 1.130 → 0.3.0-candidate NOT written.
>
> #### Root cause of Bayesian-loss failure
>
> The Liu et al. (2019) Bayesian Loss requires a per-pixel background
> label and Sinkhorn-style entropy regularization to avoid the zero-
> everywhere collapse. My simplified implementation has:
>
> 1. **Single shared background "label"** instead of per-pixel.
>    Background term is satisfied once any pixel has tiny density →
>    no spatial pressure.
> 2. **L1 loss without regularization** → gradient at zero is flat;
>    model can't escape once it lands there.
> 3. **`σ_point = 8, BG_LOG_WEIGHT = -4.5`** → at 3σ distance from any
>    plant, fg and bg are equally probable; with 3 plants in 65k
>    pixels, ~95% of pixels are bg-dominated and pull density toward
>    zero. Even the warm-started `0.2.0-candidate`'s small but non-zero
>    density gets squeezed out.
>
> A production-quality re-implementation would need the original
> paper's full formulation (per-pixel BG label + entropy reg) plus
> hyperparameter tuning of σ and BG strength. That's a substantial
> workstream of its own, comparable to authoring the per-instance head.
>
> #### Architectural-workstream summary (after 6 failed runs)
>
> | # | Approach | Bias init | Loss-config | count_mae | Verdict |
> |---|---|---|---|---|---|
> | 1 | Per-instance | default | BCE λ=0.5 | 141.21 | Drift up |
> | 2 | Per-instance | -4.19 + zero W | BCE λ=0.5 | 149.98 | Stabilises at over-prediction |
> | 3 | Per-instance | -4.19 + zero W | BCE λ=5.0 | 3.06 | Collapses to zero |
> | 4 | Density-map Bayesian | n/a | Cold-start | 3.06 | Killed at ep1, collapsed |
> | 5 | Density-map Bayesian | n/a | Warm-start from 0.2.0 | 3.06 | Stuck in zero-everywhere |
> | 6 | Density-map ResNet-18 (pretrained) | n/a | MSE + λ=0.05 count-aware | 3.06 | Killed at ep1, predict-zero pinned |
>
> **None beat the canonical count-aware MSE count_mae=1.130.**
>
> All three architectural alternatives (per-instance Hungarian, Bayesian
> density, ImageNet-pretrained backbone) are back-burnered pending future
> work with proper loss-formulation implementations (focal loss for
> per-instance; per-pixel BG + entropy reg for Bayesian; for the
> pretrained-backbone path the cleanest fix is to initialise the density
> head's 1×1 conv with a positive bias so the ReLU output starts above
> the predict-zero attractor — addressed in the dedicated sub-section
> below).
>
> The **density-map `PlantCounter` with count-aware MSE loss** remains
> the canonical agriculture plant-counter. count_mae=1.130 is the
> operational ceiling. Further improvement requires per-tenant operator
> data for corn/soy (the structural blocker per ADR-0005 / future
> ADR-0007). **Architectural quick-wins are exhausted.**
>
> #### Run #6: ImageNet-pretrained ResNet-18 backbone (2026-05-25, NEGATIVE result, back-burnered)
>
> The 45th-follow-up hypothesis was that ImageNet-pretrained ResNet-18
> features would give the density head a better starting point than
> the random-init CNN tower, escaping the predict-zero attractor that
> killed Bayesian runs #4 and #5. The 46th-follow-up workstream built
> the architecture, pre-fetched pretrained weights via
> `curl.exe --ssl-no-revoke` (same Windows-schannel workaround as GWHD
> per the 37th follow-up), pinned `torchvision==0.27.0` in
> `requirements.txt`, and launched training.
>
> **Files added**:
> - `ml/inference/agriculture/models/plant_counter_resnet18.py` —
>   `PlantCounterResNet18` (ResNet-18 conv trunk + 5-stage bilinear-
>   upsample decoder + 1×1 density head with ReLU). 12,799,745
>   parameters — ~270× larger than the canonical PlantCounter (47k).
> - `scripts/train_agriculture_plant_counter_resnet18_gwhd.py` —
>   identical training loop, dataset, and count-aware loss shape as
>   the canonical 0.2.0 trainer (`MSE + 0.05 × L1(integrated_count)`).
> - Pretrained weights cached at
>   `C:\Users\badwo\.cache\torch\hub\checkpoints\resnet18-f37072fd.pth`
>   (46.83 MB, BSD-3-Clause, ImageNet-1k).
>
> **Real training (killed at epoch 1)**:
>
> | Epoch | train_loss | mse | count_l1 | val_count_mae | pred_mean | gt_mean | Note |
> |---|---|---|---|---|---|---|---|
> | 0 | 0.190948 | 3e-6 | 3.819 | **3.064** | **0.00** | 3.06 | Predict-zero from step 1 |
> | 1 | 0.152378 | **0.000000** | 3.048 | **3.064** | **0.00** | 3.06 | MSE collapsed to exact zero; count_l1 at asymptote |
>
> Killed at epoch 1 (~53 min wall-clock) after diagnosing the
> predict-zero collapse as mathematically pinned: at `pred=0` the MSE
> term has zero gradient (loss=0 against the sparse target) and the
> count_l1 term has hit its asymptotic floor (count_l1 ≈ gt_count_mean
> when prediction sum = 0). The remaining gradient signal is too weak
> to push the density head's bias positive against AdamW's weight
> decay; 8 more epochs at ~27 min each would not have escaped this
> basin. Per the project discipline ("if training fails for any reason,
> STOP and report honestly") the run was killed rather than burning
> ~3.5 more hours on a flat trajectory.
>
> **Promotion rule held**: best_count_mae=3.064 ≥ density-map baseline
> 1.130 → `plant_counter-0.3.0-candidate.pt` NOT written. Diagnostic
> per-epoch checkpoints preserved at
> `ml/training/agriculture/checkpoints/resnet18_epoch_0000.pt` and
> `resnet18_epoch_0001.pt` (51 MB each).
>
> #### Root cause of ResNet-18 failure
>
> The ImageNet-pretrained backbone produces meaningfully-structured
> features at scratch — but the density head's randomly-initialised
> 1×1 conv + ReLU starts close to zero output everywhere. Two epochs
> of AdamW under a 1e-3 cosine schedule were insufficient to push the
> density-head bias positive against the predict-zero attractor of the
> sparse-density MSE term. The canonical 0.2.0 (random-init tower)
> escaped this because the full CNN tower's random conv weights
> produced enough non-zero density output to keep MSE gradient signal
> alive in epoch 0; the pretrained-backbone variant suppressed those
> random fluctuations into a tighter near-zero distribution, which the
> density head then collapsed.
>
> **A future workstream** could rescue this approach with any of:
>
> 1. **Density-head bias init**: set `density_head.bias = +0.01` so
>    initial ReLU output is positive everywhere; gradient flow then
>    has signal to either push up (toward gt_mean) or pull down
>    (toward zero) based on data, instead of being trapped at the
>    ReLU dead-zone.
> 2. **λ_count > 0.05**: larger weight on the count-L1 term increases
>    the gradient signal away from predict-zero. The diagnosis-time
>    range to explore is λ ∈ [0.2, 1.0].
> 3. **Freeze backbone + train decoder only for first 2-3 epochs**:
>    classic transfer-learning warmup so the density head learns to
>    output meaningful values before the backbone shifts under it.
> 4. **Switch to non-MSE density loss** that doesn't reward predict-
>    zero on sparse targets (e.g., focal-style upweighting of non-zero
>    pixels) — same fix mentioned for the Bayesian failure.
>
> None of these are immediate wins; each is a multi-hour experiment in
> its own right. They are deferred to a future workstream when there's
> evidence the marginal cost-benefit is worth it (the structural
> blocker remains per-tenant corn/soy data, not architecture).
>
> **Operationally: the density-map `plant_counter-0.2.0-candidate`
> (count_mae=1.130) remains the only on-disk canonical agriculture
> plant counter.** The architectural workstream is **definitively
> closed**. Further plant-counter accuracy work requires per-tenant
> operator data per ADR-0005 / future ADR-0007.
>
> ### CC-BY 4.0 attribution (run #6, mandatory per ADR-0006)
>
> Run #6's training_run_resnet18.json was not written (training was
> killed before the post-loop write); the verbatim attribution
> paragraph at the top of `scripts/adapt_gwhd_to_npz.py`
> (`ATTRIBUTION_VERBATIM`) still applies to the underlying
> `plant_counter_gwhd_v1` corpus the runs consumed.
>
> #### Retry #3: bias init + λ_no_object=5.0 (2026-05-25, third attempt)
>
> The 43rd-follow-up diagnosis prescribed `λ_no_object = 5.0` to flip the
> force-balance equation. Applied + re-ran the full 10-epoch training
> (10,134 s wall-clock).
>
> **Result: overshoot to the opposite failure mode — predict zero
> everywhere (count_mae = gt_count_mean = 3.064 from epoch 0 onwards).**
>
> | Epoch | xy_l1 | pos_bce | neg_bce | val_count_mae | pred | gt | Trajectory |
> |---|---|---|---|---|---|---|---|
> | 0 | 13.43 | 1.78 | 0.173 | 3.064 | 0.00 | 3.06 | Already at zero by ep0 |
> | 1 | 10.81 | 1.76 | 0.180 | 3.064 | 0.00 | 3.06 | Stays zero |
> | … | … | … | … | 3.064 | 0.00 | 3.06 | All flat |
> | 9 | 8.84 | 1.71 | 0.181 | 3.064 | 0.00 | 3.06 | Final |
>
> The `score_neg_bce` dropped to ~0.18 (vs ~1.05 in runs #1 and #2),
> confirming the unmatched-supervision signal won: every query is being
> pulled to score=0 fast enough that not even the matched-pair pull-toward-1
> can rescue them.
>
> Promotion rule held: best_count_mae=3.064 ≥ 1.130 → registry stays
> at `-scaffold`; checkpoint preserved as
> `plant_counter_points_epoch_0000.pt` for diagnostic value.
>
> ### Honest verdict on this architectural workstream
>
> After **three runs (~8 hours total compute)**:
>
> | Run | Setup | count_mae | Failure mode |
> |---|---|---|---|
> | 1 | Default init, λ=0.5 | 141 | Drift up monotonically |
> | 2 | Bias init, λ=0.5 | 150 | Stabilises at over-prediction |
> | 3 | Bias init, λ=5.0 | **3.06** | Collapses to predict-zero |
>
> **None beat the density-map baseline of 1.130.** The two extremes
> bracket the right answer, but the right λ is knife-edge:
>
> - λ ≤ 1.0: matched-force-dominated → over-predict (everywhere)
> - λ ≥ 3-5: unmatched-force-dominated → under-predict (nothing)
>
> A balanced λ in between *might* work, but it's a sensitive
> hyperparameter without a clean theoretical optimum. The well-known
> production fix is **focal loss** (Lin et al. 2017), which adaptively
> downweights easy examples (both easy positives and easy negatives)
> and has a much more graceful loss landscape. RetinaNet, DETR, and
> their successors all use focal loss for this reason; vanilla BCE
> with multiplicative λ is the wrong tool for this class imbalance.
>
> **Density-map `plant_counter-0.2.0-candidate` (count_mae=1.130)
> remains the operational best.** The per-instance approach is
> back-burnered until a future workstream either (a) replaces BCE with
> focal loss in the score head, or (b) switches to a pretrained
> backbone that gives the architecture a head start, or (c) abandons
> Hungarian matching for a different formulation (e.g., heatmap-based
> peak detection like CenterNet).
>
> #### Retry with score-head bias init (2026-05-24, second attempt)
>
> Added RetinaNet/DETR-style bias init to `score_head[-1]`:
> `bias = -log((n_query - mean_gt) / mean_gt) ≈ -4.18` (so initial
> sigmoid(score) ≈ 0.015), plus zero-init the final Linear's weight
> matrix so the bias dominates initial output (otherwise random
> Kaiming weights overwhelm it). Verified at init: all 400 queries
> output sigmoid=0.0150, 0/400 above 0.5 threshold.
>
> **Result: still a negative result, but with a different shape.**
>
> | Epoch | xy_l1 | score_pos_bce | score_neg_bce | val_count_mae | pred | Note |
> |---|---|---|---|---|---|---|
> | 0 | 13.21 | 0.478 | 1.028 | 150.26 | 153 | At init, score≈0.015 but model learned upward in first epoch |
> | **1** | **11.14** | **0.395** | **1.053** | **149.98** | **153** | **Best, selected** |
> | 2 | 10.66 | 0.398 | 1.065 | 163.22 | 166 | |
> | 3 | 10.21 | 0.401 | 1.076 | 192.39 | 195 | |
> | 4 | 9.88 | 0.400 | 1.076 | 193.65 | 197 | Peak drift |
> | 5 | 9.56 | 0.401 | 1.083 | 177.98 | 181 | LR cooling starts; model stabilises |
> | 6 | 9.38 | 0.401 | 1.082 | 189.31 | 192 | |
> | 7 | 9.15 | 0.398 | 1.080 | 186.13 | 189 | |
> | 8 | 8.96 | 0.392 | 1.065 | 178.09 | 181 | |
> | 9 | 8.79 | 0.390 | 1.062 | 176.88 | 180 | Final, LR=0 |
>
> **The bias init DID help vs first attempt** — model stabilised at a
> bad equilibrium under cosine LR cooling instead of monotonically
> diverging (first attempt was 141 → 156 → 177 in 3 epochs; this one
> peaked at 194 then settled around 180). But **best of equilibrium
> still ~150 predicted plants per tile when GT is ~3**.
>
> Promotion rule held: best_count_mae=149.979 ≥ density-map baseline
> 1.130 → registry stays at `-scaffold`; candidate `.pt` NOT written;
> `from_pretrained()` still raises `FileNotFoundError`.
>
> #### Why bias init alone wasn't enough
>
> Force-balance equation at the bias-initialised equilibrium
> (sigmoid≈0.015):
>
> - Matched-pair pull-toward-1 (BCE positive): ~3/200 × (1 - 0.015)
>   = ~0.0148 per query per batch.
> - Unmatched pull-toward-0 (BCE negative × λ_no_object=0.5):
>   ~197/200 × 0.015 × 0.5 = ~0.0074 per query per batch.
>
> Matched force is 2× the unmatched force → model drifts upward.
> The bias init slows the drift (good) but doesn't reverse the
> imbalance (the actual failure).
>
> The diagnosis's `lambda_no_object=5.0` remedy directly addresses
> this. Computed force-balance at λ_no_object=5.0:
>
> - Unmatched pull: ~197/200 × 0.015 × 5.0 = ~0.0739 per query.
>
> Now unmatched is 5× the matched force → model SHOULD drift downward
> until equilibrium. That's the next experiment.
>
> #### Failure mode (honest — first attempt context preserved below)
>
> The score head learned to be uniformly confident — at threshold 0.5,
> 144–180 of 200 queries pass per tile, while ground truth averages
> 3 plants/tile. Loss-balance bug: with 200 queries vs ~3 GT points the
> per-query unmatched BCE (target=0) contribution INCREASED epoch over
> epoch (1.023 -> 1.058 -> 1.063) — the score head was being PUSHED
> toward higher confidence, not lower. Diagnosis:
>
> - The matched-pair count is tiny (~3 per tile), so per-batch the L1(xy)
>   loss dominated the optimisation budget, dragging the score logits in
>   whatever direction reduced L1 of the matched queries — apparently
>   towards positive confidence on the matched query AND on its neighbours.
> - `lambda_no_object=0.5` further halved the unmatched contribution.
> - The `lambda_score_cost=5.0` in the cost matrix made the assignment
>   prefer high-confidence queries, which created a positive feedback:
>   once a query's score nudges up, it gets matched more often, which
>   reinforces positive BCE supervision on it.
>
> #### Next-step candidates
>
> A future workstream could rescue the per-instance approach by:
>
> 1. **Initialising `score_head` bias to `-log((n_query - mean_gt) / mean_gt)`**
>    so initial sigmoid output is ~ `mean_gt / n_query` (~0.015 for
>    n_query=200, mean_gt=3) — the bias-init trick from RetinaNet/DETR
>    for class-imbalance escape.
> 2. **Increasing `lambda_no_object` to 5.0+** so unmatched supervision
>    dominates given the 200:3 imbalance.
> 3. **Reducing `n_query` to 50** to halve the imbalance.
> 4. **Cost-matrix tuning**: remove the score term from the assignment
>    cost so the Hungarian uses pure-spatial L2 distance.
> 5. **Pretrained ResNet-18 backbone** instead of random-init CNN tower.
>
> For now, the density-map approach with count-aware loss remains the
> operationally-best treatment.
>
> ### CC-BY 4.0 attribution verification
>
> All three derived artefacts carry the David et al. (2020) verbatim
> citation:
>
> - `ml/training/agriculture/data/plant_counter_points_v1/MANIFEST.json`
>   `["attribution_verbatim_cc_by_4_0"]`
> - `ml/training/agriculture/checkpoints/training_run_points.json`
>   `["attribution_verbatim_cc_by_4_0"]`
> - This model card section (above).
>
> ### CC-BY 4.0 attribution (mandatory per ADR-0006)
>
> > Trained / derived from the Global Wheat Head Detection (GWHD)
> > dataset by David et al. (2020). *Global Wheat Head Detection (GWHD)
> > dataset: a large and diverse dataset of high resolution RGB labelled
> > images to develop and benchmark wheat head detection methods*.
> > Plant Phenomics, 2020, Article 3521852.
> > DOI 10.34133/2020/3521852. Used under the Creative Commons
> > Attribution 4.0 International License (CC BY 4.0).
>
> ---

> ## GWHD training-run workstream — λ=0.05 full-corpus winner (2026-05-24, current canonical)
>
> The current canonical checkpoint is the **λ=0.05 full-corpus run**
> from the fortieth audit-doc follow-up. Result summary:
>
> | Run | Train tiles | λ_count | Best epoch | count_mae | gt_mean | pred_mean |
> |---|---|---|---|---|---|---|
> | subset500 (first non-degenerate) | 7,216 | 0.01 | 3 | 1.606 | 3.63 | 2.55 |
> | full-corpus first try | 19,888 | 0.01 | 1 | 1.830 | 3.06 | 2.72 |
> | **full-corpus λ=0.05 (current)** | **19,888** | **0.05** | **9** | **1.130** | **3.06** | **2.70** |
>
> **The λ=0.05 run is 30% better than the subset500 canonical** and is
> the current operationally-best on-disk checkpoint. Wall-clock 9,000 s
> (~150 min on CPU, 10 epochs). The training curve was non-monotonic
> (epoch 1 had a degenerate bounce to pred=0.02 before recovering at
> epoch 2 onwards) but the cosine-LR-driven cool-down enabled steady
> improvement from epoch 5 through 9. Final epoch was the best.
>
> Real-tile predictions on 8 random val tiles (gt mean 4.75, pred mean
> 2.16 — ~55% under-count on this small sample; full val set
> count_mae=1.130 reflects ~37% under-count relative to gt_mean=3.06).
>
> **Stage stays at `-candidate`**: same wheat-only constraint per
> ADR-0006 §Honest scope; -shadow advancement requires
> held-out-customer-SITE evaluation.
>
> Checkpoint inventory on disk:
> - `plant_counter-0.2.0-candidate.pt` ← **canonical (λ=0.05, count_mae=1.130)**
> - `plant_counter-0.2.0-candidate-subset500.pt` ← subset500 diagnostic (λ=0.01, count_mae=1.606)
> - `plant_counter-0.2.0-candidate-fullcorpus.pt` ← first full-corpus diagnostic (λ=0.01, count_mae=1.830, degenerate after epoch 1)
>
> The training-run.json currently on disk reflects the canonical λ=0.05 run.
> CC-BY 4.0 attribution discipline maintained in all three runs.
>
> ### Calibration step — attempted, did not help (2026-05-24)
>
> A multiplicative bias-correction calibration was attempted to address
> the 12% under-count visible at the mean (pred_count_mean=2.72 vs
> gt_count_mean=3.06). Method: `calibration_scale = gt_mean / pred_mean`
> computed on the full 2,224-tile val split.
>
> **Result**: calibration **did NOT improve count_mae**.
>
> | Metric | Raw | Calibrated (×1.1278) |
> |---|---|---|
> | count_mae | **1.1304** | 1.1466 (worse) |
> | count_rmse | 1.6699 | **1.6439** (slightly better) |
> | pred_count_mean | 2.7166 | 3.0638 = gt_mean (by construction) |
>
> Interpretation: the 12% under-count at the mean is NOT a fixable
> systematic bias. It is the average outcome of variance-dominated
> per-tile errors where the model under-predicts on high-count tiles
> (helped by scaling) AND under-predicts more on low-count tiles
> (hurt by scaling — `0.04 × 1.13 = 0.05` still rounds wrong on a
> gt=0 tile, but introduces non-zero error where there was none).
>
> The calibration sidecar JSON was therefore **NOT written**.
> `scripts/calibrate_plant_counter.py` is preserved in the repo as
> tooling — per-tenant deployments with different crop distributions
> may find calibration helps in their context. The script refuses
> to write the sidecar unless MAE actually improves, so re-running
> on a different val set is safe.
>
> **Operationally**: the model remains at count_mae=1.130, RMSE=1.67,
> NO calibration applied. Future improvements require architectural
> work (per-instance bbox loss, Bayesian density loss, pretrained
> backbone) rather than post-hoc correction.

---

> ## GWHD training-run workstream — converged after count-aware loss fix (2026-05-24)
>
> Per ADR-0006 (GWHD CC-BY 4.0 first-real-data adoption, 2026-05-23):
> the pipeline ran end-to-end on 2026-05-24. The first attempt
> (vanilla MSE loss) **converged degenerately** — see the "Failed-convergence
> diagnostic record" sub-section below; that finding was honestly recorded
> in the 37th audit-doc follow-up. The fix (count-aware loss
> `MSE + 0.01 * L1(integrated_count)`, with best-epoch selection by
> `integrated_count_mae` instead of `val_mse_density`) was authored and
> re-run on the same 7,216-train / 784-val GWHD-adapted tile corpus —
> **the model converged to a real (non-degenerate) candidate**.
>
> ### Real-data candidate (current — 2026-05-24)
>
> Wall-clock 3,910 s (~65 min on CPU, 10 epochs, AdamW lr=1e-3 wd=1e-4,
> CosineAnnealingLR, batch 8, count-aware loss with λ=0.01).
>
> **Best epoch: 3** — checkpoint at
> `ml/training/agriculture/checkpoints/plant_counter-0.2.0-candidate.pt`
> (199 KB).
>
> | Metric | Best (epoch 3) | Final (epoch 9) |
> |---|---|---|
> | `integrated_count_mae` | **1.606** | 1.677 |
> | `integrated_count_rmse` | (computed; see training_run.json) | (same) |
> | `pred_count_mean` | 2.55 | 2.57 |
> | `gt_count_mean` | 3.63 | 3.63 |
>
> The model under-counts by ~30% on average (predicts 2.55 wheat heads
> per tile when ground truth averages 3.63). Mean absolute count error
> is 1.606 plants per tile — materially better than the **3.63 baseline**
> a "predict zero everywhere" model would produce, and a clear
> non-degenerate convergence.
>
> #### Stage promotion
>
> - `MODEL_VERSION_REGISTRY["plant_count"]` bumped from `0.1.0-scaffold`
>   to `0.2.0-candidate`.
> - `PlantCounter.from_pretrained()` now loads the GWHD checkpoint by
>   default; raises `FileNotFoundError` if the checkpoint is missing
>   (previously raised `NotImplementedError`).
> - **Stays at `-candidate`** per ADR-0006 §Honest scope: GWHD is
>   wheat-only; advancement to `-shadow` requires held-out-customer-SITE
>   evaluation per the IRSAD precedent.
>
> #### CC-BY 4.0 attribution (mandatory per ADR-0006)
>
> > Trained / derived from the Global Wheat Head Detection (GWHD)
> > dataset by David et al. (2020). *Global Wheat Head Detection (GWHD)
> > dataset: a large and diverse dataset of high resolution RGB labelled
> > images to develop and benchmark wheat head detection methods*.
> > Plant Phenomics, 2020, Article 3521852.
> > DOI 10.34133/2020/3521852. Used under the Creative Commons
> > Attribution 4.0 International License (CC BY 4.0).
>
> ### Full-corpus diagnostic record (2026-05-24, after canonical run)
>
> A follow-up run on the FULL competition_test.csv corpus (1,382
> source images → 19,888 train + 2,224 val tiles vs. the canonical
> subset's 500 source images → 7,216 + 784) was performed to see if
> more data would improve the candidate. **It did not.**
>
> | Run | Train tiles | Val tiles | Best epoch | count_mae | gt_count_mean | pred_count_mean |
> |---|---|---|---|---|---|---|
> | **Canonical (subset500)** | 7,216 | 784 | 3 | **1.606** | 3.63 | 2.55 |
> | Full corpus | 19,888 | 2,224 | 1 | 1.830 | 3.06 | 2.72 |
>
> The full-corpus run **collapsed back to degenerate at epoch 2**
> (pred=0.00, count_mae=3.064) and stayed there through epoch 9. Only
> epochs 0 and 1 produced non-degenerate predictions; epoch 1 was
> selected as the best with count_mae=1.830 (worse than the subset's
> 1.606).
>
> Hypotheses for why more data hurt:
>
> 1. **More data amplifies the MSE-collapse pressure**. With more
>    batches per epoch at fixed lr, each gradient step is more
>    confident toward the zero-density minimum. λ=0.01 was sufficient
>    to escape collapse on 7k tiles but insufficient on 20k tiles.
> 2. **Different distribution from the test CSV alone**. competition_test.csv
>    has gt_count_mean=3.06 vs. the subset's 3.63 — sampling difference
>    that may interact with the loss formulation.
> 3. **Cosine LR schedule front-loads exploration**. By epoch 2 with
>    LR already dropping to 7.94e-04, the model had less ability to
>    escape the basin it fell into during the larger-data warmup.
>
> The full-corpus checkpoint is preserved at
> `ml/training/agriculture/checkpoints/plant_counter-0.2.0-diagnostic-fullcorpus.pt` (renamed from `-candidate-fullcorpus.pt` per 67th-follow-up C1 fix)
> + `training_run_fullcorpus.json` for diagnostic comparison; the
> canonical `plant_counter-0.2.0-candidate.pt` was restored from the
> subset500 backup. The registry stays pointed at the subset run.
>
> **Adapter-behavior finding**: the GWHD adapter consumed only
> `competition_test.csv` (1,382 rows) and not `competition_train.csv`
> or `competition_val.csv`. The "full corpus" run was actually 21% of
> the dataset by source image count. A future adapter-refactor to
> consume all three CSVs (~6,500 source images → ~100k tiles) is a
> small follow-up; whether it would help convergence is open given
> the full-corpus-vs-subset finding above (more data didn't help in
> this regime).
>
> **Next-step candidates** for breaking the degenerate-collapse on
> larger datasets:
>
> - Increase λ_count from 0.01 to 0.05 or 0.1.
> - Mask zero-pixel contributions in the MSE term (focal-style
>   density loss).
> - Bayesian density loss (Liu et al. 2019).
> - Per-instance bbox loss with Hungarian matching.
>
> ### Failed-convergence diagnostic record (2026-05-24, first attempt)
>
> Preserved for diagnostic value. The first GWHD training attempt with
> vanilla `nn.MSELoss` converged degenerately:
>
> | Epoch | pred_count_mean | integrated_count_mae | gt_count_mean |
> |---|---|---|---|
> | 0 | 0.253 | 5.449 | 5.67 |
> | 1 | 0.023 | 5.645 | 5.67 |
> | 2 | 0.009 | 5.659 | 5.67 |
> | 3-9 | **0.000** | 5.668 | 5.67 |
>
> Root cause: density maps are 99%+ zero pixels; raw MSE rewards
> "predict zero everywhere"; `val_mse_density` looked perfect (~2e-07)
> while the integrated count was uniformly wrong. The fix (count-aware
> loss + count-MAE-based best-epoch selection) is documented above
> under "Real-data candidate" and locked into
> `scripts/train_agriculture_plant_counter_gwhd.py` via
> `_count_aware_loss(pred, gt, lam=0.01)`.
>
> ### Historical: 0.1.0-candidate (synthetic, 2026-05-22)
>
> The earlier synthetic-trained checkpoint at `0.1.0-candidate` (from
> ADR-0003's synthetic generator) remains on disk for diagnostic
> comparison; it is superseded by the 0.2.0-candidate above for
> operational purposes.

---

> ## (Historical) GWHD training-run workstream — first attempt's audit trail
>
> Per ADR-0006 (GWHD CC-BY 4.0 first-real-data adoption, 2026-05-23):
> the full pipeline ran end-to-end on 2026-05-24. The download
> (10.215 GB from Zenodo record 5092309), adapter run (500-source-image
> subset → 3191 train + 352 val tiles), and 10-epoch training (1743s
> wall-clock, ~29 minutes) all completed without error.
>
> **The trained model exhibits degenerate convergence and is NOT
> deployable.**
>
> Honest metrics from `ml/training/agriculture/checkpoints/training_run.json`:
>
> | Epoch | train_mse | val_mse | count_mae | count_rmse | gt_count_mean | **pred_count_mean** |
> |---|---|---|---|---|---|---|
> | 0 | 3.9e-03 | 3.4e-07 | 5.45 | 6.38 | 5.67 | 0.253 |
> | 1 | 7.8e-07 | 2.2e-07 | 5.64 | 6.53 | 5.67 | 0.023 |
> | 2 | 3.9e-07 | 2.1e-07 | 5.66 | 6.54 | 5.67 | 0.009 |
> | 3-9 | ~3e-07 | ~2e-07 | 5.67 | 6.54 | 5.67 | **0.000** |
>
> The model learned the trivial solution: **predict density=0 everywhere**.
> Because density maps for plant-count tiles are 99%+ zero pixels, raw
> MSE rewards this collapse (val_mse 2e-07 is "perfect" against an
> all-zeros prediction on a mostly-zeros target). But the integrated
> count is uniformly wrong: ground-truth mean 5.67 plants/tile;
> predicted mean **0.000** plants/tile from epoch 3 onwards.
>
> Root cause: **loss-function choice**. Raw `nn.MSELoss` on a sparse
> density map is dominated by the zero-pixel majority. The fix is a
> **count-aware loss** — `MSE(density) + λ * MAE(integrated_count)` is
> the standard remedy, with λ ≈ 0.01-0.1 to balance the two scales.
> Other candidates: Bayesian density loss (Liu et al. 2019); ignoring
> zero-pixels in the MSE; focal-style upweighting of non-zero pixels.
>
> **Therefore**:
>
> - **Registry NOT bumped**: `MODEL_VERSION_REGISTRY["plant_count"]`
>   stays at `0.1.0-scaffold` (the synthetic-trained `0.1.0-candidate`
>   that ADR-0003 produced remains the operationally-best checkpoint
>   on disk; this GWHD `0.2.0-candidate` is preserved for diagnostic
>   value but is NOT operationally promoted).
> - **`from_pretrained()` NOT changed**: continues to raise
>   `NotImplementedError` per scaffold rules.
> - **Checkpoint preserved on disk**: at
>   `ml/training/agriculture/checkpoints/plant_counter-0.2.0-candidate.pt`
>   for reference; a follow-up workstream re-runs training with the
>   count-aware loss before any promotion.
> - **CC-BY 4.0 attribution discipline upheld**: the verbatim citation
>   paragraph is recorded in `training_run.json` even though the model
>   is non-deployable; if any artefact were ever derived from this
>   broken checkpoint, the attribution chain would survive.
>
> **Highest-leverage next step**: re-author the trainer's loss function
> to include the count-aware term + re-run (~29 min on the same
> dataset). The infrastructure (adapter output, dataset class,
> trainer scaffold, attribution discipline, ADR record) is all in
> place; only the loss function needs the fix.

### Stable contract for the GWHD adapter (validated 2026-05-23)

The helpers in `scripts/adapt_gwhd_to_npz.py` were validated in-process
against synthetic centroids before the live data became available:

- `gaussian_density_map([(50,50),(100,200)], 256, 256, sigma=6.0).sum()`
  = 2.0000 (each kernel re-normalised to mass 1.0 over in-tile support).
- `tile_image` of a 1024x1024 source with one off-boundary plant yields
  16 tiles whose density-sums total 1.0000 and whose `plant_count_gt`
  totals 1.
- Boundary-straddling centroids split mass across adjacent tiles, so
  the per-tile rounded count can be 0 for each — this is the documented
  ADR-0003 design and is reflected in the per-tile invariant max abs
  error recorded in the adapter's `MANIFEST.json`.

## CC-BY 4.0 attribution (mandatory once any artefact derives from GWHD)

Once `scripts/adapt_gwhd_to_npz.py` + `scripts/train_agriculture_plant_counter_gwhd.py`
run against the real corpus, this card, the training-run summary
(`ml/training/agriculture/checkpoints/training_run.json`), the dataset
manifest
(`ml/training/agriculture/data/plant_counter_gwhd_v1/MANIFEST.json`), and
any customer-facing deliverable that incorporates output from the
resulting checkpoint MUST include this verbatim paragraph per ADR-0006
and CC-BY 4.0 §3(a)(1):

> Trained / derived from the Global Wheat Head Detection (GWHD) dataset
> by David et al. (2020). *Global Wheat Head Detection (GWHD) dataset:
> a large and diverse dataset of high resolution RGB labelled images to
> develop and benchmark wheat head detection methods*. Plant Phenomics,
> 2020, Article 3521852. DOI 10.34133/2020/3521852. Used under the
> Creative Commons Attribution 4.0 International License (CC BY 4.0).

The verbatim paragraph is hard-coded as `ATTRIBUTION_VERBATIM` in
`scripts/adapt_gwhd_to_npz.py` so any downstream artefact written by
either script auto-carries the attribution; this card duplicates it
above for operator-side discoverability.

## Intended use

Density-map regression head for stand-count estimation on high-resolution
RGB orthos (DJI P1 / Sony A7-class). Outputs one `AgricultureDetection` per
operator-supplied crop-row polygon (when `row_polygon_geojson` is provided),
otherwise one whole-tile detection. Each detection carries `plant_count`,
`population_per_acre`, and `plant_count_confidence_lower` /
`plant_count_confidence_upper` — which are **always `None`**.

> 🔴 **Corrected 2026-09-07.** This line previously described those two fields
> as "a 95% confidence interval". They were `round(0.9 * count)` and
> `round(1.1 * count)` — a hardcoded ±10% derived from no error distribution,
> shipped into the customer-facing XLSX / GeoJSON / KML exports. Measured
> against the cross-team held-out ground truth its real coverage was **28.6%
> at tile level and 12.6% at image level**, 90% of tiles received a
> **zero-width** interval, and an interval that genuinely covered 95% would
> need to be **±155%**. The fields now emit `None`, because no error
> distribution has ever been measured for this head and the honest value is
> absent. See `_COUNT_INTERVAL_IS_UNMEASURED` in `plant_counter.py` for what
> restoring one would require.

Intended consumers:
- Stand-establishment scouting workflow (early-season).
- Variable-rate replant prescription generation (only at `prod`; blocked
  at scaffold).
- USDA NASS-style population reporting for the operator's records.

## Out-of-scope use

- NOT for variety / hybrid identification.
- NOT for yield prediction (population is one of several yield drivers).
- NOT for disease / insect-damage assessment.
- NOT a substitute for manual stand counts at the seed-trade-association
  level — accuracy at the high-resolution UAV scale tops out below
  hand-count for V1-V3 corn because the head was trained on V3+ canopies.
- Sub-2.5-cm/px GSD is required (the upstream
  `gsd_too_coarse_for_plant_count` flag blocks the call otherwise).

## Training data

The dataset-format decision (previously `pending`) landed 2026-05-23
under **ADR-0003**:
`docs/adr/ADR-0003-agriculture-plant-counter-dataset-format.md`.

### Synthetic v1 (`plant_counter_synthetic_v1`)

- **Generator**: `scripts/generate_agriculture_plant_counter_synthetic_dataset.py`
  (deterministic seed = 42; platform-owner copyright).
- **Scale**: 800 train + 200 val per-tile `.npz` files at
  `ml/training/agriculture/data/plant_counter_synthetic_v1/{train,val}/`
  with 256×256 spatial size.
- **Per-tile contract**:
  - `input`          — float32[3, H, W] RGB in [0, 1] (channel order
    `(red, green, blue)`, matching the inference adapter's per-band dict).
  - `density`        — float32[1, H, W] sum of normalised 2D Gaussians
    at each plant centroid (σ = 4 px).
  - `plant_count_gt` — int64 scalar. Per-tile invariant:
    `round(sum(density)) == plant_count_gt`.
- **Plant-count distribution**: log-normal (`mean_log = 3.5`,
  `sigma_log = 0.8`) clamped to `[0, 200]` — matches real-world
  per-tile density variance (median 30-80 plants, long tail to ~200).
- **License posture**: platform-owner copyright; in-repo generator;
  deterministic seed = full provenance. See
  `compliance/frameworks/intellectual_property.md` §4.2 row.
- **Honest scope**: synthetic tiles are green ellipses on a soil
  background — they do not carry real lighting / soil-texture /
  row-geometry / weed / lodging variance. Synthetic-only training
  reaches `-candidate` stage only — `-shadow` / `-prod` require
  real labelled UAV captures.

### Real-data candidates (future, under license review)

The real-data candidate roster + selection criteria + integration plan
have been authored under **ADR-0005**:
`docs/adr/ADR-0005-agriculture-plant-counter-real-data-adoption.md`
(`Status: Proposed`, 2026-05-23). The ADR enumerates seven candidate
datasets:

- **Agriculture-Vision** (Intelinair Inc. / UIUC) — research-only by
  default per Intelinair's Terms of Use; commercial use requires a
  per-engagement license agreement. **Note**: prior IP framework §4.2
  attribution as "UMN / Intelinair" is corrected by ADR-0005 — the
  dataset is UIUC / Intelinair affiliated per the 2026-05-23 WebSearch
  verification.
- **TerraSentia derivatives** (EarthSense Inc. / UIUC AIFARMS) — no
  consolidated public dataset distribution; commercial corpora
  proprietary; per-paper academic subsets author-contact-bound.
- **GWHD — Global Wheat Head Detection** (international collaboration)
  — **CC-BY 4.0** verified verbatim against the published Plant
  Phenomics paper. **Cleanest license posture in the roster**; most
  realistic first-adoption candidate for pipeline-validation purposes
  (wheat-only crop coverage — corn / soybean require Candidate 6).
- **TasselNet / MTC / MTDC / MTC-UAV family** (Cao et al., Huazhong
  University of Science and Technology + collaborators) — per-author
  terms; commercial use requires direct author contact (Prof. Zhiguo
  Cao per the TasselNet GitHub README). Maize-tassel-only; appropriate
  for late-season corn, NOT for V3-V8 stand-count.
- **Plant Phenotyping Datasets (PPD) — Aberystwyth + MSU-PID** —
  per-publication terms; primarily controlled-environment imaging
  (UAV-overhead applicability is weak).
- **Per-tenant operator-collected farmer-confidential UAV imagery +
  ground-truth counts** — most-realistic crop-coverage-correct path;
  per-tenant DPA addendum + `farmer_confidential` flow-through; mid-
  sized US-Midwest operator estimate ~15,000-30,000 labelled UAV
  tiles when ground-truth stand counts are collected.
- **Continued synthetic-data augmentation with field-condition domain
  randomisation** (extension of ADR-0003 generator) — fallback only;
  the head stays at `-candidate` regardless of synthetic scale.

**Expected two-stage adoption path** per ADR-0005's first-adoption
analysis: (1) GWHD CC-BY 4.0 as the pipeline-validation real-data
corpus (advances head to a wheat-only `-candidate` real-data-trained
checkpoint matching the IRSAD precedent in ADR-0001); (2) per-tenant
operator-collected (Candidate 6) for crop-coverage correctness
(advances toward `-shadow` for the originating operator's deployment
scope).

### Pending production data plan — GWHD first-adoption (ADR-0006)

The Stage 1 first-adoption decision landed 2026-05-23 under
**ADR-0006**: `docs/adr/ADR-0006-gwhd-adoption.md`
(`Status: Accepted`). ADR-0006 adopts the **Global Wheat Head
Detection (GWHD) dataset** (David et al. 2020; CC-BY 4.0; ~6,000
RGB images at 1024×1024 px / 300,000+ bounding-box annotations
across 11 countries / 44 measurement sessions) as the first
real-data training source per the ADR-0005 framework. The planned
outcome — pending the follow-on training-run workstream — is a
`plant_counter-0.2.0-candidate` checkpoint matching the IRSAD →
`hotspot_unet-0.2.0-candidate` solar precedent: real-data-trained
but **wheat-only** crop coverage and held-out-session (not
held-out-customer-site) validation, so the head stays at
`-candidate` post-adoption. `-shadow` advancement still requires
held-out-customer-site validation per the Eval data section below
+ the cv-ml hard rule on "different site than training data".

**Adapter**: `scripts/adapt_gwhd_to_npz.py` (design spec only at
ADR-0006 publication; follow-on workstream authors the script).
Output schema matches the ADR-0003 contract unchanged — same
`input` / `density` / `plant_count_gt` per-tile `.npz` files; the
training loader composes against GWHD-derived tiles without code
change.

**Attribution requirement (CC-BY 4.0)**: every artefact derived
from GWHD (this card's metrics row when populated; training-run
summaries; customer-facing deliverables when the head reaches
`-prod`) MUST include the David et al. (2020) citation per ADR-0006
Decision section's verbatim attribution paragraph:

> Trained / derived from the Global Wheat Head Detection (GWHD)
> dataset by David et al. (2020). *Global Wheat Head Detection
> (GWHD) dataset: a large and diverse dataset of high resolution
> RGB labelled images to develop and benchmark wheat head
> detection methods*. Plant Phenomics, 2020, Article 3521852.
> DOI 10.34133/2020/3521852. Used under the Creative Commons
> Attribution 4.0 International License (CC BY 4.0).

**Honest scope**: ADR-0005 PROPOSES the framework; ADR-0006 lands
the Stage 1 selection only. GWHD does NOT cover corn / soybean /
specialty crops — Stage 2 per-tenant operator-collected adoption
(ADR-0005 Candidate 6) per a future ADR-0007 is the crop-coverage-
correct path for the US-Midwest priority. Per cv-ml hard rule: no
`-shadow` training run until held-out-customer-site validation
lands. The synthetic-data fallback (the ADR-0003 generator)
continues to compose end-to-end alongside the GWHD-derived corpus
for pipeline-validation purposes.

## Eval data

Held-out site protocol: train on Florida, test on Indiana (or any
geographically disjoint set). The eval harness reports MAE and MAPE on
per-row counts and on aggregated per-acre population.

## Metrics

| Metric                              | TODO  |
| ----------------------------------- | ----- |
| MAE (plants per row)                | TODO  |
| MAPE (plants per row)               | TODO  |
| MAE (population per acre)           | TODO  |
| MAPE (population per acre)          | TODO  |
| Held-out-site MAPE                  | TODO  |

| Slice                              | MAPE |
| ---------------------------------- | ---- |
| corn V3-V5 (BBCH 13-15)            | TODO |
| corn V6-V8 (BBCH 16-18)            | TODO |
| soybean V2-V4                      | TODO |
| 30" row corn                       | TODO |
| 20" row corn                       | TODO |

## Known failure modes

- **Row spacing changes break density-map calibration**: the head's effective
  per-plant kernel was sized at training time for one row spacing; switching
  from 30" rows to 20" rows compresses neighbouring plants below the kernel
  separation and the head fuses them into a single density bump (under-counts).
- **Late-emerged plants underweighted by training distribution**: smaller
  plants project lower density values and slip below the
  `PLANT_DETECTION_MIN_PX` threshold.
- **Lodged plants undercounted**: tipped-over plants project a horizontal
  shadow rather than a circular canopy; the density head trained on
  upright canopies undercounts.
- **Weed-as-plant overcounts when row mask absent**: without
  `row_polygon_geojson` the whole-tile integration treats every green pixel
  as crop. Operator MUST supply row geometry for production deployment;
  the scaffold falls back to whole-tile integration with a logged warning.
- **Sun-glint on wet canopies**: post-rain captures show specular highlights
  that the density head can mistake for plant centres (over-count).

## Compliance / privacy note

Same `data_classification` carry-through as `crop_stress_segmenter` — the
detection inherits the upstream extraction's classification. Plant-count
data is generally `farmer_confidential` because it informs replant /
seed-spend decisions that are commercially sensitive.

**USDA NASS** stand-count reporting is voluntary for the operator (e.g.
optional contribution to the Agricultural Resource Management Survey).
The platform does NOT auto-publish to NASS. Per-farm submissions to
NASS are protected by CIPSEA (7 U.S.C. § 2276); the platform's
tenant-isolation contract is the operational analogue.

**USDA RMA** (crop insurance) workflows may reference stand-count data
when the operator participates in federal crop insurance programs;
retention for such workflows is typically 7 years from the policy year
per RMA recordkeeping handbook guidance. See
`compliance/audit_log_retention.md`.

USDA NASS stand-count reporting is voluntary for the operator; the
platform does not auto-publish to NASS.

**The `plant_counter-0.1.0-scaffold` row MUST NEVER leave the tenant
boundary.** Backend's publish gate rejects any detection whose
`model_version` stage component equals `"scaffold"`.

## Maintainer / contact

TODO.
