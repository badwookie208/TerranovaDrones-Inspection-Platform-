# 4.5% of frames had no visible sibling, and the filename timestamp is not the capture time

**Status:** ✅ **MEASURED AND FIXED, 2026-09-05.** 165 of 3,638 frames recovered;
unresolved is now 0.00%.
**Domain:** `ml/inference/solar/thermal/crop_thumbnails.py::resolve_visible_frame_path`
and `resolve_visible_frame`.
**Prompted by:** an open item from [`rgb-dirt-signal-was-registration-2026-09-05.md`](rgb-dirt-signal-was-registration-2026-09-05.md).

---

## The defect

Both resolvers found the M3T's visible sibling by `str.replace("_T.JPG",
"_V.JPG")` on the raw path. The two cameras do not fire together (~150 ms), so a
pair whose filename stamps land either side of a clock tick differs in the
TIMESTAMP field while the 4-digit frame index still matches:

    DJI_20260811141936_0009_T.JPG
    DJI_20260811141935_0009_V.JPG    <- same index, one second earlier

Measured across all three block-087 sorties:

    sortie 087a   T=1372  exact-name miss =  61  (4.4%)
    sortie 087b   T=1834  exact-name miss =  76  (4.1%)
    sortie 087c   T= 432  exact-name miss =  28  (6.5%)
    -------------------------------------------------
    total         T=3638                  = 165  (4.54%)

Every one has **exactly one** index candidate; no sortie contains a duplicate
`_V` index; true deltas are **−1 s on 163 and +1 s on 2**.

## 🔴 What it actually cost, which is worse than "no RGB crop"

My first draft of this memo said those frames got no colour crop and the gates
failed open. **That is the behaviour after this morning's guard, not the
behaviour that produced everything on disk.** Until 2026-09-05 the resolver
looped over three case variants:

    for a, b in (("_T.JPG","_V.JPG"), ("_t.jpg","_v.jpg"), ("_T.jpg","_V.jpg")):
        swapped = ps.replace(a, b)
        if Path(swapped).is_file(): ...

Pass 1 builds the correct `_V` path, which does not exist for these 165. Pass 2
is a **no-op** on an uppercase path, so `swapped == ps` — the THERMAL file,
which does exist — and `cv2.imread` returns the DJI **palette render**.

⇒ **The no-op-`replace` bug and the missing-sibling bug are not two bugs. They
are one event.** The no-op could only ever fire on exactly the frames where the
exact name missed. [`rgb-dirt-signal-was-registration-2026-09-05.md`](rgb-dirt-signal-was-registration-2026-09-05.md) recorded the
symptom in its item 5 ("82 adjudicated crops are a blurred false-colour teal
image... the writer of those PNGs has not been traced") and fixed the cause in
its item 6, without connecting them. This is the trace.

Measured on the live corpus:

    detections from the 165 frames            435 of 9,131
    ...carrying an rgb_thumbnail              435   (not one is null)
    HSV median of those crops                 H 57.0  S 177.0   <- teal
    HSV median of all other crops             H 115.0 S  44.0   <- blue glass

So the gates did **not** fail open and the rejector's 13 RGB features were
**not** NaN. Both gates voted on a false-colour rendering of the very thermal
image they exist to be independent of, and `r_dirt_*` read a confident value
from it.

### ⚠️ And 101 operator adjudications were made against those crops

| | n | confirmed |
|---|---|---|
| adjudicated on a TEAL crop | **101** | **29.7%** |
| adjudicated on a real RGB crop | 1,055 | **40.5%** |

**8.7% of the resolvable labels**, shifted hard toward rejection — the direction
you would predict for a reviewer who cannot see the colour photo but is shown
something that looks like one. Those labels are the artifact rejector's training
data and the basis of `suppression_threshold`. ⛔ Nothing in the trainer can
identify them: `visible_mapping_version` is `None` on these records exactly as
it is on the clean ones. They are identifiable only by joining
`source_frame_name` against the card, which is what the table above does.

⏭️ **Owner decision, not a code change:** whether to re-adjudicate those 101.
They are now recoverable — the crops can be re-cut correctly with this fix, and
the detections carry `source_frame_name`.

## The confirmation the filenames cannot give

`capture_skew_from_xmp` reads `drone-dji:UTCAtExposure` from both files. On the
index-matched fallback pairs:

    DJI_..._0009_T + DJI_..._0009_V (1 s earlier)   dt_s = 0.137
    DJI_..._0019_T + DJI_..._0019_V (1 s earlier)   dt_s = 0.155
    exact-name control                              dt_s = 0.141

Indistinguishable. These are genuinely the right partners, established from the
exposure metadata rather than from the naming heuristic being tested.

## 🔑 The reusable finding: the filename stamp is NOT the exposure time

The visible file is stamped **one second EARLIER** in its filename while its XMP
`UTCAtExposure` is **~150 ms LATER**. Filename order and exposure order
disagree, so the filename timestamp is some other event — a trigger or a write —
and **must never be used as a capture time**. That is why the fallback's time
rail is a loose ±2 s plausibility bound and not an attempt to model the 150 ms
offset: tightening it toward the real separation would be a false precision
built on a field that does not mean what it looks like.

## ⚠️ A trap in the measurement, recorded because it nearly became a feature

The first pass computed the delta by subtracting the raw `YYYYMMDDHHMMSS`
integers. A minute rollover then reads as 41 seconds:

    20260811144100 - 20260811144059 = 41      (actually 1 second)

Three frames appeared to be pairings 41 s apart — ~178 m at cruise — and looked
exactly like the fabricated-pair case a guard would be needed for. They were
ordinary one-second straddles. **A rail was very nearly built against an
artifact of my own arithmetic.** Compare parsed TIMES, never the digits. Pinned
by `test_a_MINUTE_rollover_is_one_second_not_forty_one`.

## The fix

Exact name first, unchanged — it is the pairing the camera itself asserted and
it covers 3,473 of 3,638. On a miss, fall back to the frame INDEX within the
same directory, behind two rails:

* **exactly one candidate**, refused rather than tie-broken. A wrong pairing is
  strictly worse than a missing one: it produces a confidently incorrect RGB
  crop that both gates vote on and an operator adjudicates against, where a
  missing one merely fails open and is visible as an absence. Measured cost of
  refusing: zero — 0 of 165 were ambiguous.
* **filename timestamps within ±2 s**, to reject a pairing from a different pass
  over the array.

The per-directory index is cached, and every hit is re-checked with `is_file()`
so a stale entry can only cause a miss, never a path that is gone. ⛔ An
`OSError` while listing is **not** cached as an empty directory — that would
turn a pulled card into a measured absence for every subsequent frame.

**Result: 3,473 exact + 165 index = 3,638. Unresolved 0.00%.**

## Two things fixed alongside, in the same causal chain

**`resolve_visible_frame` now DELEGATES to `resolve_visible_frame_path`.** The
two resolved the sibling independently and drifted: the no-op-`replace` guard
was earned in one and never back-ported, so a `_T.jpg` path handed the THERMAL
file to every RGB gate as its own visible sibling (fixed earlier the same day).
Copying the guard fixed that instance and left the shape intact — this fallback
would have had to be written twice for the same reason.

**The two ways a frame silently loses its RGB are now counted** into
`gate_counts`: `frames_without_visible_sibling` and
`frames_without_capture_skew`. A run that mixes corrected and uncorrected frames
must be able to say so. ⚠️ `reflection_deleted` was also renamed to
`flagged_reflection_kept` — after #771 that key asserted a deletion that no
longer happens.

## What this does NOT claim

⛔ **Recovering the crop does not make it well registered.** These 165 frames now
get the same treatment as the other 3,473, which post-#812 is ~11 px of residual
offset rather than ~96. Better, not perfect.

⛔ **And it does not repair a single artifact already written.** The 435 records
and the 101 adjudications above are on disk and unchanged. Code fixes the next
run; it does not fix the last one.

⚠️ **Every measurement in this arc taken before today excluded these frames** —
they show up as `no_visible_or_skew` skips in the workbench harnesses (1, 7 and
13 frames across the three runs). The exclusion is arbitrary with respect to
every effect measured, so no conclusion changes, but the n's were slightly
smaller than stated.

⚠️ **Workbench scripts still do the raw string swap** (`ratio_sweep.py` and
others) and will silently skip these frames. They are scratch instruments, not
the pipeline; anything that becomes load-bearing should go through the resolver.
