# Phase A inspection checklist

Any **adoption of a new dataset** (Stage 1 OR Stage 2 advancement of any head) MUST satisfy this checklist BEFORE bulk download begins. Established as discipline Layer 3 alongside `candidate-promotion-checklist.md`; codified per the 78th audit-doc follow-up.

The checklist's purpose is to prevent recurrence of the **Stanford withdrawal precedent** (47th audit-doc follow-up): ADR-0009 selected Stanford 2024-2025 Methane Releases (CC-BY 4.0; license verbatim-verified). Adoption-time Phase A inspection of the cocina metadata found the dataset ships **ground-truth ONLY** (gas-flow CSVs + meteorological CSVs + sky-camera images + per-event metadata; ZERO satellite scene files). ADR-0009 had to be honest-withdrawn before any code was written; ADR-0011 (AVIRIS-NG California via ORNL DAAC) was the corrected re-selection. **License verification is necessary but NOT sufficient** — the dataset's actual file format must match the platform's input contract.

The checklist below operationalises that discipline at the moment of adoption, BEFORE the operator IT lead commits to bulk download / commercial license / per-tenant DPA addendum execution.

## Sequencing (the order matters)

Phase A is gated by two prior steps:

1. **License gate first** (per ADR-0008 §Criterion 3 — license explicit on host page; Roboflow rejection precedent at 61st-follow-up).
2. **Operator IT lead initial onboarding** (per `compliance/frameworks/supplier_relationships.md` §4.1 — SOC 2 / ISO 27001 attestation if High-risk supplier).

Phase A inspection runs AFTER #1 and #2 and BEFORE any bulk download, adapter authoring, or per-tenant DPA execution.

## The checklist

