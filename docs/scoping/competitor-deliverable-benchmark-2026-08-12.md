# What a competitor's deliverable actually contains, and what it changes

**Status:** **ANALYSIS, complete.** No code proposed here; it reprioritises two
arcs already scoped and supplies evidence for decisions already owed.
**Date:** 2026-08-12
**Source:** three Zeitview "Module Basic" deliverables for **Ørsted – Permian
Solar**, inspection date 2026-06-17, obtained by the owner from the Zeitview
Insights portal under Ørsted's own account (Report 14 pp, Module Anomaly List
26 pp, Schematic 12 pp).

⚠️ **HANDLING.** The findings are Ørsted's data and the analysis is Zeitview's
work product, whose own terms restrict third-party reliance. **No content from
those files is reproduced in this repo** — this memo cites aggregate figures and
describes structure, which is what a benchmark needs. Treat the PDFs like raw
customer imagery under ADR-0032: they stay off the repo.
⛔ **Do NOT use their anomaly list as training or validation data** without
checking the Ørsted agreement first. Reading a competitor's deliverable to
understand the bar is normal benchmarking; ingesting their labels is not the
same act.

## 1. The headline: they publish NO accuracy figure of any kind

Searched all 52 pages for *accuracy, precision, recall, false positive,
confidence, uncertainty, tolerance, margin of error, detection rate, validated,
verified*. **Zero hits in all three documents.**

This matches the public record: a web survey the same day found peer-reviewed
work reporting F1 up to 98.4% (for module SEGMENTATION, a different task) and
fault-classification accuracies "up to 90%", while the commercial vendors —
Zeitview, Raptor Maps, Above Surveying — publish none. Raptor Maps' public claim
is *"detect high-priority anomalies 99% faster"*, which is a **speed** claim.

⇒ **Uncertainty is managed by DISCLAIMER, not by quantification.** Their terms
run to a full page: no representations or warranties, no guarantee the report
identifies any failure, no guarantee of the absence of risk.

🔑 **The bar the market actually clears is "a defensible process", not "a measured
error rate".** This platform has been holding itself to a standard nobody
publishes against.

## 2. Their fault mix at THIS site reprioritises our detector work

From the report's own anomaly counts (1,958 findings over 115,276 modules
analysed, partial site coverage):

| family | count | share |
|---|---|---|
| Sub-module / diode (incl. half-module, shorted diode) | 1,155 | 59% |
| String outage | 549 | 28% |
| RGB only | 222 | 11% |
| Short circuit | 27 | 1.4% |
| **Hot spot** (incl. multi-cell, parallel) | **5** | **0.26%** |

Overall: **1.51%** of modules carry an IR anomaly. Severity split: 576
"Remediation Recommended" (0.50%), 1,382 "Monitor and Remediate" (1.20%), 0
"Long-term Monitoring".

⭐⭐ **`hotspot_unet` targets 0.26% of what the market leader finds here.** It has
been treated as the critical path since 2026-07-15. The `-prod` `uniform_anomaly`
stack targets string outages — 28% — and the 2026-08-05 finding that the platform
"finds dead strings, not hotspots" reads, against this, as **finding the class
that actually occurs.**

⭐ **And the 10 K floor is vindicated.** Their report states hot spots are
included at *"a temperature differential above 10 degrees Celsius"* — the same
IEC floor. They found 5. The platform's 0-of-39 on operator-marked hotspots,
where measured ΔT was 2.2–8.4 K, is the STANDARD declining them, not the model
failing — and the market leader's own numbers at the same site agree.
⇒ The standing instruction not to lower the ≥10 K bar is correct and now has
external corroboration.

## 3. Three things they do that our gates currently forbid

**(a) Precise counts, no range.** "1736 of 115276, or 1.51%" — no tolerance, no
accuracy tier, no band. Our RTK gate refuses to publish precisely because
*"the anomaly count … must not be delivered to a customer as a precise figure."*
⇒ **The gate blocks us from delivering what the market leader delivers as
standard.** Direct evidence for D-UNGATE2 in
[[ungate-the-deliverable-2026-08-12]].

**(b) Absolute temperatures to 0.1 °C, no uncertainty.** Every anomaly row
carries Peak / Base / Delta Temp (e.g. 56.8 / 53.7 / 3). Their sensor is an
uncooled microbolometer with the same NUC behaviour measured on ours at
**12.74 K peak-to-peak** on a static scene (#646). They state none of it.
⇒ Our ±6.5 K is *more* honest, and shipping it is a positioning choice rather
than an admission. It is also a differentiator worth naming deliberately.

**(c) No GPS coordinates at all.** Location is electrical: Inverter ID /
Combiner ID / Electrical ID / Client ID / Stack ID / Position ID — the position
field encodes a row/module offset with a compass sense, e.g.
`<n>[<a>-<b>S,<c>-<d>N]`. (Real identifiers deliberately not reproduced; the
SHAPE is what matters here.) A crew navigates by **asset address**.
⇒ This is exactly the argument [`count-stability-gate-2026-08-03.md`](count-stability-gate-2026-08-03.md) already
made — *"locatability does not rest on coordinates … a repair crew navigates by
asset identity and a marked frame, not by walking to a lat/lon"* — and the market
leader's deliverable is the proof. **The whole RTK-precision anxiety is aimed at
a property the deliverable does not need to carry.**

## 4. What they have that we do not

Recorded so this memo is not one-sided:

* **A richer taxonomy**: short circuit, tracker anomaly, RGB-only, half-module,
  double-half-sub-module, suspected shorted diode(s). Ours has classes but not
  this granularity, and the sub-module family is 59% of their findings.
* **An RGB anomaly channel alongside IR** — 222 RGB-only findings, 11%. We use
  RGB only as a rejection gate (glint/dirt), never as a detection source.
* **Electrical addressing** — inverter/combiner/stack/position. We emit
  `frame_key:module_key`, which is frame-local and not an asset address.
  🔴 This is the single largest deliverable-quality gap.
* **A warranty-claim upsell** tied to sub-module anomalies "likely eligible for
  warranty replacement" — a product line attached to the 59% class.
* **Membership of the "Best Practices Mark for Solar Aerial Thermography"**, a
  third-party quality seal. Worth investigating as a credential, since the market
  evidently substitutes process marks for measured accuracy.

## Consequences

1. **Reprioritise the detector arc.** `hotspot_unet` reaching `-prod` should stop
   being described as the critical path; at this site it addresses 0.26% of
   findings. Sub-module/diode detection (59%) and electrical addressing are worth
   more than hotspot recall.
2. **#647 gets stronger.** Both gates it challenges block behaviour the market
   leader performs as standard.
3. **The honesty features are a POSITION, not a handicap** — ±6.5 K bands,
   withheld-and-named findings, count ranges. No competitor publishes any of it.
   That is a sales argument if stated deliberately, and an unexplained oddity if
   not.

## Open questions

1. **Is electrical addressing reachable?** It needs an as-built string map from
   the customer. Ørsted evidently supplies one to Zeitview — their rows carry a
   populated client-side combiner/LBD identifier — so **the data exists and is
   already being shared with a vendor**. Scope separately.
2. **Should RGB become a detection source, not just a rejection gate?** 11% of
   their findings are RGB-only.
3. **Is the Best Practices Mark worth pursuing?** Cost and criteria unknown.
