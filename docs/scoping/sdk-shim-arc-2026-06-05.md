# Vendor SDK-shim arc — scoping memo

**Status:** open. Not started.
**Date:** 2026-06-05
**Driver:** PR γ of the camera-calibration arc surfaced (and explicitly
deferred) the structural fact that `thermography/extract/*` is fully
scaffold stubs — 105 `NotImplementedError` raise sites across the
extract tree, including every per-frame radiometric inversion path.
The camera-cal arc shipped the IEC Annex B formula + plumb-through +
provenance ready to light up the moment a real SDK binding lands;
this memo scopes that binding work as its own multi-PR arc, with the
licensing posture, validation-data plan, and Windows-deployment story
as load-bearing decisions before any code lands.

## Honest scope statement — read first

**This is a multi-month arc, not a single-session one.** The camera-
calibration arc above shipped in one session because the schema layer
was already done; this arc has to integrate one or more proprietary
vendor SDKs against vendor-issued reference output we don't have today.
The right first move is the **validation-data sourcing plan** (how do
we even know our shim produces correct °C?), not code. Implementation
without sourced reference data is what PR γ explicitly rejected as the
"software DJI inversion shim" option.

## Investigation findings (2026-06-05)

### Current SDK-boundary surface

| Vertical | Path | Vendor(s) | File | Site |
|---|---|---|---|---|
| Solar | per-frame R-JPEG | DJI only | `thermography/extract/solar/rjpeg.py` | line 288 (`dirp_measure` integration) |
| Substation | per-frame thermal | DJI / FLIR / Workswell | `thermography/extract/substation/thermal.py` | lines 374, 403, 407, 411 (vendor dispatch + 3 inversions) |
| Methane (hyperspectral) | per-flight | airborne hyperspectral (multi-vendor) | `thermography/extract/methane/hyperspectral.py` | 7 sites |
| Methane (OGI / TDLAS) | per-flight | proprietary | `ogi.py` / `tdlas.py` | scaffold stubs |
| Agriculture | multispectral / RGB | per-camera | `agriculture/*.py` | scaffold stubs |

**Per ADR-0025 (2026-06-21 strategic-focus pivot):** solar + substation
are in-focus; methane + agriculture are stewardship mode. This arc
should follow the same prioritization — **solar + substation only.**
Methane / agriculture SDK shims are explicitly out of scope and remain
deferred under the stewardship-mode posture.

### Vendor SDK landscape

| Vendor | SDK | Python binding | License | Distribution | Notes |
|---|---|---|---|---|---|
| **DJI** | DJI Thermal SDK | none official; community `dji_thermal_sdk` wrapper exists; Windows + Linux x86 binaries | Custom EULA (acceptance required at first use); free; redistribution restricted | DJI developer site, click-through registration | The algorithm outline already lives in `rjpeg.py:272-294`; `dirp_set_measurement_params` consumes the exact parameters PR α + β + γ wired through. |
| **FLIR** | FLIR Atlas SDK (proprietary, commercial license) **or** `flirpy` (MIT, open-source) | `flirpy` has full pure-Python Planck inversion from FLIR R-JPEG without needing Atlas | Atlas: commercial; `flirpy`: MIT | Atlas: FLIR developer portal + sales; `flirpy`: PyPI | `flirpy` is the cleaner choice — already open-source, already on PyPI, no commercial license entanglement. Atlas only needed for cases where `flirpy` can't decode (newer firmware revisions). |
| **Workswell** | proprietary SDK | none public | Commercial | Vendor sales | Minority vendor in PV / substation field today. Defer until a customer's fleet uses Workswell. |

### What PR γ left ready for this arc

- `thermography/standards/atmospheric_transmission.py` — IEC Annex B / FLIR ATM transmittance formula. `dirp_set_measurement_params(transmission=…)` and the FLIR/`flirpy` equivalent both consume this value directly.
- `tnv.detect._resolve_calibration_sources` + `_build_calibration` — resolve emissivity / RH / pressure / distance / NUC with source attribution.
- `tnv.detect` audit events `calibration.source_resolved` + `calibration.atmospheric_transmittance_resolved` — every parameter the SDK will receive is already audit-logged.
- `RJPEGExtractionParams.distance_m_override` — distance is already plumbed into the extractor params.
- `tnv/exif_nuc.py` — best-effort NUC EXIF reader (spike-status; this arc validates it against real DJI / FLIR fixtures).

Everything is queued at the SDK boundary. The shim arc is "wire the binding, validate against vendor reference output, ship."

## Proposed phased plan (5 PRs, multi-session)

### PR α' — Vendor-dispatch + SDK availability gate + reference-data sourcing plan

**Documentation + scaffold only.** No SDK code; no integration tests yet.
~80 lines code + a sourcing-plan doc + tests.

