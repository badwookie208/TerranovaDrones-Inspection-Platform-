# ADR-0034: The visible-crop mapping gets its own provenance stamp

- **Status**: Accepted
- **Date**: 2026-09-05
- **Domain**: `ml/inference/solar/thermal/` — `crop_thumbnails.py`, `record.py`,
  `models/artifact_rejector.py`; `ml/training/solar/thermal/train_artifact_rejector.py`
- **Decision-makers**: Platform owner.
- **Supersedes/amends**: amends the design section of
  `docs/scoping/crop-grid-version-stamp-2026-08-28.md` ("A grid version is not a
  model version"), extending the same reasoning one axis over. Contradicts
  nothing.

## Context

`crop_grid_version` (`ml/inference/solar/thermal/module_crops.py`) answers
exactly one question: **is this `module_key` still valid?** Its three
components — a hand-bumped semver, the per-site module dims, and the per-sortie
GSD calibration — are all THERMAL, and each of them moves `index_in_row`.

Three merged changes moved the **visible** crop without touching any of them:

| PR | change | effect on the RGB crop |
|---|---|---|
| #808 | the mapping used the equidistant (fisheye) projection for rectilinear lenses; for two coaxial rectilinear cameras the tangents cancel, so the exact mapping is a single scale | removed a 4.11% anisotropy |
| #815 | the ratio settled at 3.956 (was 3.94) | ~10 visible px at the frame corner |
| #812 | the two cameras do not fire together — `UTCAtExposure` differs ~150 ms, which at cruise is ~96 visible px | the dominant term |

None of them opened `module_crops.py`. Verified from the commit record, not
assumed: those commits touch `crop_thumbnails.py`, 19 lines of `detect.py`, and
tests. So `crop_grid_version` is **correctly** byte-identical across all three,
and the 1,277 block-087 adjudications remain joinable.

**But the RGB crop is load-bearing in three places, and all three were blind.**

- 13 of the artifact rejector's 54 features are read off it (`r_dirt_all`,
  `r_dirt_centre`, `r_dirt_ring`, `r_dirt_foot`, `r_H_med/sd`, `r_S_med/sd`,
  `r_V_med/sd`, `r_dark`, `r_bright`, `r_tex`), and the shipped
  `artifact_rejector-0.3.0-candidate` was trained entirely on the legacy
  distribution. Its `suppression_threshold` (0.7343) is a live gate.
- `is_specular_reflection` **deletes** a record on it. Measured on 3,065
  pre-filter verdicts: the correction moved its firing rate from **5.77% to
  9.07%**, a 57% increase, on constants tuned for the old mapping.
- `save_bgr_crop` writes the PNG an operator adjudicates against, so it decides
  what a label *means*.

Measured across the change on 415 block-087 crops through the shipped path:
whole-crop dirt fraction **0.2985 → 0.0314**, dirt at the thermal footprint
**0.2489 → 0.0011**. And the same crops' RGB dirt feature went from AUC 0.441 to
0.775 against operator labels — the crop did not merely change, it became
informative (`docs/scoping/rgb-dirt-signal-was-registration-2026-09-05.md`).

Every existing guard reports "same grid". `train_artifact_rejector`'s
`stale_crop_grid` check passes, `tnv/verdicts.py::_same_crop_grid` joins
pre-#812 labels to post-#812 detections as identical, and
`tnv/suppression.py::usable_scores` — written after the 2026-08-20 incident in
which the same 4,286 detections gave a 42% and a 20% suppression rate with
nothing on the record to distinguish them — compares only the MODEL version.

**This is a staleness check that cannot fail, which reads exactly like one that
passed.**

## Decision

Add `visible_mapping_version: Optional[str]` to `SolarDetection`, stamped
**per detection**, and put the CHECK at the boundary the change actually
crosses — a checkpoint's features against the pixels it is served, not the join
key. (What the check then DOES differs per consumer; see the table and the
revision below.)

    viscrop-<semver>+ratio:<r:.4f>+skew:<xmp|none>
    e.g.  viscrop-1.0.0+ratio:3.9560+skew:xmp

