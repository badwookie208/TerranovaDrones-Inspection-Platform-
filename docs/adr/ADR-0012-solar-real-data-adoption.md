# ADR-0012: Solar real-data adoption — candidate framework

- **Status**: Proposed
- **Date**: 2026-05-26
- **Domain**: Solar PV thermal — `ml/inference/solar/thermal/models/hotspot_unet.py` + `ml/training/solar/thermal/hotspot_train.py` + `ml/cards/solar/thermal/hotspot_unet.md`
- **Decision-makers**: Platform owner; cv-ml agent (training pipeline + architecture revision); thermography agent (IEC TS 62446-3 severity anchor + radiometric calibration); compliance agent (training-data IP + per-tenant DPA flow-through); operator IT lead (per-deployment supplier-relationships §4.1 onboarding).

## Honest scope statement — read first

This ADR is **retroactive structural completion** for the solar domain. The platform's other three domains have framework ADRs (substation ADR-0004 / agriculture ADR-0005 / methane ADR-0008) that enumerate candidate datasets + selection criteria, with separate Stage 1 selection ADRs landing the actual adoptions. **Solar's ADR-0001 (the IRSAD adoption) predates the framework-vs-selection ADR split** and folded both into a single ADR. This is structural inconsistency across the four domains' ADR discipline.

**ADR-0012 retroactively documents the solar candidate framework**, enumerating: (a) the existing IRSAD Stage 1 adoption (per ADR-0001); (b) Stage 2 cross-team held-out candidates that address the 59th audit-doc follow-up's class-semantic limitation finding; (c) Stage 3 future cross-corpus training candidates; (d) per-tenant operator-collected fallback (the Candidate 6 analogue across the platform's four domains); (e) synthetic-augmentation fallback.

**This ADR does NOT make a Stage 2 selection.** Per the sibling framework precedents (ADR-0004 + ADR-0005 + ADR-0008), the selection requires operator IT lead onboarding + platform owner cost approval + per-tenant counsel review (if applicable) + compliance sign-off on the License + Authorisation Trail row in `intellectual_property.md` §4.2. A separate follow-up ADR per Stage 2 adoption lands the actual selection.

The current `hotspot_unet-0.2.0-candidate` (IRSAD-trained) **stays at `-candidate` regardless**. The 59th follow-up's cross-sample held-out result (pixel F1=0.7341 on positive-class chips; 4.07% false-positive rate on negative-class chips, surfacing a CLASS-SEMANTIC LIMITATION in the trained head) is the operational floor pending either Stage 2 cross-team held-out adoption OR Stage 2 architecture revision (per cv-ml's recommendation — class-aware mask synthesis; see "Decision" section).

## Context

### Current state — `hotspot_unet-0.2.0-candidate` posture

Per ADR-0001 + the 2026-05-25 cross-sample held-out (59th audit-doc follow-up):

