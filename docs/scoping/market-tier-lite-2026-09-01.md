# The tier we can actually sell already exists, and it has a name

**Status:** 🟢 **RESEARCHED, cited.** Two claims in a prior memo REFUTED.
**Date:** 2026-09-01
**Domain:** product scope, `tnv/screening.py`, `docs/scoping/competitor-*`
**Prompted by:** "how are other companies able to do a site without RTK?"

## ⭐⭐ The finding

**SiteMark sells "Thermography Lite": 15 cm GSD, photo-based only (never
orthomosaic), no RTK, no GCPs — with the detected class list restricted BY
PRODUCT DEFINITION to, verbatim:**

> *"Module (open circuit) · String, Combiner Box, Inverter level anomalies ·
> Malfunctioning trackers · Missing modules"*

([Solar Thermography vs Pro](https://support.sitemark.com/en/articles/4315821-solar-thermography-vs-solar-thermography-pro))

That is **precisely what our `-prod` `uniform_anomaly` stack finds**, and
precisely what the measured 103-of-115 sub-module miss excludes us from.

⇒ **A named, sold, reduced-taxonomy tier already exists in this market.** We do
not have to invent the category, and we do not have to apologise for it. We have
to name the tier and refuse the classes outside it — which
[`screening.py`](../../tnv/screening.py)'s no-count / no-dollar gate already
does structurally.

## ⛔ Two claims in the prior benchmark are REFUTED

[`competitor-deliverable-benchmark-2026-08-12.md`](competitor-deliverable-benchmark-2026-08-12.md) says the vendors "publish none"
of accuracy, and "±6.5 K … No competitor publishes any of it". Both wrong, and
they cut in opposite directions:

* **Zeitview DOES publish detection metrics.** Five Zeitview employees, arXiv
  March 2025, production pipeline over 6,155 North American farms: table
  detection **mIoU 97.9%** on a geographically split test set, panel detection
  **mAP@75 83.3%**, anomaly detection **Precision@50 81.6 / 85.0 / 89.8%**
  (YOLOv5 S/M/L). ([arXiv:2503.02128](https://arxiv.org/abs/2503.02128))
* **SiteMark DOES publish temperature uncertainty** — "about 0.5 ℃ … on the
  relative ones … and up to 5 ℃ in absolute temperatures".
  ([Solar FAQ](https://support.sitemark.com/en/articles/3798565-frequently-asked-questions-solar))

⚠️ Do NOT compare Zeitview's 89.8% to our 73.3%. Theirs is `Precision@50`
(IoU-0.5 box matching) from a detector trained on thousands of sites; ours is
top-150 tier precision on an n=392 holdout, and the model card explicitly
forbids quoting it for a whole run. Different axes.

## ⭐⭐ But the asymmetry we have is the asymmetry they have

**Zeitview publishes precision and reports NO RECALL, for any of three models.**
Raptor Maps' 373 GW report contains zero occurrences of "recall", "false
positive", "validation" or "ground truth". SiteMark publishes no detection
accuracy at all.

⇒ **Nobody in this market publishes recall or a false-alarm rate.** The
industry's answer to uncertainty is a disclaimer plus a human analyst in the
loop. Our "no measured false-alarm rate" is the MARKET NORM, not a
disqualifier — and unlike theirs, our silence covers a measurement we actually
took.

🔑 **Their silence is a marketing choice. Ours is a number we own.** That is an
asset only if stated as scoped: saying "we publish our numbers" invites "so
what's your recall?", and the answer is 103 of 115 sub-module cases with no
detection at all. Have that ready before the sentence leaves the building.

## Three things this reframes

**1. RTK is not a gate — second independent confirmation.** No thermography
product from SiteMark, Raptor Maps or Zeitview requires RTK or GCPs. SiteMark's
own RTK article is scoped to engineering/volumetric work and states non-RTK is
"at the metre level rather than the centimetre level". Raptor Maps' data
requirements contain zero occurrences of "accuracy", "RTK", "GCP" or "position".
See [`frame-offset-refuted-2026-09-01.md`](frame-offset-refuted-2026-09-01.md).

**2. Our IEC irradiance gate is a SALEABLE ADD-ON, not a cost** — and the
market precedent is STRONGER than first written. SiteMark sells the measurement
as a paid add-on: *"Irradiance product add-on: assurance that the data is
acquired at 600 W/m², verified using a handheld device"*
([Thermography vs Pro](https://support.sitemark.com/en/articles/4315821-solar-thermography-vs-solar-thermography-pro)).

⚠️ **CORRECTED same day.** This section first said SiteMark "publishes its own
IEC non-compliance". They do better than that: they **sell IEC conformance as an
upgrade tier**, pricing thermal GSD at *"5.5cm per pixel at panel level, 3cm if
doing an IEC or Commissioning inspection, or 15cm when doing Thermography
Lite"*, and their blog offers *"fly at 23 meters to comply with the 3cm/pix
resolution"*. **They name IEC and Commissioning in the same breath** — which
validates the wedge rather than merely leaving room for it.

⛔ **AND DO NOT BUILD A SALES LINE ON "they use satellite, we measure".** Their
own two pages contradict each other: the blog says *"Sitemark uses satellite data
from Solargis or onsite pyranometer data"*, the weather article says *"Weather
data from satellite sources is not supported yet."* Build on the uncontested
fact instead: **they charge extra for the handheld measurement; we take it on
every flight.**

**3. The money column is an ORDINAL, and the market says so out loud.** SiteMark
on its own loss figures: they "should not be used to predict accurate energy
gains"; they are "typically quite accurate, *relatively speaking*, allowing you
to prioritize anomalies with respect to each other".
([loss estimation](https://support.sitemark.com/en/articles/5664646-anomaly-loss-estimation))
⇒ A direct endorsement of the screening product's shape: rank, do not total.

## ⚠️ The strongest case against reading this optimistically

**Thermography Lite is an upsell floor inside a full portfolio, not a standalone
business.** SiteMark can sell it because the customer knows Pro exists behind it
and can be bought next month; the tier's credibility is borrowed from the full
product. We would be selling the floor tier with nothing behind it, from one
validated site, with no second-site transfer evidence.

A customer buying "we find string, combiner, inverter and tracker faults" from a
solo operator cannot distinguish a deliberate scope from an inability — and the
honest disclosure that makes it defensible ("we do not detect sub-module or
diode faults") is the same disclosure that tells them their 59%-of-findings
class is uncovered. That is a hard sale and it may not close.

**The trigger that changes it: a second real site, flown and adjudicated.**
Contrast polarity confirmed and the ground gate re-measured at site #2. Not
another memo. [`multi-site-generalisation-2026-07-30.md`](multi-site-generalisation-2026-07-30.md) records that
site-specific constants fail open.

## Where our address sits

    Zeitview           electrical only, NO coordinates      29[2-5N]
    Raptor Maps        coords + module-level electrical     row/string/module
                       (electrical needs customer as-builts)
    SiteMark           coords by default; grid index is a   west-to-east grid
                       PAID ADD-ON                          (geometric)
    ours (#788)        12A072 / LBD06 - 21 strings, 588 modules, landing 17

Above SiteMark's default, below Raptor Maps' ceiling, level with the standard
grid tier — except ours is **electrical rather than geometric**, which is the
harder and more useful axis. ⚠️ But note the direction of travel: two of three
converge on west-to-east GEOMETRIC grids. An electrical address is defensible;
it is not the market default.

## Not published by anyone

**Pricing.** All three are contact-us. Third-party figures exist and should be
discarded — that is exactly the shape of the withdrawn anchor in
[`competitor-anchors-2026-08-20.md`](competitor-anchors-2026-08-20.md).

## ⏭️ Open, for the owner

1. **Publish a recall figure nobody else publishes?** We can, and the industry
   cannot shame us for it. But 103/115 in a sales context is unprecedented here
   and its commercial effect is unknown. `pricing` and `legal` both have standing.
2. **Price the measured-irradiance IEC gate as an add-on.**
3. **Verify SiteMark's anomaly reference string** before benchmarking ours
   against it — the format is in an image the research could not read.
4. ⭐ **Ask the customer whether a digitised site model already exists.** Ørsted
   supplies a string map to Zeitview. If it exists, module-level addressing is an
   ingest problem, not a research problem.

🔑 **The reusable half.** Two claims in a four-week-old memo were refuted by
twenty minutes of reading the vendors' own help centres. Competitor facts decay
and are cheap to re-check — **re-read the source before quoting a competitor
claim in a decision**, the same way a threshold's justifying measurement gets
re-run when the quantity changes.