Three deliberate properties:

1. **Per-detection, not per-run.** `capture_skew_offset_px` returns `None` on an
   unreadable XMP and `warp_visible_to_crop` then leaves the mapping
   uncorrected. Measured on this flight: **165 of 3,638 frames (4.5%) resolve no
   `_V` sibling at all**, because the visible exposure leads by ~150 ms and the
   pair straddles a clock second, so the filename index matches and the
   timestamp does not. A run genuinely contains both mappings, and a run-level
   stamp would claim a uniformity that does not exist.
2. **`skew:none` is written, never omitted.** The opposite of the `+gsd:` rule,
   and for a different underlying situation: there, absence means "byte-identical
   to before the component existed"; here the two states are two mappings ~96
   visible px apart.
3. **A missing stamp resolves to `PRE_STAMP_VISIBLE_MAPPING`, never to "matches
   current"** — the rule `tnv/verdicts.py` already applies to a missing
   `crop_grid_version`. Every checkpoint and record that exists today is
   unstamped *and* was in fact produced under the old mapping, so absence is not
   ambiguity, it is the answer.

**Enforcement, per consumer, in the direction that does not cost a finding:**

| consumer | on mismatch | why |
|---|---|---|
| `ArtifactRejector.from_pretrained` | **report and score anyway**, `visible_mapping_stale=True` | See the revision below — refusing was the first cut and the magnitude did not justify it. |
| `train_artifact_rejector.build_dataset` | **`raise SystemExit`** | A corpus mixing two mappings gives the 13 RGB columns two meanings at once and nothing downstream could detect it. |
| `tnv/verdicts`, `tnv/screening`, the rekey script | **nothing** | Not an identity change. Refusing these would burn labels to protect a key the mapping never moved. |

The load-time check compares only the **code half** (`viscrop-<semver>+ratio:`),
because the `+skew:` half varies frame by frame and comparing the full string
would make every checkpoint refuse — a guard that always fires is as useless as
one that never does.

## Revision, same day: the rejector REPORTS instead of refusing

The first cut of this ADR had `from_pretrained` refuse on a mismatch, and the
owner approved it on the argument that suppression going inert costs zero
deliveries today. **Then the drift was measured, and it does not justify the
remedy.** Over 1,336 detections across 189 frames, both mappings, identical
thermal crops and record fields:

| quantity | measured |
|---|---|
| AUC cost of dropping ALL 13 RGB features | **0.004-0.009** (0.9637 → 0.9548) |
| threshold decisions that flip | **4.4%** — 33 up, 26 down |
| net change in suppressed rate | **+0.5 pp, 95% CI [-0.7, +1.7]** |
| discrimination on labelled rows | 0.9679 → 0.9649 |

The flips concentrate 0.02-0.05 from the threshold and net to zero. The 41
thermal and record features already carry what the RGB block contributes.

Against that, refusing removes a gate that suppresses ~68% of detections **and**
reverts the review queue to |ΔT| order, which the 500 block-087 adjudications
measured as *anti*-predictive (AUC 0.337). And the replacement cannot exist yet:
a retrained checkpoint gets no `suppression_threshold` until the evaluation
holdout has a non-empty adjudicated prefix, which is owner time rather than
compute. "Inert" would not have been a short state.

⇒ **The guard reports.** `visible_mapping_stale` is exposed on the instance and
logged at ERROR with the numbers and the exit condition, and every record
carries its own `visible_mapping_version`, so which mapping produced any given
score stays recoverable after the fact.

⛔ **The TRAINER keeps its hard gate.** A corpus that MIXES two mappings is a
different thing from a model served one it did not train on: the 13 columns
would mean two things at once within a single fit, and no downstream check
could see it.