- `thermography/extract/_vendor_dispatch.py` (new shared module): consolidates the `_dispatch_vendor(image_path) -> str` logic that's currently `NotImplementedError` in `substation/thermal.py:374`. Pure-EXIF inspection; no SDK dep. Returns `"dji" / "flir" / "workswell" / "unknown"`. Solar can reuse it for the same dispatch the substation path already documents.
- `thermography/extract/_sdk_availability.py` (new): runtime `check_sdk_available(vendor: str) -> bool` that introspects whether the required Python binding is importable. Used by the per-vertical extractors to decide between (a) calling the shim and (b) raising `NotImplementedError` with a clear "install X" message. Same pattern as `tnv.customer_pdf.coerce`'s `is_available` lru-cached SDK probe.
- **Reference-data sourcing plan** at `docs/scoping/sdk-shim-validation-data-plan.md`: where do we get DJI M3T / M4T / H30T R-JPEGs with vendor-issued reference °C output? Three candidate routes documented (DJI developer-portal sample set; partnership with an existing customer who has DJI Thermal Analysis Tool output we can diff against; in-house collection at a controlled-temperature reference target). Calibration / drift tolerance bands per IEC TS 62446-3 Annex A.
- Tests: `_dispatch_vendor` against synthetic EXIF fixtures (mirror `tnv.customer_pdf.exif_reader`'s real-JPEG-with-Pillow pattern); `_sdk_availability` mocked-import-state coverage.

### PR β' — `flirpy` integration for FLIR R-JPEGs (lowest-licensing-friction first)

~200 lines + tests. **First real radiometric inversion.**

- Add `flirpy` to `requirements.txt` (MIT-licensed; PyPI; no click-through).
- Wire `flirpy` into the substation thermal `_invert_radiometric(vendor="flir", ...)` site. The function returns `(data_celsius_float32_HxW, planck_constants_dict, capture_t_utc)`; `flirpy` produces exactly that shape via `flirpy.io.fff.Fff.image` + `flirpy.io.rjpg.split_seqs`.
- Atmospheric transmittance from `thermography.standards.atmospheric_transmission` plugged in at extraction time.
- Smoke test against the in-tree fixtures sourced per PR α's data plan. Calibrated absolute-tolerance assertions against vendor reference °C.
- New audit event `extraction.radiometric_inverted` carrying `vendor` / `planck_constants` (R, B, F, O) / per-pixel min/max/mean °C / formula provenance.
- No solar wiring in this PR — keep scope tight.

### PR γ' — DJI Thermal SDK integration (substation + solar)

~300 lines + tests + a CI matrix change. **Heaviest leg.**

- Add `dji_thermal_sdk` Python wrapper to `requirements-dji.txt` (NOT `requirements.txt` — DJI EULA acceptance is operator-side; the wrapper is an extras-style optional install).
- Wire into both substation `_invert_radiometric(vendor="dji", ...)` AND solar `extract_frame` at `rjpeg.py:288`. The algorithm outline at `rjpeg.py:272-294` is the spec.
- CI: a new `dji_sdk_available` matrix dimension. The shim tests run only on the SDK-available row; the existing rows assert `NotImplementedError` still fires when the SDK is absent. Keeps the public CI tier green without distributing DJI's binaries.
- DJI NUC EXIF tag validation via real fixtures — closes the `tnv/exif_nuc.py` spike-status the camera-cal arc shipped.
- Validation against the sourced reference output. Calibrated tolerance bands.

### PR δ' — FLIR Atlas SDK fallback (only when `flirpy` fails)

~100 lines + tests. **Conditional — may not ship if PR β' covers our customers' actual FLIR firmware revisions.**

- Wire FLIR Atlas SDK (`flirpy` doesn't ship with) as a fallback when the file vendor is FLIR but `flirpy` raises a parse error.
- License posture: Atlas SDK acceptance is operator-side; same extras-install pattern as PR γ'.
- This PR may be deferred indefinitely if PR β' covers 100% of in-fleet FLIR cameras. Drop only when a real customer fleet has firmware `flirpy` can't decode.

### PR ε' — Validation-arc closeout + production gate

~150 lines + tests + a docs commit. **The "ship to customers" gate.**

- Cross-vendor accuracy sweep against the full reference-data set. Per-vendor tolerance reports landed at `docs/compliance/sdk-shim-accuracy-2026-XX.md` with vendor / firmware / camera-family rollup.
- Promote the shim from "available behind SDK-extras install" to "shipped as the canonical path" — `tnv.detect`'s `_should_emit_iec_validity_warning` extended for "SDK absent on R-JPEG run" as a new gate condition (closes the loop on PR γ-of-camera-cal's structural premise).
- `docs(scoping)`: arc-closure memo with totals, the calibration / drift findings, and the documented follow-ups (Workswell shim if a customer needs it; methane / agriculture if ADR-0025 supersession ever happens).

## Open scope questions — decide before PR α' lands

1. **Vendor-first ordering** — `flirpy` (MIT, no EULA, immediate) or DJI Thermal SDK (the more common in-fleet vendor)? Recommend `flirpy` first per PR β' above: smaller scope, no licensing friction, exercises the dispatch + atmospheric-transmittance wiring end-to-end against a real radiometric path. DJI in PR γ' once the pattern is validated.
2. **Validation-data sourcing strategy** — DJI sample set vs customer partnership vs in-house controlled-target collection. Each has a different cost / fidelity / timeline profile. **This is the load-bearing question; the rest of the arc is mechanical once it's answered.** Probably needs a customer or partner conversation before PR α'.
3. **`requirements.txt` vs `requirements-vendor.txt` vs setuptools extras** — how do we distribute the SDK-extras install? Recommend separate `requirements-dji.txt` + `requirements-flir.txt` files referenced in the installer + a `pip install -e ".[dji]"` extras path. Keeps the base install clean for CI + dev.
4. **CI matrix tier for SDK-available rows** — Windows-only? Linux too? GitHub Actions ubuntu-latest doesn't have DJI SDK binaries; we'd need self-hosted or a vendor-blessed container. Recommend Windows-only for v1 (matches the operator-deployment target); Linux added if a self-hosted runner becomes available.
5. **Customer-data egress for validation** — if we partner with a customer for reference R-JPEGs, what's the DLP posture? `tnv/delivery/` and the existing `data_classification.default_applied` audit-log pattern give the framework; PR α's reference-data plan needs to document the customer-side consent + masking story explicitly.
6. **Calibration-drift tolerance** — what absolute °C tolerance counts as "PASS" against vendor reference output? IEC TS 62446-3 Annex A says ± 2 °C at the sensor for routine inspection-grade work; tighter for cell-crack ΔT diagnoses. Pick an explicit number per camera-family + per use-case before PR β'.

## Recommended starting move

**PR α' (vendor dispatch + SDK availability + sourcing plan)** is the
right starting move because it (a) commits zero SDK-vendor code, (b)
produces the reference-data sourcing plan that determines whether the
rest of the arc is even buildable, and (c) ships the
`_dispatch_vendor` / `_sdk_availability` modules that PR β' through ε'
all consume. ~1 session.

**But before PR α'**, the answer to Q2 (validation-data sourcing) needs
a customer or partner conversation. Without sourced reference data we
can't validate the shim's °C output and the work is unshippable —
that's exactly what PR γ of the camera-cal arc rejected. Two paths:

| Path | Description | Pro | Con |
|---|---|---|---|
| **A** | Have the customer / partner conversation first, then PR α' lands with the sourcing plan documented as decided. | Lowest-risk; PR α' is concrete from day one. | Blocks on external conversation. |
| **B** | PR α' lands with the sourcing plan as an enumerated-options doc; the choice gets made post-α' before β' starts. | Unblocks immediate progress. | PR β' may need re-scoping if the chosen data source has different constraints than assumed. |

Path A is the conservative choice; path B is the keep-moving choice.

## Total estimated effort

5 PRs × 1-2 sessions each = **~6-10 focused sessions** assuming
sourcing data is available. Substantially more if PR α's sourcing
question drives an external partnership negotiation. The camera-
calibration arc shipped in 1 session by comparison — this is genuinely
the larger commitment, and that's why scoping it explicitly before
implementation matters.

## Related work / references

- PR γ of the camera-calibration arc (PR #84) — explicitly rejected
  software DJI R-JPEG inversion; ships IEC Annex B + plumb-through +
  provenance ready for this arc. See
  `docs/scoping/camera-calibration-arc-2026-06-04.md` for the rejection
  rationale and the helper modules this arc consumes.
- ADR-0025 — strategic-focus pivot (solar + substation in-focus,
  methane + agriculture stewardship). This arc inherits the
  prioritization.
- `thermography/extract/solar/rjpeg.py:272-294` — DJI Thermal SDK
  algorithm outline; PR γ' implements against this spec.
- `thermography/extract/substation/thermal.py:379-414` — multi-vendor
  inversion stub with the Planck equation written out.
- `thermography/standards/atmospheric_transmission.py` — PR γ's IEC
  Annex B helper; PR β'+γ' consume `FORMULA_VERSION` for audit-log
  stamping.
- `compliance/frameworks/intellectual_property.md` — IP framework that
  governs the SDK-license + redistribution posture decisions in this
  arc.
- ADR-0004 — substation real-data adoption; documents FLIR / Teledyne
  FLIR licensing precedent for vendor-data work, useful framing for
  Q5 (customer-data egress).
- ADR-0030 — geo-pipeline scaffold (in the post-pivot 7-day arc); same
  scaffold-prevalidation pattern Reviewer M1 flagged should apply to
  any new SDK-shim scaffold methods this arc adds.
- 2026-06-30 reviewer-agent findings (the post-pivot 7-day arc review,
  forward-dated; commit `9fafbfed`) — the D1 doctrinal note on
  scaffold pre-validation before `NotImplementedError` applies to any
  new shim scaffolds PR α' through γ' add.
