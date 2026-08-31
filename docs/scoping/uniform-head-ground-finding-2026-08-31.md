# All six block-087 module-outage findings are hot ground

**Status:** 🔴 **MEASURED.** Both controls passed. No code changed yet.
**Date:** 2026-08-31
**Domain:** `ml/inference/solar/thermal/uniform_anomaly.py`,
`ml/inference/solar/thermal/models/artifact_rejector.py`, `tnv/suppression.py`
**Prompted by:** a commercial question — two customers waiting on 200 MW, and
"can I hand them a product they can rely on".

## The finding

Block 087 produced six `module_outage` findings (three on the base sortie, three
on seg2). **All six are hot ground between panel rows, not module outages.**

A real outage means the PANEL surface runs hot. Measured against every other
panel pixel in the same frame:

    id          modules   PANEL excess   non-panel excess   box is % panel
    29bc764d       11        -2.40 K         +4.85 K            22.9%
    d16efdfc       10        -0.64 K         +8.45 K            13.0%
    38504be2        9        -0.64 K         +9.10 K            20.9%
    5c8ee090       15        +0.00 K         +8.46 K            33.0%
    dbccaabd       10        +1.27 K         +9.63 K            21.9%
    98e20ae4        9        -0.64 K         +8.46 K            30.1%

    panel excess across all six: median -0.64 K, max +1.27 K

⇒ The boxed panels are **not warmer than other panels**. Every one of the
5–10 K of excess lives OFF-panel. Each box is only **13–33% panel**.

### The instrument was tested before the result was believed

Two earlier attempts at this shape of measurement failed their controls (an
Otsu mask that did not correlate with the segmenter's; a wrong premise about
what non-panel pixels inside an inset crop are). So both controls ran first:

* **C1 — does the mask find panels?** Production `ModuleSegmenter`, not a
  hand-rolled threshold. Panel 53.4 °C vs non-panel 60.2 °C, and 54.1 vs 61.3.
  Panels cooler than ground. ✅
* **C2 — could the measurement SEE an outage if one were there?** Inject +8 K
  onto the panel pixels inside a box and re-measure. Frame 1 read
  `-2.40 -> +5.60`; frame 2 `0.00 -> +8.00`. Both exactly +8.00 shifted. ✅

**A null result is a claim about the instrument.** This instrument moves when a
signal is present, and did not move on the real data.

## 🔑 The mechanism, and it is structural

`uniform_anomaly.py:684-687` builds the cluster's `pixel_polygon` as the
**bounding box over every same-frame observation**:

    xs = [x for m in same_frame for x, _ in m.pixel_box]
    ys = [y for m in same_frame for _, y in m.pixel_box]
    pixel_polygon = [(min(xs), min(ys)), (max(xs), min(ys)), ...]

Modules in a cluster are scattered across rows, so the min/max extent
necessarily **engulfs the inter-row ground between them**. The 13–33% panel
fill is not an accident of these six findings; it is what the representation
produces. The polygon is the *extent* of the finding, not its *area*.

Two consequences:

* Every downstream consumer that treats `pixel_polygon` as "the defect" — a
  thumbnail crop, an area statistic, a customer-facing overlay — is looking at
  a region that is mostly not panel.
* ⚠️ It also inflates the gold-set recall statistic. A `deadstring` polygon
  spans ~17.7 module boxes and the matcher uses `min(pred, gt)` as the
  denominator, so **any one** flagged module inside it scores a hit. Measured
  separately: a spatially blind flagger at the same 26.4% flag rate scores
  92.2% where the detector scores 92.0%.

## Additional facts worth recording

* **All three findings per sortie come from ONE frame** (`..._0006_T` and
  `..._0001_T`). Six "separate outages" are two frames.
* In frame `0006` the boxes extend **past the frame's left edge** (negative x),
  so part of each finding is off-image.
* All six carry `confidence: 0.95` — the saturation cap at
  `uniform_anomaly.py:752`. The field is constant and carries no information.
* All six carry `thermal_thumbnail: None`. **There is no image to look at**,
  which is why none had ever been adjudicated.
* ⚠️ Three of them (`29bc764d`, `d16efdfc`, `38504be2`) carry a
  MACHINE-ADJUDICATED note written 2026-08-30 doubting the `module_outage`
  class. That doubt is now supported by measurement — but the note is still not
  an inspector verdict and must not be counted as one.

## ⛔ What this does NOT overturn

**Block 072 stands.** There the head found **4 of 4** operator-marked outage
regions, identified from a ground/air recon on 2026-07-30 *before* any
analysis. That is a genuine independent confirmation, n=4.

The 12 delivered anomalies on block 072-seg2 remain **unverifiable**: only 3 of
12 fall inside a marked region, 9 sit 52–126 m away, and the source frames are
no longer on any drive. They cannot be adjudicated without a re-fly.

⇒ The honest position is not "the uniform head does not work". It is: **it
found the outages a crew already knew about on one block, and on a different
block every one of its findings was ground.**

## Can the artifact rejector score the uniform head?

**As trained, no. But it is not the right tool, and a cheaper one exists.**

* `ArtifactRejector.score()` takes a **feature vector**, not an image, and each
  `ModuleObservation` carries a `pixel_box` (`uniform_anomaly.py:163`). So
  scoring the CONSTITUENT MODULES is mechanically possible — the cluster itself
  has no single crop, but its members do.
* ⛔ The objection that blocks the sub-string emitter applies here too
  (`detect.py:302-308`): the rejector is *"trained exclusively on `hotspot` head
  detections at one site on one flight"*. A uniformly warm module is a
  different population from a localised hotspot, and an out-of-distribution
  score would be **confident nonsense**. `None` is currently treated as KEEP,
  which is the correct fail-open for an unscored finding.

⭐ **The cheaper check needs no model at all: panel fraction of the cluster
polygon.** These six measure 13–33% panel. A finding whose extent is mostly not
panel is not a module outage, whatever its temperature.

⚠️ **A threshold is NOT proposed here, because it cannot be validated.** The
only confirmed-real outages are on block 072, whose frames are gone, so nobody
can measure what panel fraction a TRUE outage produces. Picking a number from
six negatives and no positives would be fitting to one side of the
distribution — the exact error that produced the 92% statistic.

## ⏭️ What would settle it

1. **Re-fly block 072**, or any block with independently known outages
   (customer SCADA / string-level monitoring). Measure panel fraction and panel
   excess on CONFIRMED positives. That is the missing half.
2. **Give uniform findings thumbnails.** They currently have none, which is the
   proximate reason a whole fault class has never been to the field.
3. **Do not ship a uniform finding to a customer until 1 is done.** On the only
   block where its findings could be checked against panel temperature, six of
   six were ground.

## Related

- [`gold-set-block072-2026-08-03.md`](gold-set-block072-2026-08-03.md) — the 4/4 region result, and the 92% recall statistic this finding contextualises.
- [`block087-adjudication-results-2026-08-13.md`](block087-adjudication-results-2026-08-13.md) — 80% of block 087's adjudicated false positives are already `ground`.
- [`multi-site-generalisation-2026-07-30.md`](multi-site-generalisation-2026-07-30.md) — site-specific constants here fail open.

🔑 **The reusable half:** a detector whose output polygon is a BOUNDING BOX over
scattered members will always look like it covers more than it detected, and
every area-based statistic computed from it — recall against large ground-truth
blobs included — inherits that inflation.