🔑 **What did not soften is the READING.** A missing stamp still resolves to
the pre-#812 mapping, never to "matches whatever is running". Softening the
consequence while also softening the detection would have produced a guard that
quietly stops noticing — the check that cannot fail, wearing a different hat.

## Consequences

**Suppression keeps running, with its staleness stated.** `artifact_rejector-0.3.0-candidate`
carries no stamp, so it loads flagged `visible_mapping_stale=True` from the
moment this ships.

**Context on the blast radius either way: zero deliveries today.** Only one site
on disk carries any `artifact_score` at all — `permian-block087-2026-08-11`,
9,131 of 9,131 — and it delivers **0** anomalies, because the hotspot head is
`-candidate` and everything is withheld by publishability.

**No re-key, no migration, no frames drive, and none of the 1,251 stamped
adjudications invalidated.**

**What it does not fix.** The 1,277 existing labels were recorded against
legacy-mapping crops. That is a real fact about label quality and this stamp
makes it *visible*, not *false*. The crops those labels were made against are
preserved (`analysis.prererun-20260901T023104Z/` for 710 of them, and
`analysis.pre-viscrop-legacy-crops/` for the 446 that existed nowhere else).

## Alternatives considered

**(a) Add an RGB component to `crop_grid_version`.** Rejected. Measured cost:
**1,251 of 1,277 adjudications**, for a change that re-keys zero modules. And it
is not merely expensive, it is unavailable — `verdicts.may_carry_across_grid`
requires an identical `_grid_tail`, and the tail is *defined* as the identity
half, so a content-only quantity cannot live there. Routing it through the
semver instead requires a `CONTENT_ONLY_GRID_TRANSITIONS` entry plus a
`content_invariant_through` stamp on each row, which is 0 of 1,277 and whose
retained-band proof concerns the thermal inset and has no meaning for an RGB
shift.

**(b) A general `crop_content_version`.** Rejected as scoped, adopted as
narrowed. "Content" over-claims: `MODULE_CROP_DEPTH_INSET_FRAC` also changes
crop content and already lives in `crop_grid_version`'s semver, so two stamps
both claiming "content" would drift apart. The field names the *visible
mapping* specifically.

**(c) Checkpoint metadata only.** Rejected standalone, adopted as the
enforcement half. The trainer reads `rgb_thumbnail` PNGs written by *past* runs;
only a stamp on the record can say which mapping wrote them.

**(d) Extend `artifact_rejector_version`.** Rejected. It names the model; the
mapping is an input, and three non-rejector consumers depend on it.

**(e) Warn and continue.** Rejected on the first pass, then **ADOPTED** the
same day once the drift was measured — see the revision above. The objection
that carried it initially is `tnv/suppression.py`'s own: *"suppressed findings
are not shown to anyone, so a gate that is too aggressive looks exactly like a
clean site."* That remains true; what the measurement changed is that the drift
is 4.4% of decisions netting to zero, so the invisible failure being guarded
against is smaller than the visible capability the guard removed. ⚠️ Warn-and-
continue is the pattern this project has been bitten by, so it is adopted here
ONLY with a number attached, an exit condition in the message, and the state
exposed as a field rather than left in a log.

## Forward work, not in this ADR

- Retrain the rejector to `0.4.0` on post-#812 crops and re-derive
  `suppression_threshold` on the holdout. Blocked on the owner's pending
  adjudications.
- `is_specular_reflection`'s delete authority — see
  `docs/scoping/rgb-dirt-signal-was-registration-2026-09-05.md`.
- `_visible_features` imports the six `_GROUND_*` constants from module globals
  at call time, so editing one changes every score with no version change.
  Hashing them into the stamped version closes the same class at low cost.
- `fabricated_mask` inverse-maps against the THERMAL frame bounds only; there is
  no visible-side equivalent, so replicated visible pixels count as real.