- **Training corpus**: IRSAD 2020-02-14 stratified subset (5,001 of 20,000 images; seed=42 per `ml/training/solar/thermal/data/irsad_v1/MANIFEST.json`). MIT-licensed; single-team (Raptor Maps / Bommert et al. 2020 ICLR).
- **In-distribution metrics** (held-out within the stratified subset's val split): see model card.
- **Cross-sample held-out** (14,999 unused IRSAD images): pixel F1 = 0.7341 on positive-class chips (precision 0.67, recall 0.81); per-class F1 range 0.5343 (Hot-Spot) → 0.8141 (Cracking).
- **Class-semantic limitation surfaced**: the supervised mask is synthesized via robust z-score thresholding (`scripts/adapt_irsad_to_npz.py::_synthesise_mask`) on positive-class chips and zero-mask on negative-class chips. **At inference the CNN can't distinguish positive defects (Cell / Cracking / Diode) from negative thermal heterogeneity (Offline-Module / Shadowing / Soiling / Vegetation)** — both look like "thermal heterogeneity" in the input. 4.07% false-positive-pixel rate on negative-class chips quantifies this.

### Why this framework lands NOW (2026-05-26)

Three triggers:

1. **Cross-domain structural consistency**. Substation / agriculture / methane all have framework ADRs (ADR-0004 / -0005 / -0008). Solar is the only domain without one. The 49th + 60th audit-doc follow-ups explicitly flag this gap. ADR-0012 closes it.
2. **59th audit-doc follow-up's class-semantic finding**. The class-semantic limitation in the IRSAD-trained head is now documented. Future stronger-held-out work needs a structured candidate roster + selection criteria — which the IRSAD-only ADR-0001 doesn't provide.
3. **Post-Roboflow discipline hardening**. The 61st audit-doc follow-up (substation Roboflow `university-bswxt` REJECTED — no license on host page) demonstrated that license-explicit-on-host-page (per ADR-0008 §Criterion 3) is the load-bearing platform discipline. ADR-0012's candidate roster reflects this — only candidates with verbatim licenses verified on host pages on 2026-05-26 are enumerated as ADOPTABLE; license-unspecified candidates are DEFERRED.

### Why solar's regulatory framing differs from substation + methane + agriculture

Solar PV imagery is **substantially less regulated** than substation imagery and is roughly equivalent in regulatory framing to agriculture imagery (per the cv-ml + compliance research pass 2026-05-26):

- **No NERC CIP-011-3 BCSI overlay**. Solar PV plants are generation, not transmission/substation BES Cyber Systems. (Some FERC-jurisdictional large solar plants ≥75 MW may carry CEII surface for interconnection infrastructure under 18 CFR § 388.113, but the PV modules themselves do not.)
- **No CIPSEA criminal-penalty surface** (unlike agriculture's USDA NASS-reported slice).
- **Operator-commercial-confidentiality is the dominant per-tenant control** — analogous to agriculture's `farmer_confidential` flow-through pattern. Per-tenant DPA addendum + working-agreement-#2 tenant isolation is the operational anchor.
- **IEC TS 62446-3 warranty-evidence audit-trail preservation** — thermal records may feed module manufacturer warranty claims; the platform's trained-model derivative-work posture should preserve the audit trail per the model card "Regulatory note".

---

## Decision

**TO BE MADE — this ADR documents the candidate options and selection criteria for solar Stage 2 work. The selection itself awaits operator IT lead onboarding + platform owner cost approval + per-tenant counsel review (if applicable) + compliance sign-off on the License + Authorisation Trail row in `compliance/frameworks/intellectual_property.md` §4.2.**

The framework below enumerates the candidates the platform has identified, the selection criteria the platform owner / operator IT lead will apply, and the integration plan that ships if a candidate is selected.

### Candidate dataset roster (2026-05-26 verification snapshot)

The candidates below were identified via WebSearch + WebFetch on 2026-05-26 (parallel `compliance` + `cv-ml` agent research pass). URLs + license posture are honest snapshots; per-deployment re-verification is mandatory.

| # | Source | Modality | License (snapshot 2026-05-26) | Access mechanism | Estimated size + scope | Cost | NDA / DPA required |
|---|---|---|---|---|---|---|---|
| 1 | **IRSAD (existing Stage 1)** — `github.com/RaptorMaps/InfraredSolarModules` | Single-module thermal IR chips (24×40 px uint8) | **MIT** — verified verbatim in `_external/InfraredSolarModules/LICENSE` on 2026-05-26 | git clone | 20,000 chips / 12 classes / single team | Free | No |
| 2 | **Mendeley Data 82vzccxb6y — Pruthviraj et al. (Tshwane / Indian solar field)** | LWIR aerial frames (7-13 µm; 336×256 JPG; Zenmuse XT on DJI Matrice 100) | **CC BY 4.0** — verified verbatim on Mendeley landing page on 2026-05-26 | Open download | 277 frames + per-frame environmental data (temperature / wind / irradiance); utility-scale field; India | Free | No |
| 3 | **Mendeley Data 5ssmfpgrpc — PVMD (Tshwane DISPLAY lab, 2024)** | DJI Mavic 3 Thermal 640×512 + paired RGB 512×512 | **CC BY 4.0** — verified verbatim on Mendeley landing page on 2026-05-26 | Open download | 1,000 images (350 hotspot / 350 crack / 300 shading); **module-level controlled laboratory** | Free | No |
| 4 | **HuggingFace `Manishsahu53/Solar-Panel-Thermal-Drone-UAV-Images`** | Thermal IR DJI drone | **Apache-2.0** — verified verbatim on dataset card on 2026-05-26 | HuggingFace `datasets` library OR direct file download | ~100 sample images in preview / ~19.1 GB total; utility-scale solar plant; India | Free | No |
| 5 | **Per-tenant operator-collected PV thermal imagery** | Per-tenant utility-scale field; format defined by operator's drone fleet (FLIR / Zenmuse / Workswell typical) | **Per-tenant proprietary** — flows through the per-tenant DPA addendum; analogous to agriculture Candidate 6 and substation Candidate 3 | Per-tenant DPA addendum §4 (training-data authorisation) + §10 (cloud sub-services) + §11 (DLP egress) | Per-tenant; mid-sized US utility-scale operator estimate: 10-100 plants × 1-4 thermal inspections/yr × 100+ module strings = order of 10,000-100,000 labelled per-string thermal frames | Per-tenant agreement (typically embedded in master inspection MSA) | **Yes** — per-tenant DPA addendum + commercial-confidentiality NDA per `compliance/agreements/non_disclosure_agreement_template.md` |
| 6 | **Continued synthetic-data augmentation** (extension of `scripts/generate_solar_hotspot_synthetic_dataset.py`) | Procedurally-generated thermal pseudo-imagery | **Platform-owner copyright** | In-repo generator; deterministic seed = full provenance | Scales arbitrarily — generator-bounded. Extensions: domain-randomisation (irradiance 600-1100 W/m², NETD jitter, bypass-diode 1/3 substring patterns, hot-soil edge halos) | No cost beyond engineer-time | No NDA |

### Rejected / deferred candidates (per the 2026-05-26 research pass)

The following candidates surfaced during research but are NOT enumerated above:

- **PV-S3 / UCF-EL (arXiv 2404.13693)** — **REJECT, wrong modality**: electroluminescence (EL) near-IR, not thermal LWIR. EL is for cell-crack detection; the platform's `hotspot_unet` consumes thermal radiometric input.
- **PVEL-AD (Hebei UT / BUAA, Su et al.)** — **REJECT, wrong modality + form-gated**: EL not thermal; access requires a hand-signed Datasets Request Form with institutional email (commercial email explicitly disallowed). Apache-2.0 footer on the GitHub repo refers to repository code, not the dataset payload.
- **Kaggle `pkdarabi/solarpanel`** — **DEFER, license unverifiable**: Kaggle pages are JS-rendered for license metadata; WebFetch returns no body. Operator browser confirmation required at adoption — same SPA-rendered blocker as the Roboflow rejection in the 61st audit-doc follow-up.
- **Multiple Roboflow Universe solar-thermal pages** — **DEFER all**: same SPA-rendered blocker; per the 61st-follow-up discipline, license must be verbatim on host page.
- **Raptor Maps competition data** (the IRSAD source) — **DEFER, no second corpus identified**: Raptor Maps publishes a Solar Anomaly Glossary but no second open dataset on 2026-05-26.
- **EPRI photovoltaic/solar thermal subset** — **DEFER, no public dataset identified**: EPRI's open-access corpus is Distribution Inspection Imagery (RGB; not solar/thermal). EPRI's solar/PV portfolio exists but no open thermal dataset.
- **FLIR / Teledyne FLIR PV thermal subsets** — **DEFER, vendor MSA + license verification required**: same posture as ADR-0004 Candidate 5.
- **IEA PVPS Task 13 datasets (Sandia PVPMC hosted)** — **REJECT, wrong modality**: module-electrical validation (IV curves / spectral response / AOI / thermal coefficients), not thermal-image datasets. IEA PVPS Task 13 Report T13-10 is the practitioner reference cited in the model card "Regulatory note" but doesn't host imagery.
- **NIST PV reliability test corpora** — **REJECT, no public thermal-image corpus identified**.
- **IEC 61215 / 61730 reference imagery** — **REJECT, IEC-copyrighted, not redistributed under permissive license**.

### Selection criteria (re-derived for solar)

A candidate dataset must satisfy **all** of the following to be selected as Stage 2 cross-team held-out OR Stage 3 cross-corpus training corpus. **Thresholds are HEAD-SPECIFIC and re-derived for solar** — the substation §140-153 numbers do not transfer mechanically because the per-head input unit + label semantics differ.

| # | Criterion | Threshold | Owner |
|---|---|---|---|
| 1 | **Minimum sample size** | Stage 2 cross-team held-out: ≥ 100 thermal frames covering ≥ 2 defect classes (typically Hot-Spot + Diode OR Cell + Cracking) — sufficient to expose per-class F1 + a non-trivial per-domain breakdown. Stage 3 cross-corpus training: ≥ 1,000 thermal frames + per-pixel labels (annotated polygons preferred over synthesized z-score masks). | cv-ml |
| 2 | **Annotation completeness** | Stage 2 cross-team held-out: per-frame class label sufficient (the existing IRSAD adapter's mask synthesis logic applies). Stage 3 cross-corpus training: **per-pixel polygon labels that distinguish electrical defects from non-defect thermal heterogeneity** — this is the class-semantic limitation surfaced by the 59th audit-doc follow-up. Per-image acquisition metadata (irradiance / wind / ambient T) needed for IEC TS 62446-3 §6.2 acquisition-condition gate at `tnv/classify.py`. | cv-ml + thermography |
| 3 | **License compatibility** | License **explicit on publication-host landing page** (verbatim verification by WebFetch on adoption day); permissive enough for the platform's BSD-permissive code license. CC-BY 4.0 / CC0 / MIT / Apache-2.0 / U.S. public domain qualify. Research-only-by-default OR vendor-MSA-only OR license-unspecified candidates are NOT compatible. **Post-Roboflow discipline (per the 61st audit-doc follow-up): SPA-rendered pages where license can't be retrieved by WebFetch are DEFERRED until operator browser verification.** | compliance |
| 4 | **Regulatory pathway documented** | Per-deployment: either (a) the dataset is publicly distributed + anonymised (Candidates 1-4); OR (b) per-tenant DPA addendum executes (Candidate 5) with explicit training-data authorisation language + commercial-confidentiality NDA + per-tenant destruction-certificate language. **No NERC CIP-011 / CEII overlay applies (unlike substation Candidate 3).** | compliance + per-tenant counsel |
| 5 | **Vendor SOC 2 / ISO 27001 attestation** (where applicable) | For commercial vendors only (HuggingFace Inc. if a HuggingFace-hosted corpus is selected; Mendeley Data via Elsevier; FLIR Conservator subscription): SOC 2 Type II OR ISO/IEC 27001 attestation within 12 months of issuance per `compliance/frameworks/supplier_relationships.md` §4.1 step 3 universal High-risk criterion. Standards-body + academic + public-domain candidates exempt. | operator IT lead |
| 6 | **Cost cap** | First-year adoption cost ≤ **USD 25,000** as a rough order of magnitude for solar (analogous to methane's USD 25K cap — public corpora are dominated by free academic/institutional distribution); operator IT lead approves above this floor; platform owner approves above USD 100,000. | platform owner + operator IT lead |
| 7 | **Held-out-site validation set** | Stage 2 cross-team held-out IS this corpus (analogous to methane EMIT V002 in ADR-0011 §Integration Plan Step 8). Stage 3 cross-corpus training would need a SEPARATE held-out from a third source — per the cv-ml hard rule on different-site-than-training. | cv-ml |
| 8 | **NDAA / supplier-relationships §3.1 alignment** (where applicable) | For collection-equipment-traceable datasets (Candidate 5 per-tenant operator imagery; Candidate 1 IRSAD): the operator IT lead confirms the collection-drone vendor posture is acceptable under the per-tenant ASDA / FAR 52.240-1 / NDAA Section 1709 determination. Academic candidates (2-4) exempt. | operator IT lead |

### First-adoption analysis — which Stage 2 candidate is the most realistic first path

**Most realistic Stage 2 cross-team held-out: Candidate 2 + Candidate 3 paired** (analogous to the methane ADR-0011 §Decision pairing of AVIRIS-NG California training + EMIT V002 held-out validation).

Reasoning:

- **License**: both CC-BY 4.0 verbatim-verified on host page 2026-05-26. Cleanest license posture in the solar non-IRSAD roster.
- **Cross-team**: both authored by Pruthviraj et al. (Tshwane University of Technology) — same author group but different protocols (Candidate 2 = utility-scale field aerial; Candidate 3 = module-level controlled lab). Different drone fleet (Matrice 100 vs Mavic 3 Thermal); different sensor (Zenmuse XT 336×256 vs DJI Mavic 3 Thermal 640×512); different scope (field vs lab); different defect distribution.
- **Scale**: Candidate 2 = 277 frames; Candidate 3 = 1,000 module-level images. Combined ~1,277 frames — sufficient for a held-out F1 + per-class breakdown analogous to the existing 59th-follow-up IRSAD cross-sample table.
- **Cost**: free.
- **Held-out evaluation pattern**: same as the methane 57th-follow-up EMIT V002 eval + agriculture 58th-follow-up GWHD train.csv+val.csv eval + the solar 59th-follow-up IRSAD cross-sample eval already established — `scripts/eval_solar_hotspot_<corpus>_held_out.py`-shape script; eval-only (no training); compares CNN output against the corpus's ground truth (per-frame class for Candidate 2 + per-defect labels for Candidate 3).

**Second-most realistic: Candidate 4 (HuggingFace Manishsahu53 Apache-2.0)** as supplementary held-out. Smaller (~100 sample images) and from a single-uploader (no published peer-review backstop) but the Apache-2.0 verbatim license is clean and the corpus is a third-team data source.

**Third: Candidate 5 per-tenant operator** as the OPERATIONAL path. Mirrors the methane / substation / agriculture per-tenant patterns; produces a per-tenant trained model, not cross-tenant.

**Candidate 6 (synthetic) is the documented FALLBACK** — the model stays at `-candidate` regardless of synthetic scale per the cv-ml hard rule on held-out-site validation.

### Stage 2 cv-ml architectural-revision flag (per the 2026-05-26 cv-ml research pass)

**Independent of corpus adoption, the 59th audit-doc follow-up's class-semantic limitation is addressable via architecture revision.** Per the cv-ml agent's recommendation (most → least feasible):

1. **Class-aware mask synthesis (Stage 2)** — modify `scripts/adapt_irsad_to_npz.py::_synthesise_mask` to emit a TWO-CHANNEL target: channel 0 = current "defect" mask (positive classes); channel 1 = "thermal heterogeneity, not defect" mask synthesized via the SAME z-score logic on negative-class chips. Add an auxiliary `aux_head: nn.Conv2d(c1, 1, 1)` to `HotspotUNet` and train with an auxiliary BCE loss term. Days of work; no new labels needed.
2. **Multi-class per-pixel head (Stage 3)** — requires per-pixel class labels that IRSAD doesn't provide. Out of scope absent new annotation work.
3. **Two-stage classifier (deferred)** — changes the inference contract; ADR-0001 explicitly deferred this pattern.

ADR-0012 explicitly flags the Stage 2 architecture-revision as the **paired cv-ml workstream** alongside the Stage 2 corpus adoption. Multi-corpus training alone (Stage 3 work) won't fix the class-semantic limitation — the limitation lives in the mask-synthesis protocol, not in corpus diversity (per the GWHD precedent in the 58th audit-doc follow-up's per-domain 0.73-4.03 MAE range surviving 18-source training).

---

## Consequences

### Positive

- **Cross-domain structural consistency**: all four domains now have framework ADRs (ADR-0004 substation / ADR-0005 agriculture / ADR-0008 methane / **ADR-0012 solar**). No more "solar is the outlier".
- **Stage 2 candidate roster is documented**: three publicly-distributable candidates with verbatim CC-BY-4.0 / Apache-2.0 licenses verified on host pages 2026-05-26.
- **Class-semantic limitation has a flagged Stage 2 architecture-revision path**: not just a Stage 2 corpus adoption.
- **Honest-scope re-verification discipline carries forward**: per the 61st audit-doc follow-up's hardening, candidates with unverifiable licenses (SPA pages) are DEFERRED rather than ADOPTED.
- **Per-tenant Candidate 5 framing is honest about the regulatory landscape** — solar PV is substantially less-regulated than substation (no NERC CIP / CEII overlay).

### Negative

- **No Stage 2 SELECTION is made.** Operators reading this ADR get a framework, not an adopted corpus. Selection requires a separate follow-up ADR per Stage 2 selection.
- **The strongest cross-team held-out candidates are SMALL** (~1,277 combined frames vs IRSAD's 20,000). Held-out F1 + per-class breakdown will have higher variance than the in-distribution baseline.
- **Same-author backstop for Candidates 2 + 3**: both authored by Pruthviraj et al. at Tshwane. Different protocols + drone fleet + sensors = legitimately cross-team in the operational sense, but academically the cross-team independence claim is partial.
- **No NIST / IEEE / EPRI / vendor solar thermal datasets identified as publicly adoptable today.** The candidate roster is academic-only OR per-tenant.
- **Stage 1 alternatives are weak** if IRSAD's MIT license becomes blocked. The platform's existing IRSAD copy at `_external/InfraredSolarModules/extracted/` retains MIT in perpetuity per the snapshot, but future refreshes would be blocked. Backstops (Stage 2 candidates as fallback Stage 1; per-tenant Candidate 5; synthetic fallback) are documented but smaller / per-tenant / non-progressive.

### Out of scope (for this ADR; explicit follow-ups)

- **Per-corpus Stage 2 adoption ADR** (the Mendeley + HuggingFace selection — analogous to ADR-0006 GWHD / ADR-0007 HF AndrzejDD / ADR-0011 AVIRIS-NG).
- **Stage 2 architecture revision** (class-aware mask synthesis per the cv-ml recommendation). Authored as a sibling ADR if the architecture change is non-trivial; otherwise folded into the Stage 2 adoption workstream's audit-doc follow-up.
- **Stage 3 cross-corpus training** (combined IRSAD + Mendeley + HuggingFace corpora with hand-annotated mask correction pass).
- **Per-tenant Candidate 5 onboarding** (per-tenant DPA addendum work; external coordination).
- **Radiometric calibration grounding** — IRSAD remains non-radiometric per `adapt_irsad_to_npz.py:209`'s [10°C, 50°C] remap; `delta_t_c` values from `hotspot_unet-0.2.0-candidate` are not real Celsius. Any future corpus must be evaluated for radiometric grounding; if absent, the same caveat carries forward.
- **Chip-vs-ortho distribution-shift mitigation**: IRSAD chips are single-module crops; production captures are stitched orthos. The two distributions diverge in ways no IRSAD-or-Mendeley-based training resolves at the corpus level.
- **NETA-style severity-tier ground truth**: solar lacks the NETA equivalent; IEC TS 62446-3 severity is single-sourced at `tnv/classify.py`.

---

## Alternatives considered

### Alternative A — Do not author ADR-0012; leave solar's structural inconsistency

Rejected. The framework-vs-selection ADR split is the platform's discipline pattern for real-data adoption work; solar's ADR-0001 predates it and is therefore inconsistent with the other three domains. The 49th + 60th audit-doc follow-ups explicitly flagged this gap. ADR-0012 closes it without changing the operational posture of `hotspot_unet-0.2.0-candidate`.

### Alternative B — Adopt all three Stage 2 candidates (Mendeley 2 + 3 + HuggingFace 4) immediately

Rejected as not a framework decision. ADR-0012 enumerates candidates; the actual selection ADR(s) per Stage 2 adoption are separate follow-ups.

### Alternative C — Skip Stage 2 held-out work; pursue Stage 2 architecture revision (class-aware mask synthesis) only

Considered, partially adopted. The architecture revision IS flagged in ADR-0012 §Decision as the paired cv-ml workstream. But the platform's discipline is to have BOTH a cross-team held-out (per the 57th-59th + 60th audit-doc follow-ups for the other three domains) AND architecture work — they're complementary, not substitutes. Stage 2 corpus adoption + architecture revision together close the 59th-follow-up gap.

### Alternative D — Adopt the per-tenant Candidate 5 path immediately, skip Stage 2 public-corpus held-out

Rejected. Per-tenant Candidate 5 requires onboarded utility-scale solar operator — external coordination; not single-session. ADR-0012 enumerates Candidate 5 as the OPERATIONAL path but Stage 2 public-corpus held-out is the cleaner near-term win.

### Alternative E — Adopt Kaggle `pkdarabi/solarpanel` or Roboflow solar-thermal pages despite SPA-rendered license blocker

Rejected per the 61st audit-doc follow-up's hardened discipline. Unverifiable license = DEFER until operator browser verification. Same posture as the Roboflow substation rejection.

---

## Verification

- **Candidate dataset URLs (verified 2026-05-26 via parallel compliance + cv-ml agent WebSearch + WebFetch pass)**:
  - IRSAD (Candidate 1): `https://github.com/RaptorMaps/InfraredSolarModules` (MIT verified in local `_external/InfraredSolarModules/LICENSE` 2026-05-26)
  - Mendeley 82vzccxb6y (Candidate 2): `https://data.mendeley.com/datasets/82vzccxb6y/2` (CC BY 4.0 verbatim 2026-05-26)
  - Mendeley 5ssmfpgrpc / PVMD (Candidate 3): `https://data.mendeley.com/datasets/5ssmfpgrpc/1` (CC BY 4.0 verbatim 2026-05-26)
  - HuggingFace Manishsahu53 (Candidate 4): `https://huggingface.co/datasets/Manishsahu53/Solar-Panel-Thermal-Drone-UAV-Images` (apache-2.0 verbatim 2026-05-26)
- **License snapshot age**: 2026-05-26. Re-verification required at adoption per Selection Criterion 3 (the ADR-0007 §192 precedent — license snapshots can drift).
- **Selection-criteria threshold cross-references**:
  - Criterion 1 (sample size) cross-references the 59th audit-doc follow-up's cross-sample held-out F1 + per-class breakdown (which set the expectations for a defensible Stage 2 held-out signal).
  - Criterion 2 (annotation completeness) cross-references the 59th audit-doc follow-up's CLASS-SEMANTIC LIMITATION finding — the gap requires per-pixel polygons distinguishing defects from non-defect thermal heterogeneity.
  - Criterion 3 (license compatibility) cross-references `compliance/frameworks/intellectual_property.md` §3.1 + the 61st audit-doc follow-up's Roboflow rejection precedent.
  - Criterion 5 (SOC 2 / ISO 27001) cross-references `compliance/frameworks/supplier_relationships.md` §4.1 step 3.
  - Criterion 7 (held-out-site validation) cross-references the cv-ml agent hard rule + the agriculture / substation / methane sibling follow-ups (#57-60) which established the per-domain held-out pattern.

---

## Cross-references

- **Existing solar Stage 1 ADR**: `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` (the IRSAD adoption; predates the framework-vs-selection ADR split; ADR-0012 retroactively complements it without superseding).
- **Sibling framework ADRs**: `docs/adr/ADR-0004-substation-thermal-anomaly-real-data-adoption.md`; `docs/adr/ADR-0005-agriculture-plant-counter-real-data-adoption.md`; `docs/adr/ADR-0008-methane-real-data-adoption.md`. Same structural shape across all four domains.
- **Sibling Stage 1 selection ADRs**: ADR-0006 (GWHD agriculture); ADR-0007 (HF AndrzejDD substation); ADR-0011 (AVIRIS-NG methane).
- **Model card**: `ml/cards/solar/thermal/hotspot_unet.md` — to be updated with the ADR-0012 reference + the Stage 2 candidate roster.
- **Inference head**: `ml/inference/solar/thermal/models/hotspot_unet.py` (`HotspotUNet`; the Stage 2 architecture-revision change site per the cv-ml recommendation).
- **Existing adapter**: `scripts/adapt_irsad_to_npz.py` (`_synthesise_mask`, `_convert_chip`; the Stage 2 mask-synthesis-revision change site).
- **Existing cross-sample held-out eval**: `scripts/eval_solar_hotspot_irsad_held_out.py` (the 59th-follow-up eval surfacing the class-semantic limitation).
- **IP framework**: `compliance/frameworks/intellectual_property.md` §4.2 (training-data IP row to be added at per-corpus Stage 2 adoption).
- **Supplier-relationships framework**: `compliance/frameworks/supplier_relationships.md` §4.1 (Mendeley / Elsevier + HuggingFace Inc. supplier-register row creation at adoption).
- **Audit-doc follow-ups providing context**: 49th (the structural-consistency call-out); 53rd (the verbatim-license verification pattern); 57th-60th (the four-domain cross-distribution held-out workstreams); 61st (the post-Roboflow discipline hardening).
- **Audit-doc follow-up landing this ADR**: 62nd (this ADR's drafting workstream).