### Source authority
- [ ] **Verbatim license text** quotable from the host page (per ADR-0008 §Criterion 3). Re-verified on the date of this Phase A inspection — NOT relied on from an ADR's snapshot date.
- [ ] **Attribution / citation** verbatim available (CC-BY 4.0 + Apache-2.0 + CC0-NASA-Earth-Science-Data-Policy all carry attribution conventions even when license doesn't legally require it).
- [ ] **Authority of distribution** — confirmed via OFFICIAL channel (ORNL DAAC / HuggingFace / Mendeley / publisher's official URL). NOT a third-party mirror.

### Structural fitness
- [ ] **Dataset ships the input modality the model consumes** (NOT just ground-truth annotations or metadata). Stanford withdrawal precedent: cocina JSON listed 12 satellite instruments but the public release contained NO satellite scenes — only gas-flow CSVs + meteorological CSVs + sky-camera images. Phase A would have caught this in ~10 minutes via the cocina metadata fetch.
- [ ] **Sample structure matches the head's input contract**:
  - For per-pixel segmentation heads: per-image + per-pixel labels OR derivable annotation (e.g., bbox → density-map per ADR-0006 GWHD precedent).
  - For per-tile classification heads: per-image class labels OR per-bbox crop labels (AndrzejDD precedent per ADR-0007).
  - For per-pixel column-density heads: radiometric value per pixel (AVIRIS-NG ch4.tif per ADR-0011 precedent).
- [ ] **Sample scale meets ADR-0008 §Criterion 1 thresholds** for the head's promotion gate. Below threshold = adoption produces a `-candidate` ceiling, not a `-shadow` advancement.
- [ ] **Coordinate-reference system documented** (for georeferenced data). EPSG code OR equivalent; working agreement #4 requires CRS recorded on every artifact.
- [ ] **File format is parseable by the platform's existing adapter toolchain** (numpy / rasterio / geopandas / pillow / PIL / opencv-python). Exotic formats (vendor-proprietary binary, custom container) require adapter-shape extension work that doubles adoption cost.

### Discipline alignment
- [ ] **Adoption-time file-format probe** completed via dataset's metadata API:
  - CMR / NASA Earthdata granule listing (for NASA-distributed)
  - HuggingFace tree API (for HF Hub datasets)
  - Mendeley file API (where folder structure is exposed; per the PVMD precedent flagged in ADR-0012 §Decision)
  - Direct file listing if the dataset ships via S3 / FTP
- [ ] **Probe found expected file shapes + counts** (not vapor — verify the dataset is REAL and the metadata reflects deliverable content).
- [ ] **Access mechanism documented** (curl / git LFS / API token / Earthdata Login / per-tenant DPA execution). If access requires authentication, the auth pattern is documented (per memory `nasa_earthdata_auth_pattern` for NASA EDL).
- [ ] **Windows-friendly access mechanism verified** — `curl --ssl-no-revoke` OR `requests verify=False` OR equivalent for the platform's Windows-schannel context (37th-follow-up lesson).

### Compliance gates
- [ ] **No regulatory blocker** for the platform's deployment context:
  - NERC CIP-011-3 BCSI / FERC CEII implications surfaced if substation (ADR-0004 §Why constrained).
  - CIPSEA / farmer-confidential implications surfaced if agriculture (ADR-0005 §Candidate 6).
  - NDA / per-tenant DPA flow-through documented if commercial-by-default.
- [ ] **License terms compatible with the platform's commercial use case** (per `compliance/frameworks/intellectual_property.md` §3.1 license inventory). Research-only-by-default licenses (Agriculture-Vision precedent per ADR-0005 §Candidate 1) require explicit commercial-engagement separation.
- [ ] **Attribution propagation path** documented — verbatim attribution string preserved in adapter constant + MANIFEST.json + training-run JSON + model card + IP framework §4.2 row.

### Operational fitness
- [ ] **Estimated bulk download size** documented; storage cost considered if external (S3, etc.).
- [ ] **Estimated adapter wall-clock** documented (per the AVIRIS-NG precedent at ADR-0011 §Step 5: 100 ch4.tif flights / 5.5 GB / 31 min via EDL bearer-token; adapter v2 took ~87 min for 87,068 train + 10,000 val tiles).
- [ ] **No vendor-proprietary tooling** required for download / parsing (the platform's adapter toolchain must be sufficient).

## STOP conditions

Phase A WITHDRAWS the adoption if ANY of:

- **Dataset is ground-truth-only without imagery** — Stanford precedent. Honest-withdrawal pattern (47th-follow-up) triggers: revise the selection ADR to status WITHDRAWN; identify a replacement candidate per the framework ADR; document the withdrawal in the audit doc.
- **License terms are research-only AND platform deployment is commercial** — require explicit per-engagement commercial agreement separation (Agriculture-Vision precedent). May not be a strict STOP if the commercial agreement is in flight; but is a STOP if the commercial pathway is unavailable.
- **Access mechanism requires resources the platform cannot provision** — e.g., institutional-only login (PVEL-AD precedent per ADR-0012 §Rejected), commercial subscription beyond budget, hand-signed forms with multi-week processing.
- **File format incompatible with platform adapter toolchain** — exotic vendor binary, custom container requiring vendor SDK, encrypted-without-key.

When STOP triggers, the platform's discipline patterns engage:
- **Honest withdrawal** (47th-follow-up pattern): document why the candidate failed Phase A; revise the framework ADR's "Rejected / deferred" section; identify the next candidate per the framework ADR's roster.
- **Honest documentation** in the audit doc: brief follow-up entry referencing the framework ADR's candidate roster + which row moves to REJECTED.
- **NO bulk download proceeds** until a different candidate passes Phase A.

## Why this checklist is separate from the candidate-promotion checklist

`docs/templates/candidate-promotion-checklist.md` runs at PROMOTION time (after training is complete; gates the `*-candidate.pt` ship). This Phase A checklist runs at ADOPTION time (BEFORE training begins; gates the bulk download).

The two are sequential: Phase A inspection → bulk download → adapter authoring → training → candidate-promotion checklist → `*-candidate.pt` ship. Both are documentation discipline, not CI gates. The platform's single-developer + human-in-loop pattern means neither is enforced by tooling; the audit-doc series is the corrective record when items are missed.

## Codified precedents

- **Stanford withdrawal (47th-follow-up)**: the canonical Phase A failure. ADR-0009 → ADR-0011 supersession.
- **Roboflow rejection (61st-follow-up)**: the canonical license-gate failure. ADR-0007 §Alternative A REJECTED.
- **PVMD deferral (per ADR-0012 §Decision)**: access-mechanism-blocker pattern (Mendeley API folder traversal limitation; not a license issue).
- **AndrzejDD adoption (ADR-0007 + 67th-follow-up retroactive review)**: the canonical Phase A pass + subsequent retroactive review surfacing class-coverage + thermal-modality limitations that drive Stage 2.

## Where this isn't enforced by tooling

Same caveat as the candidate-promotion checklist: this is documentation discipline, not a CI gate. The platform's current pattern means a pre-bulk-download hook would create more friction than it prevents. The audit-doc series + the framework ADRs' explicit Phase A references are the load-bearing controls.

If the platform transitions to multi-developer flow, this checklist + the candidate-promotion checklist both become PR-template chunks. Out of scope today.

## Related discipline patterns

- Memory: `phase_a_inspection_discipline.md` (the discipline this checklist operationalises).
- Memory: `nasa_earthdata_auth_pattern.md` (the auth pattern this checklist references for NASA-distributed candidates).
- Honest withdrawal (47th-follow-up; ADR-0009 → ADR-0011).
- License verbatim verification on host page (61st-follow-up; Roboflow rejection).
- ADR-0008 §Criterion 3 (license-explicit-on-host-page).

This checklist is the **operationalised** form of Phase A discipline at the moment of dataset adoption. Use it as a self-check; the audit-doc series is the corrective record when items are missed.
