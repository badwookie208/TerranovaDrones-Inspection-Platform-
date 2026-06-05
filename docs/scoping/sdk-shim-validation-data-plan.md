# SDK-shim validation-data sourcing plan

**Status:** open. Decision deferred to platform owner.
**Date:** 2026-06-05
**Driver:** Question Q2 of `docs/scoping/sdk-shim-arc-2026-06-05.md`
("validation-data sourcing strategy"). PR α' of the SDK-shim arc ships
this doc as the enumerated-options artifact; the choice between options
A / B / C lands before PR β' starts.

## Why this matters

PR γ of the camera-calibration arc (PR #84) rejected a software DJI
R-JPEG inversion shim with five reasons; one of them was **"no DJI
reference data to validate against."** That reason still applies to
this arc — we can wire vendor SDKs (`flirpy` in PR β', DJI Thermal SDK
in PR γ') against synthetic test data and the tests will pass, but
**we won't know if the °C values are right** without paired
vendor-issued reference output.

"Right" here means: for a given R-JPEG, does our shim's per-pixel °C
array match the vendor's own thermal-analysis tool's output, within a
documented tolerance band? Without that comparison the platform can
ship code but cannot defend the radiometric output to an auditor or
to a customer's O&M team.

## Tolerance bands (IEC TS 62446-3 Annex A)

For absolute calibration accuracy at the sensor, the IEC framework
distinguishes use-case-specific tolerance bands:

| Use case | Tolerance | Notes |
|---|---|---|
| Routine inspection (find hot panels) | ± 2.0 °C absolute | Standard IEC 62446-3 routine grade |
| Quantitative ΔT (hotspot vs reference) | ± 1.0 °C absolute, ± 0.5 °C relative | The shipping pipeline's target |
| Cell-crack ΔT diagnostics | ± 0.5 °C relative across the cell | The hardest target; sub-cell radiometric fidelity |
| Outright reject (above which any output is unsafe) | > 5.0 °C deviation | Auditor-defensible no-ship line |

The shim's accuracy assertion will be parameterised per camera family
+ per use case. v1 target is the routine-inspection band (± 2.0 °C);
quantitative ΔT and cell-crack come later if the validation data
supports it.

## Three sourcing options

### Option A — DJI developer-portal sample set

**Source:** DJI developer site provides a small set of sample R-JPEGs
alongside the Thermal Analysis Tool downloads. Some come with the
tool's own °C-array output for reference.

| Dimension | Detail |
|---|---|
| Coverage | M3T / M30T / H30T families (current DJI thermal flagships) |
| License | DJI developer-program terms (free, click-through); redistribution restricted; OK for internal validation |
| Cost | Free |
| Timeline | Hours — download + license-acceptance |
| Fidelity | Vendor-issued; gold standard for DJI side |
| Limitations | Coverage of older firmware revisions is uneven; no FLIR samples; no real-flight-condition diversity (samples are typically lab-target scenes, not 30m AGL PV arrays) |
| Adequate for | PR γ' DJI shim sanity gate; routine-inspection band |
| Not adequate for | Quantitative-ΔT or cell-crack-ΔT validation; FLIR shim (use Option C subset for FLIR); fleet-rep'd firmware coverage |

### Option B — Customer partnership

**Source:** Partner with an existing customer who already runs DJI
Thermal Analysis Tool on their own flights and shares the
(R-JPEG, tool output) pairs with us under a data-sharing agreement.

| Dimension | Detail |
|---|---|
| Coverage | Per partner's fleet — typically 1-2 DJI families; could span firmware revs depending on partner's hardware refresh cadence |
| License | Per-partner DSA / DPA; depends on the customer's data classification of their flights (`farmer_confidential` typical, occasionally `BCSI` if substation-adjacent) |
| Cost | Partnership negotiation cost; data-egress posture work; ongoing relationship maintenance |
| Timeline | Weeks-to-months for the partnership setup; data flows on partner's cadence after |
| Fidelity | Real fleet-condition flights (PV array, varying altitude, varying weather) — strongest signal for production-relevant accuracy |
| Limitations | Requires customer goodwill + DPA negotiation; partner's data classifications gate what we can publish in compliance docs; partner-specific firmware ≠ fleet-rep'd |
| Adequate for | Production-relevant accuracy across the partner's fleet; potentially quantitative-ΔT validation if partner has reference targets |
| Not adequate for | Standalone — single-partner coverage isn't fleet-rep'd; combine with Option A for breadth |

### Option C — In-house controlled-reference target collection

**Source:** Set up a small in-house thermal reference rig — a known-
emissivity blackbody source at controlled temperature steps. Image
it with each fleet camera family (M3T, H30T, FLIR T-series, etc.) at
standard distances. Compare our shim's °C output to the rig's
ground-truth temperature.

| Dimension | Detail |
|---|---|
| Coverage | Exactly the camera families we image — full control |
| License | None; in-house |
| Cost | Hardware (blackbody source: ~$2-8K commercial; lab cobble-together: ~$200 for a peltier + temperature controller); operator time; recurring re-calibration |
| Timeline | Weeks for the rig; days per camera family thereafter |
| Fidelity | Absolute °C against a metrology-traceable source — strongest possible signal for absolute calibration accuracy |
| Limitations | Lab conditions ≠ field conditions (no atmospheric path, no varying RH/pressure/distance); won't catch atmospheric-correction bugs (PR γ-of-camera-cal's domain) |
| Adequate for | Absolute calibration accuracy + per-camera-family characterization; the gold standard for the shim's absolute-tolerance claim |
| Not adequate for | Atmospheric-correction validation (Option B is better there); cell-crack-ΔT validation (needs real PV cells under real load) |

## Recommended combination

**No single option is sufficient.** The realistic shape is:

1. **Option A first** (free, hours) — gates PR β' / γ' shim sanity at the
   routine-inspection band. Use the DJI sample set for the DJI shim
   smoke tests; for FLIR shim smoke tests use any FLIR samples
   distributed with `flirpy` itself.
2. **Option C second** (weeks, ~$2K) — establishes the absolute-
   calibration tolerance against a metrology-traceable source. Lets
   PR ε' (production-gate closeout) make a defensible
   "±2 °C absolute" claim per camera family.
3. **Option B last** (partnership negotiation; weeks-to-months) —
   establishes real-condition fleet accuracy. Closes the cell-crack-
   ΔT validation gap if the partner has reference targets. Drives
   the customer-facing "this is fleet-validated, not lab-validated"
   story.

Phased roll-out keeps the arc moving — PR β' / γ' can ship on Option A
alone; Options C + B unlock the higher-tier accuracy claims.

## DLP / customer-data egress posture (Option B specifics)

Per `compliance/frameworks/data_leakage_prevention.md` and the existing
`tnv/delivery/` five-class sensitivity model (`public` /
`farmer_confidential` / `BCSI` / `CEII` / `pseudonymised`):

- Partner R-JPEGs default to `farmer_confidential` (operator-confidential)
  unless the partner explicitly classifies them otherwise.
- Substation R-JPEGs from a NERC CIP partner default to `BCSI` — the
  shim accuracy report PR ε' produces cannot include the source images
  or per-image readings; aggregate statistics only.
- Partner-data audit-log events follow the existing
  `cloud_service.enabled` / `deliverable.egressed` patterns; the
  validation-data ingestion is a per-partner cloud-service enablement
  + per-image egress audit event.

The partner DPA template will live at
`docs/templates/sdk-shim-validation-partner-dpa.md` if Option B is
selected.

## Decision required

Platform owner picks one of:

| Path | Action |
|---|---|
| **A only (lightest)** | Proceed to PR β' on Option A sample data; defer C and B until accuracy claims need them. |
| **A + C (recommended)** | Order the blackbody rig hardware now (parallel to PR β'); PR β' ships on A; PR ε' production-gate uses C. |
| **A + C + B (heaviest)** | Same as A+C plus open partnership conversations with 1-2 existing customers. |

The **A + C** recommendation balances cost / fidelity / timeline.
Option B adds substantial value but its timeline is external + uncertain.

## Cross-references

- `docs/scoping/sdk-shim-arc-2026-06-05.md` — parent arc memo;
  this doc is the Q2 enumerated-options answer.
- `docs/scoping/camera-calibration-arc-2026-06-04.md` — PR γ
  rejection rationale for software inversion shims; load-bearing
  validation-data argument originated there.
- `compliance/frameworks/data_leakage_prevention.md` — DLP posture
  governing Option B partner-data egress.
- `compliance/frameworks/intellectual_property.md` — IP posture
  governing Option A redistribution restrictions.
- `tnv/delivery/ship.py:84-110` — five-class sensitivity model
  the Option B DPA template references.
- ADR-0027 — NERC CIP customer playbook (forward-dated); the BCSI /
  CEII egress rules for substation-adjacent partner data live there.
