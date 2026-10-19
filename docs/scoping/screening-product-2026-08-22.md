# A screening deliverable — selling precision instead of completeness

**Status:** BUILT and shipped (Permian 087, Issues 1–2). D-SP2 decided 2026-08-23 (`outbox/`, ADR-0035). **D-SP1 decided 2026-10-19: screening IS the product**, priced in [`screening-price-2026-10-19.md`](screening-price-2026-10-19.md) ($60 / MW flown per scan, min $2,800, no platform fee).
**Date:** 2026-08-22
**Origin:** owner asked how close the platform is to a customer deliverable.
**Reads with:** `ml/cards/solar/thermal/artifact_rejector.md` (the limits this
rests on), [`count-stability-gate-2026-08-03.md`](count-stability-gate-2026-08-03.md), [`submodule-diode-detection-2026-08-12.md`](submodule-diode-detection-2026-08-12.md).

## The problem this exists to route around

The platform is complete everywhere except the thing it sells. On block 087
sortie 1 — the most recent real flight:

| | |
|---|---|
| detections found | **5,837** |
| headline a report would print | **3 findings** |
| production-loss dollar figure | **$764/yr** (see correction below) |
| count stability (band fraction) | **0.417 / 0.581 / 0.644** across three sorties |

Two gates block delivery: a `-candidate` extractor (Tuesday's flight can clear
it) and the no-RTK count-instability gate.

## ⚠️ Correction, 2026-08-22 — this memo said the dollar figure was `None`

It is not. `analysis/summary.json` carries **`annual_revenue_loss_usd: 764.0`**
(max 3083.0) and renders the headline *"3 anomalies identified… Estimated annual
revenue loss $764 at the modeled tariff of $0.035/kWh."* Every one of the 5,837
records carries a non-null `annual_loss_usd`.

The original claim came from reading `production_loss.annual_loss_usd` — a key
path that does not exist at that level — and treating the resulting `None` as
"no figure is produced". Absence at the place I looked, read as absence.

🔴 **This inverts one of the memo's requirements.** "Never claim a dollar figure"
is NOT a property the pipeline has; the pipeline **emits one by default**. It is
therefore a MECHANISM someone must build, and a warn-and-continue is not adequate
— the screening render path needs a hard gate that raises when any
`annual_loss_usd` / `annual_revenue_loss_usd` / `affected_kw` field is non-null
on an outbound record. Recorded in "What must be built" below. The detector gate behind them is the
real blocker and is not close.

🔴 **The gap is RECALL, and no amount of adjudication closes it.** 1,275 human
verdicts exist and none can be delivered, because `_is_publishable_model_version`
reads the MODEL's stage, not whether a human confirmed the finding. That looks
like an easy unlock and is not: adjudication guarantees every finding shipped is
real (precision) and says nothing about what was never detected. PR-1 measured
the blindness directly — of 115 modules whose geometry is a contiguous ~1/3 or
~2/3 hot block, **103 produced no detection at all**.

⇒ A report that implies completeness while silently missing most faults is a
*worse* product than no report, not a safer one. That is the whole reason for
this memo.

## What the screening product IS

**A prioritised triage list, not a defect census.** The deliverable answers
*"where should the truck go first?"* and never *"here is every defect on your
site."*

Concretely, per flight:

* a **ranked list of the worst N modules**, ordered by the artifact rejector,
  each one **human-adjudicated before it ships** — so every entry is a confirmed
  real thermal anomaly, not a model guess;
* per entry: location, ΔT, thermal + RGB crop, severity class, recommended
  action;
* the site's **thermal profile** — module temperature distribution, how many
  modules run hot relative to their neighbours — as a trending baseline;
* an explicit statement of **what was NOT looked for**, carried from
  `tnv.analyze`'s existing withheld-reason machinery.

Priced as a screening / triage service, per MW, repeatable. Not as an
IEC TS 62446-3 defect census.

## What it can honestly claim

Only these, all from the artifact rejector's **random holdout** (392 detections
drawn uniformly from sortie 1's 1,551 reportable, adjudicated, entirely excluded
from training):

| claim | measured |
|---|---|
| ranking is strongly informative | **AUC 0.963** |
| suppression catches most artifacts | **85.5%** |
| precision after suppression | **73.3%** (base rate 29.6%) |

### ✅ The top-N curve, measured 2026-08-23

Previously unmeasurable, for a sharper reason than "unrecorded": the persisted
`artifact_score` values were STALE — produced by an earlier model, carrying no
`artifact_rejector_version`, and reproducing **31%** suppression against the
card's **48%**. Re-scoring all 5,837 records with the shipped
`artifact_rejector-0.3.0-candidate` reproduced the card's population table
**exactly** (42% / 68% / 42% per class, 48% overall), and the holdout curve is:

| deliver top-N | precision | real captured | lift over base |
|---|---|---|---|
| 10 | **100%** | 10/120 | 3.27x |
| 25 | **100%** | 25/120 | 3.27x |
| 50 | **100%** | 50/120 | 3.27x |
| 75 | 98.7% | 74/120 | 3.22x |
| 100 | **94.0%** | 94/120 | 3.07x |
| 150 | 73.3% | 110/120 | 2.40x |
| 200 | 55.5% | 111/120 | 1.81x |

MEASURED on n=392 — the card's exact holdout, drawn uniformly at random and
excluded from training — with fresh scores. **This is not the circular number.**
An earlier pass of mine read 100% at top-100 across the *adjudicated* set; that
set was ordered by the very score being evaluated and overlaps training, so it
was discarded.

