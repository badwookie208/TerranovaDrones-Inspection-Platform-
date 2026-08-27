# The taxonomy promises 15 classes. Real flights produce 4.

**Status:** MEASURED 2026-08-20, across every `analysis/anomalies.json` on disk.
**Origin:** fell out of comparing owner-supplied competitor videos against
`tnv/classify.py`. The videos are the reason anyone looked; the finding is
entirely internal.
**Reads with:** [`submodule-diode-detection-2026-08-12.md`](submodule-diode-detection-2026-08-12.md),
[`competitor-anchors-2026-08-20.md`](competitor-anchors-2026-08-20.md).

## The measurement

Class counts across all real flight sites (block 072, block 087 and its
segments/re-runs):

| class | real detections |
|---|---|
| `warm_cell_monitor` | **35,511** |
| `single_cell_hotspot` | 12,719 |
| `multi_cell_hotspot` | 1,422 |
| `module_outage` | ~36 |

**Never produced by a real flight, ever:**

`bypass_diode` · `substring` · `glass_crack` · `junction_box` · `soiling` ·
`string_outage` · `vegetation_shading` · `pid` · `module_uniform` ·
`string_uniform` · `sub_threshold_warm_cell` · `unclassified`

🔑 Every non-zero count for those comes from exactly two HAND-AUTHORED FIXTURE
sites — `permian-demo-block-a-2026-05-18` and
`acme-energy-permian-block-7-2026-06-15`. They appear there in ones and twos,
which is the tell: a fixture author writing one of each. Filter the fixtures out
and the column is zero.

## 🔴 It is a PRODUCER gap, not a taxonomy gap

`bypass_diode` and `substring` **already exist as classes**. The sub-module arc
has been framed throughout as "the class is missing" — PR-1 asked whether the
class was in the imagery, PR-2a whether the head could see it, PR-2b built an
emitter for it.

The class was never missing. It has been defined, carried through `classify`,
and reachable by the report the whole time. What is missing is anything that
assigns it. Same for `glass_crack`, `junction_box`, `pid` and the rest: the
report can render them, the taxonomy can describe them, and no code path ever
produces one.

⇒ Re-read the arc's framing before PR-2c. "Add the missing class" and "wire a
producer to an empty class" lead to different designs — the second one starts by
asking why the existing class has no producer, which nobody has asked.

## What the competitor comparison adds

Scopito ships `Diode` and `Cracked glass` as first-class annotation types and
their demo report's summary singles out diodes. The Drone Life names diode
multis, short circuits, cracking, shading and string outages in one 7.5 MW
report.

⇒ **The classes competitors lead with are precisely the ones our real runs never
emit.** A customer comparing deliverables sees six fault types named on one and
three on the other. That is a product gap visible from outside, not an internal
tidiness problem.

## 🔴 And the dominant class is the unlabelled one

`warm_cell_monitor` is **35,511 detections — about 70% of everything this
platform has ever found on a real flight**. It is deprioritised in
`queue_sort_key` by design, so it sorts last in every review queue. **Zero of
those 35,511 have ever been adjudicated.**

Set beside The Drone Life's largest single dollar line being `Cell Multi Low` —
a LOW-severity multi-cell class, $8,001 of a $21,423 total — there are now two
independent reasons to think the monitor tier is not the low-value tail it is
treated as.

The 200-item monitor-tier queue built 2026-08-20 is the instrument. It was
scoped to fix the suppression threshold's blind spot; it also answers whether
70% of our output is worth money.

## ⚠️ What this does NOT establish

Some absences are probably real. Permian is desert — `vegetation_shading` should
be rare. A site where `module_outage` fires may legitimately not show
`string_outage`. `pid` is a slow degradation mode a 2019-built site may simply
not have yet.

**But eleven classes at exactly zero across every real flight is not a site
characteristic.** Individually each absence is arguable; collectively they say
the detector produces three things and the taxonomy promises fifteen.

Nor does this say the missing classes are PRESENT in the imagery. PR-1 showed
sub-string geometry is (at ~1.26%, itself a lower bound). Nobody has looked for
cracked glass, junction-box faults or PID at all.

## Next

1. **Adjudicate the monitor tier** — the queue is loaded. Highest information per
   verdict of anything currently possible.
2. **Before PR-2c, ask the producer question.** Why does `substring` have no
   producer? If the answer is "nothing was ever written", the emitter is right.
   If a producer exists somewhere and never fires, that is a different bug.
3. **Do not add classes.** The taxonomy is not short of names.
