# A screening deliverable — selling precision instead of completeness

**Status:** SCOPED, not built. Two owner decisions owed (D-SP1, D-SP2).
**Date:** 2026-08-22
**Origin:** owner asked how close the platform is to a customer deliverable.
**Reads with:** `ml/cards/solar/thermal/artifact_rejector.md` (the limits this
rests on), `count-stability-gate-2026-08-03.md`, `submodule-diode-detection-2026-08-12.md`.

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

⚠️ **The top-N precision curve — the number this product actually sells — is NOT
recorded on that holdout.** I attempted to reconstruct it and produced 255 rows
at a 36.5% base rate against the card's 392 at 29.6%; the base-rate mismatch is
proof the reconstruction selected rather than sampled, so those figures were
discarded. **Measuring top-N on the true holdout is the first build task.**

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

1. **Top-N precision on the true holdout** — the product's headline claim, and
   currently unmeasured. Cheap: the holdout ids need recovering or re-drawing.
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
* **D-SP2 — how does a screening deliverable pass the publishability gate?**
  Options: (a) a distinct `screening` delivery path that asserts no count and is
  gated on *adjudication coverage* rather than model stage; (b) extend
  publishability so a human verdict can substitute for `-prod` on a per-finding
  basis; (c) leave the gate alone and deliver screening reports outside the
  automated path. ⚠️ (b) is the most invasive and the easiest to get wrong — it
  would let a confirmed finding from any model version reach a customer.