⚠️ **Read the small numbers as small.** 50/50 real is 100% of fifty samples, not
a guarantee; the interval around it is roughly 93-100%. And 73.3% at top-150 is
a coincidence of value, not the same quantity as the card's "73.3% precision
after suppression".

⚠️ **The base rate has drifted 29.6% -> 30.6%** (116 -> 120 real over the same
400 ids). The id set matches 400/400, so this is post-hoc RELABELLING — the
#692 crop-fabrication re-review — not a selected subset. The suppression
threshold was cut against the older labels and has not been re-derived.

## ⛔ What it must NEVER claim

* **Completeness.** No "we found N defects", no implied census. Recall is
  unmeasured and known to be poor for sub-module faults.
* **A precise count.** The count swings 42–64% with dedup tolerance. The
  deliverable prints a *list*, not a total.
* **A dollar figure.** ⚠️ The pipeline **produces one today** — $764/yr on this
  run (see the correction above) — and #601 already shipped a revenue figure that
  was ~17% low for months. A loss estimate needs completeness the product does
  not have, so this needs an active gate, not an assumption of absence.
* **Calibrated probabilities.** The card is explicit: use the ordering; 0.30 is
  not "30% likely an artifact".

## 🔑 Why this is compatible with the publishability gate

The no-RTK gate's stated harm is precise: *"The anomaly count is
tolerance-dependent … must not be delivered to a customer as a precise figure."*
A deliverable that prints **no count and no dollar figure makes no such claim**,
so it does not trip the harm the gate protects against.

⚠️ But it DOES currently trip the gate mechanically, because the gate keys on
model stage. Reconciling that is D-SP2 below — and it must be a narrow,
deliberate carve-out, not a loosening.

## 🔴 The constraint that decides whether this is a business

From the model card, unchanged: **one site, one flight.** That is the single
reason the rejector stays `-candidate`. The artifact mix at Permian is 80%
ground and the RGB features are tuned to tan/brown desert.

⇒ **The first customer site outside Permian invalidates the ranking until it is
relabelled.** A screening product sold on ranking quality therefore carries a
per-site onboarding cost — a labelling pass on the first flight — until a second
site proves the features transfer. That is a real cost to price in, not a
footnote.

Also: the rejector has never seen a cold-signature defect (all 500 labels are
`head_key="hotspot"`, all ΔT ≥ 0), so **string and module outages cannot be
ranked by it** and must be carried by the `uniform` pass separately.

## What must be built

1. ✅ **DONE 2026-08-23 — top-N precision on the true holdout.** Required
   re-scoring first: the persisted scores were stale and unstamped. See the
   curve above. ⏭️ What remains is re-deriving the suppression threshold against
   the drifted labels.
2. **A screening report template** — list-shaped, count-free, dollar-free, with
   the "not looked for" section promoted from a footnote to a section. 🔴 The
   dollar and count fields must be ABSENT FROM THE SCHEMA rather than suppressed,
   so a later template edit cannot reintroduce them, and the render path must
   raise on a non-null loss field rather than warn.
3. **An adjudicate-before-ship workflow** — the queue already exists; what is
   missing is a "these N are approved for delivery" state distinct from
   `confirmed`.
4. **The gate carve-out** (D-SP2).

## Decisions owed

* **D-SP1 — is this the product, or a stopgap?** If it is the product, the
  per-site labelling cost belongs in the price book and the report template
  should be built properly. If it is a bridge until the detector reaches
  `-prod`, a thinner version is right and should be explicitly time-boxed.
* ✅ **D-SP2 — DECIDED 2026-08-23: option (c).** The screening deliverable goes
  out through the existing `deliverable_unpublishable/` path. **The
  publishability gate is not touched.**

  🔴 **Why (b) is worse than this memo originally said.** The gate is not one
  check in one place — `_is_publishable_model_version` is implemented THREE
  times (`tnv/detect.py`, `tnv/agriculture.py`, and
  `terranova/backend/app/services/defect_service.py`, the last kept "byte-for-
  byte in sync"). The backend runs **two independent hard gates** per ADR-0033
  decision 3: the edge's own `unpublishable` verdict, then a server-side
  re-check of every finding's `model_version`, existing specifically to
  *"never trust the client's own flag alone — catches a spoofed/buggy
  `unpublishable=False` riding a non-`-prod` model."* Letting a human verdict
  substitute for `-prod` means teaching that gate to trust a client-supplied
  human verdict, which is the exact thing it was built to refuse. Compare #580,
  where a gate applied on only 2 of 5 read surfaces.

  ⚠️ **(a) has the same problem in a different shape.** Any parallel ingestion
  path still has to satisfy hard gate 2 or bypass it; a bypass needs its own
  server-side gate to be safe, which is the same door with more work.

  ✅ **And (c) is not a workaround — it is the DESIGNED path.**
  `deliverable_unpublishable/` already exists, already carries block 087's
  geojson / kml / xlsx exports, and already ships a README explaining why the
  run is not publishable. `tnv/analyze.py` routes there deliberately. A
  screening report is a specialisation of a route the platform already has.

  **What (c) costs:** the screening report does not appear in the customer
  portal — it is a delivered document, not portal data. For a named pilot
  (D-SP1) that is acceptable and arguably correct: portal presence implies an
  ongoing product.

  **What to build:** a screening-shaped export in that directory (ranked
  adjudicated list, no count, no dollar field — see the correction above — and
  "what was not looked for" as a section), plus a README that states what the
  deliverable claims and what it does not.

  ⏭️ **Exit condition.** If screening becomes the product rather than a pilot
  (D-SP1's trigger: a second adjudicated site), it needs a real path with its
  own server-side gate keyed on adjudication coverage. Design that THEN, against
  a second site's evidence — not now, against one.
