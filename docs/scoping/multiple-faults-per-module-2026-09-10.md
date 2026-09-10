# Can one module carry two faults? — scope

- **Date**: 2026-09-10
- **Status**: scoped, **not built**. Recommendation is to instrument first.
- **Prompted by**: the 10 contested modules withheld from the corrected
  Permian bundle (#834).
- **Related**: [`finding-identity-2026-09-09.md`](finding-identity-2026-09-09.md) (the track is the module),
  ADR-0033.

---

## The question

A module is confirmed as `bypass_diode` on one pass and `multi_cell_hotspot` on
another. Is that a reviewer contradiction, or a module with **two faults** that
the platform cannot express?

## What is true today, measured

**One detection per module, per frame, by construction.** The reduction is
explicit in `ml/inference/solar/thermal/detect.py::_classify_module`:

```python
# One detection per DEFECTIVE MODULE, not per hot blob. Two blobs on one
# module is one defective module; the module is the unit a technician
# actually replaces, and with no RTK (1–3 m GPS error against a 1.13 m
# module) sub-module geometry would be precision we do not have.
best = max(dets, key=lambda d: d.confidence)
```

⭐ **This is a decision with a stated rationale, not an oversight**, and both
halves of the rationale still hold. The module is the repair unit, and the
positioning has not improved — measured on 2026-09-09, track-to-track
separation is p50 0.88 m with 76% of tracks having a neighbour within 1 m.

The single-class assumption is then structural at three levels:

| level | shape |
|---|---|
| head | `hotspot_unet.predict` returns one record **per connected component** |
| reduction | `_classify_module` keeps `max(dets, key=confidence)` — the rest are discarded |
| record | `pattern_hint` is one string; there is no plural class field |
| verdict | `verdict_class: Optional[str]` — a reviewer picks exactly one |

## ⛔ The zero is FORCED, so it is not evidence

Across every site in the repo, **0 of 51,168 modules carry more than one
detection** — including block 072 and 087-seg2, where the `hotspot` and
`uniform` heads both fired.

⛔ **That number cannot mean what it looks like it means.** The pipeline is
incapable of emitting a second detection for a module, so a co-occurring fault
would be invisible whether or not it exists. This is the repo's own signature
pattern: *the failure path produces the value that means "fine"*. Do not cite
"0 of 51,168" as evidence that multi-fault modules are rare.

## The one window we do have shows granularity, not multiplicity

The contested modules are the only place two human judgements about one module
are visible. All 11 fall **inside the hotspot family**:

| pair | n | relationship |
|---|---|---|
| `bypass_diode` (derate 0.333) vs `multi_cell_hotspot` (0.1) | 7 | **hierarchical** — a diode activation *is* a multi-cell warm region, roughly a third of the module |
| `multi_cell_hotspot` (0.1) vs `single_cell_hotspot` (0.05) | 4 | **extent** — how many cells |

**Zero are cross-family.** Not one is `soiling` + `hotspot`, or `glass_crack` +
`diode`, or `pid` + anything — the pairs that would actually be two faults.

⇒ On the evidence available, the observed problem is that **the taxonomy does
not say where one class ends and the next begins**, not that a module cannot
hold two faults. Those need different fixes, and the cheap one addresses 10 of
10 observed cases.

## What the full fix would cost

**Blast radius, measured** — modules reading a single class per detection or
verdict:

```
tnv/screening.py 32 · tnv/ai/tools/classify.py 24 · tnv/verdicts.py 23
tnv/review_queue.py 18 · tnv/classify.py 10 · tnv/label_mapping.py 8
review_adjudication.py 6 · tnv/production_loss.py 5 · tnv/yoy/* 7
tnv/qr.py 4 · tnv/cluster.py 4 · tnv/ai/redact.py 4
```

~160 call sites across 14 modules, plus the review UI, the report templates and
the backend defect schema.

### 🔴 The loss model is the hazard, and it has no guard today

`kw_affected = module_w_dc/1000 * production_derate * affected_module_count`,
summed across findings. **There is no cap on derate anywhere in the repo** — I
grepped for one.

So the moment a module can carry two findings:

```
module_outage (1.0) + soiling (0.02)  ->  102% of that module's output "lost"
bypass_diode (0.333) + single_cell (0.05) + soiling (0.02)  ->  plausible, and
                                                               probably double-counting
                                                               the same physics
```

Derates are **not independent**: a shaded module's hot cell and its shading are
one loss, not two. Summing them inflates the dollar figure — the same class of
defect as #601, where the performance ratio was applied twice and every
delivered report was ~17% low, in the opposite direction.

⛔ Any multi-fault work **must** ship a per-module derate cap and an explicit
combination rule in the same change. Adding the schema first and the cap later
would put an over-stated dollar figure in front of a customer.

## The instrument already exists and is thrown away

`_classify_module` computes `dets` — every connected component in the crop —
and keeps one. **`len(dets)` is exactly the multiplicity signal, and it is
discarded on every crop of every flight.**

Recording it costs one integer field:

* `n_hot_components` on `SolarDetection` (plus its `to_dict` entry — that
  method is an explicit field list, so a field added to the dataclass alone
  never reaches disk);
* nothing else changes: no behaviour, no counts, no customer-facing number.

After one flight the question becomes answerable: *how many modules show two or
more disjoint hot regions, and how far apart are they?* Two components 5 px
apart are one fault; two at opposite ends of a 1.0 × 2.0 m module are the case
this memo is about.

## Recommendation

**Do not build multi-fault support yet. Three steps, in this order.**

1. **Instrument (small).** Record `n_hot_components` and the largest gap
   between components. No behaviour change. This converts a forced zero into a
   real measurement.
2. **Fix the taxonomy (small, and it is what the evidence actually shows).**
   Define the boundary between `bypass_diode` and `multi_cell_hotspot`
   explicitly — a substring-shaped warm region of roughly a third of the module
   is a diode; `multi_cell_hotspot` is a warm region that is *not*
   substring-shaped — and the cell-count boundary between multi- and
   single-cell. Put that sentence in front of the reviewer in
   `contested-modules.html` and in the review panel. This addresses **10 of the
   10** contested modules on block 087.
3. **Revisit multiplicity only when step 1 produces a number**, and only
   together with the derate cap.

### What would change this recommendation

* Step 1 shows a material rate of well-separated multi-component modules.
* A contested pair appears that is genuinely **cross-family** — `soiling` +
  `hotspot`, `glass_crack` + `diode`. One would be enough to reopen this.
* RTK arrives, which removes the "sub-module geometry is precision we do not
  have" half of the original rationale.

⚠️ If the owner reviews the 10 and judges any of them to be *two real faults*,
that is the cross-family signal arriving by a different route, and it reopens
this memo immediately. That is a better instrument than anything in step 1 and
it costs nothing — it is the review they are already doing.
