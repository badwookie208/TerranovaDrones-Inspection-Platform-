# Intellectual Property Rights Framework — TerranovaDrones Inspection Platform

| Field | Value |
|---|---|
| Version | v1.0 — 2026-05-23 |
| Document owner | `<TODO: assign per compliance/frameworks/succession_plans.md §2.1 + §2.3 — Platform owner (governance) + Counsel (legal review of IP terms); per-deployment instances at compliance/runbooks/owner_succession.md + compliance/runbooks/counsel_succession.md>` |
| Compliance agent | `compliance` (Anthropic Claude Code agent persona) |
| Authoring trigger | `compliance/frameworks/iso_27001_control_map.md` Section 2.4 A.5.32 (Intellectual property rights — currently **Implemented**; refreshed from **Implemented** (without "basic" qualifier) to **Implemented (basic)** by this framework); Section 1 A.18.1.2 (the 2013 predecessor — same refresh trail); twenty-eighth follow-up in `docs/compliance/regulatory-threshold-audit-2026-05-22.md`. The twenty-seventh follow-up identified A.5.32 as the cleanest single-artefact next candidate ("currently anchored to the DPA template generic IPR clause + the platform's own code IP; an explicit IPR-handling framework per the operator + per-tenant cross-IP boundaries could close it from `Implemented` (existing) to `Implemented (basic)` with a documented framework"). |
| Companion artefacts | `compliance/frameworks/supplier_relationships.md` (vendor categories carrying IP-sensitive products — Categories 8 / 9 / 10 / 11 covered in Section 2 + Section 4); `compliance/frameworks/cloud_service_governance.md` §2 (vendor IP terms — W&B / Databricks Managed MLflow); `compliance/frameworks/vulnerability_management.md` §2 + §5 (SBOM emission via pip-audit covers the per-package license metadata input for §3 of this framework); `compliance/agreements/non_disclosure_agreement_template.md` §9 (no-license / IP grants — cross-referenced); `compliance/agreements/data_processing_addendum_template.md` §3-§4 (customer-supplied IP handling — refreshed cross-reference); `compliance/frameworks/privacy_pii_protection.md` §5 row 7 (automated decision-making + model card decision logic — intersects with model IP); `compliance/frameworks/data_leakage_prevention.md` §3 (IP-sensitive material egress matrix); `compliance/frameworks/access_control_policy.md` §2 (six-role taxonomy — Platform owner row for first-party code IP); `requirements.txt` (pinned Python dependencies — per-package license verified in Section 3); `ml/cards/<domain>/<head>.md` (model cards documenting model_version provenance + training-data license posture); CLAUDE.md working agreement #4 ("Model version + CRS must be recorded with every derived artifact" — IP traceability anchor). |
| Review cadence | Annual minimum (Section 7); sooner on any of: a new pinned Python dependency added to `requirements.txt`; a new commercial vendor SDK adopted (DJI / FLIR / Pix4D / Agisoft / new equivalent); a new training dataset adopted (per ADR per `compliance/runbooks/change_management_procedure.md` §6.3); an upstream license change in any pinned package (especially `simplekml` LGPL-3.0+ row); a redistribution decision (platform owner contemplates external deployment / source release); a customer IP claim or takedown notice received per Section 6. |
| Standards referenced | ISO/IEC 27001:2013 A.18.1.2 (Intellectual property rights — preserved in the 2013 cross-walk); ISO/IEC 27001:2022 A.5.32 (Intellectual property rights — primary anchor); SPDX License List v3.24 (per-package license identifier surface in Section 3); CycloneDX v1.5 (SBOM format emitted by `bin/tnv-sca-scan.ps1 -EmitSBOM` per `compliance/frameworks/vulnerability_management.md` §5; SBOM is the machine-readable companion of Section 3's per-package license table); GNU LGPL-3.0+ (the single non-permissive runtime dependency per Section 3 — `simplekml`); American Security Drone Act of 2023 + FY25 NDAA Section 1709 (cross-reference per supplier-relationships framework Section 3.1 — drone SDK federal-procurement sensitivity); 31 CFR 587 (cross-reference per supplier-relationships framework Section 3.3 — Agisoft Metashape OFAC-screening sensitivity); 17 U.S.C. (Copyright Act — first-party code IP); 35 U.S.C. (Patent Act — no platform-side patents asserted today); 15 U.S.C. § 1051 (Lanham Act / Trademark Act — no platform-side trademarks asserted today). |

## Preamble — read first

**Operational reference; not legal advice. Per-redistribution
counsel review required before any external distribution decision.
License compatibility, derivative-works analysis, and per-tenant IP
cross-boundary determinations are operator-IT-team-plus-counsel
responsibilities; the framework documents the platform's IP inventory,
verified license posture, and operational anchors but does not opine
on counsel-scope questions.**

This document is the platform's framework for the **identification,
governance, and proper attribution** of all intellectual property that
flows through its runtime. It is the contract-level anchor a tenant
auditor will reach for when a CAIQ IPY-01 / IPY-02 question, a SIG
Lite Section G (Asset & Information Management) IP question, a
customer-RFP IP-handling section, or a regulator-style ISO 27001 A.5.32
evidence request names "intellectual property rights", "OSS license
compliance", "model IP", or "third-party IP" by file type.

**Honest opening — the platform consumes IP from many distinct sources.**

- The **platform's first-party code** (in `tnv/` / `ml/` / `thermography/` /
  `frontend/` / `geo/` / `compliance/`) is the platform owner's
  copyright; no LICENSE file exists at repo root today (Section 7
  flags this as a `<TODO: confirm and codify>`).
- The **pinned Python runtime dependencies** in `requirements.txt`
  (verified 2026-05-23 to be a 22-package set including transitive
  pip-audit + pytest dev-deps) carry per-package OSS licenses spanning
  BSD-3-Clause / MIT / Apache-2.0 (permissive majority) and **one
  LGPL-3.0+ package — `simplekml`** (Section 3 + Section 5).
- The **commercial vendor SDKs** (DJI Mobile SDK / Payload SDK; FLIR
  Atlas SDK; Pix4D bindings) carry per-vendor commercial licenses with
  derivative-works restrictions enumerated per supplier-relationships
  framework §3.1-§3.3.
- The **cv-ml-produced model checkpoints** (`.pt` files under
  `ml/training/<domain>/checkpoints/`) are the platform owner's
  derivative work; per-model provenance is documented in
  `ml/cards/<domain>/<head>.md` per CLAUDE.md working agreement #4.
- The **customer-supplied imagery + metadata** is tenant IP processed
  under the per-tenant DPA; platform retains only the limited
  processing license needed to perform the services.
- The **derived deliverables** (analysis JSON / XLSX / KML / HTML
  reports) are tenant-owned derivations of tenant raw imagery;
  platform retains underlying code / model copyright per the master
  agreement.

The framework refreshes ISO/IEC 27001:2022 A.5.32 from **Implemented**
(without "basic" qualifier — anchored to the DPA template's generic
IPR clause + the per-model-card training-data license posture) to
**Implemented (basic)**. The "basic" definition: unified IP class
inventory (Section 2) + per-package license inventory for pinned deps
(Section 3) + model + training-data IP posture (Section 4) +
cross-license interactions documented (Section 5) + IP infringement /
takedown procedure (Section 6) + honest scope statement (Section 7).
**Advanced** (not implemented) would mean automated SBOM-driven
license scanning (FOSSA / ScanCode Toolkit / OSS Review Toolkit /
Snyk License Compliance / GitHub Dependency Graph license surface),
continuous license-policy enforcement in a CI gate, and a
contract-management system holding the per-vendor commercial license
inventory. **None of those tools are on the platform's roadmap**;
see Section 7 for the honest scope statement.

---

## Section 1 — Purpose & scope

### 1.1 Purpose

This document defines IP rights protection as the platform's
commitment to **identify, govern, and properly attribute** all
intellectual property that flows through the platform's runtime and
its deliverables. It does this at six levels:

- **IP class inventory** — nine documented IP classes spanning
  platform first-party code, pinned Python dependencies (OSS), drone
  SDK + camera firmware, model checkpoints (cv-ml-produced), training
  data, customer-supplied imagery + metadata, derived deliverables,
  audit logs, and documentation (Section 2). Each class
  cross-references its authoritative platform-side anchor and the
  specific control that enforces the corresponding posture.
- **License inventory for pinned dependencies** — a verified
  per-package table covering every entry in `requirements.txt`
  (verified 2026-05-23 against PyPI metadata), with explicit flagging
  of the single non-permissive runtime dependency (`simplekml`
  LGPL-3.0+) and its redistribution implications (Section 3).
- **Model + training data IP** — three sub-sections covering model
  checkpoint ownership, per-dataset training-data IP posture, and
  customer-supplied imagery IP retention (Section 4).
- **License compatibility analysis** — cross-license interactions to
  watch (Section 5), with a single honest finding (Section 5.4 —
  redistribution requires either replacing `simplekml` or fulfilling
  LGPL obligations).
- **IP infringement / takedown procedure** — a short procedure
  documenting how the platform handles IP claims (Section 6).
- **Honest scope statement** — what "basic" means, what is NOT closed
  by this framework, document control (Section 7).

The framework refreshes ISO/IEC 27001:2022 A.5.32 from **Implemented**
(without "basic" qualifier) to **Implemented (basic)** as the
framework's primary anchor.

### 1.2 In scope

The framework is in scope for:

- **All nine IP classes documented in Section 2** — first-party code,
  pinned Python deps (OSS), drone SDK + camera firmware, model
  checkpoints, training data, customer-supplied imagery + metadata,
  derived deliverables, audit logs, documentation.
- **All Python dependencies pinned in `requirements.txt`** — the
  per-package license inventory in Section 3.
- **All four operational domains** — solar (PV thermal), methane
  (oil & gas), substation (NERC CIP), agriculture (CIPSEA-aligned) —
  for the model + training data IP analysis in Section 4.
- **The cross-license interactions in Section 5** — including the
  LGPL-3.0+ `simplekml` flag and the commercial vendor SDK
  derivative-works analysis.
- **IP infringement / takedown handling** at the platform's audit
  position (Section 6).

### 1.3 Out of scope

The framework is out of scope for:

- **The customer's downstream use of delivered artifacts.** When the
  platform produces a deliverable (analysis JSON / XLSX punchlist /
  KML / HTML report) under the per-tenant DPA, the tenant's onward
  distribution, sublicensing, or republication is the tenant's
  controller-scope decision per `compliance/agreements/data_processing_addendum_template.md`
  §0-§1. The platform retains code + model IP; the tenant retains the
  derived work IP; the tenant's downstream use is the tenant's IP
  governance program.
- **The operator's broader business IP portfolio.** Operator IT team's
  trademarks, registered patents, internal R&D projects beyond the
  platform, marketing collateral, sales materials, and unrelated
  corporate IP are the operator IT team's scope. This framework
  concerns the IP flowing through the **platform** specifically.
- **Counsel-scope license-compatibility determinations.** When a
  cross-license interaction in Section 5 names an ambiguous situation
  (e.g., "redistributing a derivative work bundling DJI SDK output"),
  the per-engagement counsel review is the controlling determination;
  this framework documents the OPERATIONAL inputs to that review, not
  the legal conclusion.
- **Patent assertions.** The platform does not assert any patents.
  Customers asking "do you hold any patents covering platform
  technology?" get a documented No per Section 2 row 1.
- **Trademark management.** The platform does not register or assert
  any trademarks beyond informal use of the "TerranovaDrones" name.
  Customers asking trademark-related questions get a documented
  honest scope per Section 7.
- **Open-source contributions outside the platform.** Operator IT team
  members may contribute to upstream OSS projects (numpy, PyTorch,
  geopandas, etc.) under their personal capacity; those contributions
  follow the upstream project's contribution licensing terms and are
  out of scope for this framework.

---

## Section 2 — IP class inventory

This is the master table and the navigation hub for downstream
framework lookups. The nine classes are derived from the platform's
runtime IP surface by grouping per-source IP origin and per-license
binding.

| # | Class | Definition | License / ownership | Platform-side control | Cross-reference |
|---|---|---|---|---|---|
| 1 | **Platform first-party code** | All code authored by the platform owner under `tnv/` / `ml/` (inference + training + cards) / `thermography/` (extract / classify / render / standards / calibration) / `frontend/` / `geo/` / `compliance/` / `scripts/` / `tests/` / `bin/`. | Platform owner (TerranovaDrones, Inc.); license `<TODO: confirm and codify>` — no LICENSE file exists at repo root as of 2026-05-23 (verified via Glob against repo root). Platform stance defaults to all-rights-reserved proprietary in the absence of a posted license. | Git history (commit SHA + author per `change.merged` audit event registered in `tnv/audit_log.py::KNOWN_EVENT_TYPES`); `reviewer` agent pre-merge review per CLAUDE.md working agreement #7; `compliance/runbooks/change_management_procedure.md` §6.1 (first-party source code change category). | This framework Section 7 + `compliance/frameworks/access_control_policy.md` §2 (Platform owner row) + `compliance/runbooks/change_management_procedure.md` §6.1 |
| 2 | **Pinned Python dependencies (OSS)** | Every package in `requirements.txt` (verified 2026-05-23 to be 22 explicit pins spanning the scientific Python / geospatial / ML inference / report-generation / dev-tools surface). Each package carries its own OSS license. | Per-package OSS license (see Section 3 verified inventory). Permissive majority: BSD-3-Clause / MIT / Apache-2.0 / PSF / MIT-CMU. Single non-permissive: `simplekml` LGPL-3.0+ (Section 3 + Section 5). | `bin/tnv-sca-scan.ps1 -EmitSBOM` (CycloneDX v1.5 SBOM emission per `compliance/frameworks/vulnerability_management.md` §5 — license metadata is part of the per-component SBOM payload); weekly + advisory-triggered SCA cadence per vulnerability-management framework §3A; per-PR `requirements.txt` change category per change-management procedure §6.2; per-package license inventory in Section 3 of this framework. | This framework Section 3 + Section 5 + `compliance/frameworks/vulnerability_management.md` §2 + §5 |
| 3 | **Drone SDK + camera firmware** | DJI Mobile SDK (MSDK) / Payload SDK (PSDK) for Mavic / M30T / M3T / Matrice 350 RTK; FLIR Atlas SDK for radiometric extraction; Pix4D bindings for photogrammetry; Workswell GIS / MicaSense Altum API / Sentera 6X bindings as relevant per Category 9 in supplier-relationships §2. | Per-vendor commercial license. Typically royalty-free for end-use of the SDK; **restricted for derivative works** that incorporate SDK source or headers into redistributed platform binaries. NDAA Section 1709 federal-procurement sensitivity for DJI / Autel per supplier-relationships §3.1; OFAC-screening sensitivity not applicable to vendor SDKs in this category. | Per-tenant DPA references vendor SDKs that the platform uses on behalf of the tenant (`compliance/agreements/data_processing_addendum_template.md` §10 + Annex A sub-processor list per `compliance/agreements/sub_processor_list_template.md`); supplier-relationships framework §3.1 (drone hardware + SDK) + §3.2 (camera + thermal sensor) inventory the vendors + per-vendor sensitivity flags; NDA template §9 (no license / IP grants) preserves the platform owner's IP irrespective of vendor SDK consumption. | `compliance/frameworks/supplier_relationships.md` §3.1 + §3.2 + `compliance/agreements/non_disclosure_agreement_template.md` §9 |
| 4 | **Model checkpoints (cv-ml-produced)** | Trained `.pt` files emitted by `ml/training/<domain>/*.py` under `ml/training/<domain>/checkpoints/` — e.g., `hotspot_unet-0.2.0-candidate.pt`, `crop_stress_segmenter-0.1.0-candidate.pt`, the methane / substation / agriculture per-head checkpoints. The model **architecture** (U-Net, YOLO, etc.) is well-known and not platform IP; the **specific learned weights** are the platform's derivative work. | Platform owner (derivative work of the training data per cv-ml hard rule "Never train on a dataset that lacks a documented license and provenance" per `.claude/agents/cv-ml.md`). Per-model derivative-work posture is documented per model card (Section 4.1). | Model version (`scaffold` → `candidate` → `shadow` → `prod`) stage progression locked at the per-domain `MODEL_VERSION_REGISTRY` in `ml/inference/<domain>/_version.py`; per-domain publishability gate refuses non-`-prod` records for customer-facing deliverables; per-model `ml/cards/<domain>/<head>.md` carries the dataset license posture + intended-use bounds + architecture provenance; CLAUDE.md working agreement #4 ("Model version + CRS must be recorded with every derived artifact"). | `ml/cards/<domain>/<head>.md` + CLAUDE.md WA#4 + `compliance/frameworks/privacy_pii_protection.md` §5 row 7 (automated decision-making) |
| 5 | **Training data** | Synthetic data (in-repo via `scripts/generate_*_synthetic_dataset.py`; platform-owner copyright) + real datasets (e.g., IRSAD adapted for solar hotspot per `ml/cards/solar/thermal/hotspot_unet.md`; Agriculture-Vision pending per `ml/cards/agriculture/crop_stress_segmenter.md`). | Mixed: **synthetic** = platform-owner copyright (generator code + generated tiles); **real datasets** = per-dataset license. IRSAD (Raptor Maps `github.com/RaptorMaps/InfraredSolarModules`) is **MIT** per the published repo (verified 2026-05-23 against the hotspot_unet model card); Agriculture-Vision (UMN / Intelinair, 2020) is research-only by default per the agriculture model card and requires a separate commercial-use agreement (ADR pending per Section 4.2). | Per-dataset ADR documented under `docs/adr/` (e.g., `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` per the hotspot_unet model card); per-model-card training-data section carries the source + repo + license + citation + adaptation notes; change-management procedure §6.3 (model version stage progression change category) gates dataset adoption. | `ml/cards/<domain>/<head>.md` + `docs/adr/ADR-NNNN-*-dataset.md` + Section 4.2 of this framework + `compliance/frameworks/independent_security_review_roadmap.md` §3 (independent review surface) |
| 6 | **Customer-supplied imagery + metadata** | All content under `<site_dir>/raw/` (raw JPEGs / thermal radiometric / multispectral TIFFs) + `site.toml` (per-tenant configuration including `[customer].name`, `[flight].pilot`, `[site].location`, the per-domain `tenant_id`) + extraction-stage intermediate artefacts under `<site_dir>/extraction/`. | **Tenant retains ownership.** The platform processes under a limited license per DPA §3-§4 (processing instructions: not aggregated across tenants without explicit instruction; not trained on without explicit authorisation). | Working agreement #2 (tenant isolation is non-negotiable — every query, every storage path, every export); 24 pytest invariants in `tests/test_invariants.py` (`_ISOLATION_CASES` and analogous lists per domain); `tnv/ingest_scrub.py` EXIF deny-list scrub at ingest (preserves operator-side raw source; produces a scrubbed copy for downstream processing); DPA §3-§4 binds the tenant's IP retention + the platform's limited processing license; cv-ml hard rule "Never train on a dataset that lacks a documented license and provenance" (`.claude/agents/cv-ml.md`); compliance hard rule "Never put PII (faces, license plates) into training datasets without documented blurring/consent" (`.claude/agents/compliance.md`). | `compliance/agreements/data_processing_addendum_template.md` §3-§4 + `.claude/agents/cv-ml.md` + `.claude/agents/compliance.md` + `compliance/frameworks/privacy_pii_protection.md` §2 class 4 + class 6 |
| 7 | **Derived deliverables (analysis JSON + XLSX/KML/HTML reports)** | Files emitted under `<site_dir>/deliverable/` after `frontend/app.py::_do_generate_report` has run — including `analysis/*_detections.json`, per-domain XLSX punchlists, KML / GeoJSON / HTML reports, methane production-loss / substation thermal severity / agriculture vigor zonal summaries. | **Tenant owns the derivation** (the derived work is a service output under the master agreement; the tenant retains the IP in the deliverable's content). **Platform owner retains** the underlying code + model copyright that produced the derivation. | Publishability gate refuses non-`-prod` model versions for customer-facing deliverables (per-domain `_is_publishable_model_version` in `tnv/<domain>.py`); masking pipeline (`tnv/masking.py`) applies at export time per the operator's chosen `MaskingPolicy`; DLP egress matrix in `compliance/frameworks/data_leakage_prevention.md` §3 governs per-classification × channel egress; `deliverable.egressed` audit event captures per-deliverable channel + sensitivity + recipient + masking-policy summary; `deliverable.written` audit event captures per-deliverable creation. | `compliance/frameworks/data_leakage_prevention.md` §3 + `tnv/masking.py` + `compliance/agreements/data_processing_addendum_template.md` §11 (DLP + egress channels) + `compliance/frameworks/access_control_policy.md` §4.4 (publishability gate) |
| 8 | **Audit logs** | Files at `<site_dir>/analysis/audit_log.jsonl` — append-only, atomic-per-line JSONL emitted by `tnv/audit_log.py::emit()` covering the 21 documented event types in `KNOWN_EVENT_TYPES` (pipeline lifecycle / detection / publishability / review / NERC CIP / data classification / masking / EXIF / destruction / cloud sub-service / external review / DLP egress / SCA / change merge). | **Platform owner retains** copyright on the schema + format + the 21-event registry. **Tenant data within** (the `tenant_id` + per-event `details.*` payload) is tenant IP under the DPA flow-through. | Append-only contract per `tnv/audit_log.py::emit()` (opened in `"a"` mode, atomic per-line write, flush-after-write, never seeked / compacted / overwritten); HMAC tamper-evidence per `compliance/audit_log_retention.md`; `tnv/masking.py::mask_audit_log_event` + `mask_audit_log_file` (export-time only; source `audit_log.jsonl` is never modified); pytest invariants in `tests/test_invariants.py` (section H) lock the append-only contract + the 21-event registry expectation. | `compliance/audit_log_retention.md` + `tnv/audit_log.py` + `tnv/masking.py` + `compliance/frameworks/privacy_pii_protection.md` §2 class 9 (audit-trail metadata) |
| 9 | **Documentation (frameworks + runbooks + ADRs + model cards)** | All Markdown under `compliance/` (14 frameworks + 7 runbooks + 5 agreement templates + 2 questionnaires + 5 jurisdiction docs + 5 audit artefacts as of 2026-05-23) + `docs/adr/` (per-domain architecture decision records) + `docs/compliance/regulatory-threshold-audit-2026-05-22.md` + `ml/cards/<domain>/<head>.md` (13 model cards across four domains). | Platform owner; license `<TODO: confirm and codify>` per Section 7 — typically same as code IP for the framework + runbook + agreement-template + audit-doc surface; per-vendor questionnaire docs (CAIQ + SIG Lite templates) paraphrase question text under the vendor's published license (CSA CAIQ v4.0.3 is CC-BY 4.0; SIG license is Shared Assessments commercial). | Git history + `change.merged` audit event for every doc commit; `reviewer` agent pre-merge review per CLAUDE.md WA#7; per-doc "Document owner" + "Review cadence" + "Standards referenced" front-matter table convention. | This framework Section 7 + every framework / runbook / agreement / model card |

### 2.1 IP class to surface mapping

The nine classes above span the platform's runtime + deliverable
surfaces:

| Surface | Classes carried |
|---|---|
| Source-code surface (git repo) | 1 (first-party code — primary surface), 9 (documentation — frameworks / runbooks / ADRs / model cards) |
| Python runtime venv | 2 (pinned Python deps — primary surface) |
| Drone / camera SDK integration surface | 3 (drone SDK + camera firmware — primary surface) |
| Model artefact directory (`ml/training/<domain>/checkpoints/`) | 4 (model checkpoints — primary surface), 5 (training data — via MANIFEST.json) |
| Per-tenant site directory (`<site_dir>/raw/` + `site.toml`) | 6 (customer-supplied imagery + metadata — primary surface) |
| Per-tenant deliverable directory (`<site_dir>/deliverable/`) | 7 (derived deliverables — primary surface), 4 (model checkpoint identifiers embedded via `model_version`), 6 (tenant-content derivation) |
| Audit log (`audit_log.jsonl`) | 8 (audit logs — primary surface), 1 (schema-side copyright), 6 (tenant data within) |
| Documentation directories (`compliance/` + `docs/` + `ml/cards/`) | 9 (documentation — primary surface) |

The matrix above is the **navigation key** for any downstream
framework asking "which IP class flows through which surface?"
A tenant auditor asking "what IP class governs the model checkpoint
on the platform owner's laptop?" gets pointed to class 4 + 5 with
the specific provenance documented in the per-domain model card.

---

## Section 3 — License inventory for pinned dependencies

This section enumerates every package pinned in `requirements.txt`
with its actual published license verified against PyPI metadata on
2026-05-23. The verification trail for each row is documented in
the "Notes" column where the license is non-obvious or requires
flagging.

### 3.1 Per-package license table (2026-05-23 verification)

| Package | Version | License (SPDX or canonical) | Notes |
|---|---|---|---|
| numpy | 2.4.5 | BSD-3-Clause | Permissive |
| pandas | 3.0.3 | BSD-3-Clause | Permissive |
| matplotlib | 3.10.9 | PSF-based (Python Software Foundation License — derivative; PSF-2.0 compatible) | Permissive; PyPI metadata strings it as "Python Software Foundation License" |
| scipy | 1.17.1 | BSD-3-Clause | Permissive |
| scikit-image | 0.26.0 | BSD-3-Clause | Permissive |
| scikit-learn | 1.8.0 | BSD-3-Clause | Permissive |
| opencv-python | 4.13.0.92 | Apache-2.0 | Permissive |
| Pillow | 12.2.0 | MIT-CMU (HPND derivative; SPDX License Expression `MIT-CMU` per PyPI 2026-05-23) | Permissive |
| tifffile | 2026.5.15 | BSD-3-Clause | Permissive |
| rasterio | 1.5.0 | BSD-3-Clause | Permissive |
| shapely | 2.1.2 | BSD-3-Clause | Permissive |
| pyproj | 3.7.2 | MIT | Permissive |
| geopandas | 1.1.3 | BSD-3-Clause | Permissive |
| exifread | 3.5.1 | BSD-3-Clause | Permissive (verified PyPI 2026-05-23 — "Available as open source under the terms of the BSD-3-Clause license") |
| torch | 2.12.0 | BSD-3-Clause core + multiple bundled deps (CUDA Toolkit, MKL — proprietary NVIDIA / Intel components when GPU build is installed) | Permissive core; **bundled CUDA/MKL components have separate redistribution restrictions** — flagged for any redistribution decision (Section 5) |
| torchvision | 0.27.0 | BSD-3-Clause | Permissive. Added 2026-05-25 under the 46th-audit-doc-follow-up workstream (negative-result ResNet-18 backbone retry); the package itself stays pinned regardless of that workstream's failure, because future workstreams (focal-loss per-instance, bias-init density head, per-tenant operator data) will likely reuse the torchvision model zoo. PyPI license field "BSD" per 2026-05-25 verification; canonical 3-clause per upstream LICENSE. Pretrained ImageNet weights bundled under the same BSD-3-Clause are cached at `~/.cache/torch/hub/checkpoints/resnet18-f37072fd.pth` for offline reuse. |
| Jinja2 | 3.1.4 | BSD-3-Clause | Permissive |
| openpyxl | 3.1.5 | MIT | Permissive |
| **simplekml** | **1.3.6** | **LGPL-3.0+** (`GNU Lesser General Public License v3 or later (LGPLv3+)` per PyPI 2026-05-23 verification) | **COPYLEFT — sole non-permissive runtime dependency.** Redistribution implications documented in Section 5. For purely-internal use (current platform posture) the license is unconstrained; for distribution / external deployment the platform must EITHER fulfil the LGPL-3.0+ source-availability + dynamic-linking obligations OR replace `simplekml` with a permissive-licensed KML emitter (candidate replacements include `fastkml` BSD-3-Clause or `pykml` BSD-3-Clause). The flag is a **honest finding**, not a current incident — see Section 5.4. |
| streamlit | 1.57.0 | Apache-2.0 | Permissive |
| folium | 0.19.6 | MIT | Permissive (verified PyPI 2026-05-23) |
| streamlit-folium | 0.24.0 | MIT (per upstream repo; PyPI metadata field unset as of 2026-05-23 — verified via the project's `setup.py` / repo license) | Permissive (PyPI license field is empty — repo-level verification used as fallback; flag for next-cycle PyPI metadata fix request to upstream) |
| pytest | 8.3.4 | MIT | Permissive (dev-only — under "# Testing" header in `requirements.txt`) |
| pip-audit | 2.10.0 | Apache-2.0 | Permissive (dev-only — under "# Vulnerability scanning" header in `requirements.txt`) |
| tomli | 2.0.2 | MIT | Permissive (conditional install — `python_version < "3.11"`; today's platform runs Python 3.13.7 so this is not installed in practice) |

### 3.2 License distribution summary

| License | Package count | Packages |
|---|---|---|
| BSD-3-Clause | 13 | numpy / pandas / scipy / scikit-image / scikit-learn / tifffile / rasterio / shapely / geopandas / exifread / torch (core) / torchvision / Jinja2 |
| MIT | 6 | pyproj / openpyxl / folium / streamlit-folium / pytest / tomli |
| Apache-2.0 | 3 | opencv-python / streamlit / pip-audit |
| MIT-CMU (HPND derivative) | 1 | Pillow |
| PSF-based | 1 | matplotlib |
| **LGPL-3.0+** | **1** | **simplekml** |

23 distinct license-pin combinations total (22 verified 2026-05-23 + torchvision row added 2026-05-25 under the 46th-follow-up — one row per `requirements.txt` non-comment non-blank line).

### 3.3 Honest finding — `simplekml` LGPL-3.0+ flag

**Verification trail.** The `simplekml` PyPI page at
`https://pypi.org/project/simplekml/` lists the License field as
"GNU Lesser General Public License v3 or later (LGPLv3+)" and
classifies under OSI Approved :: GNU Lesser General Public License v3
or later (LGPLv3+). The upstream repository (`github.com/eisoldt/simplekml`
historically; check repo at next review cycle for any license change)
publishes the same. Verified against PyPI metadata 2026-05-23.

**Operational implications.**

- **For purely-internal use** (the platform's current single-laptop
  posture): the LGPL-3.0+ license is **unconstrained**. The platform
  installs `simplekml` as a Python package via pip, invokes it
  in-process to emit KML files, and never redistributes the
  `simplekml` source / binary to any external party. This is the
  baseline use case and is fully compliant with LGPL-3.0+ §0-§7.
- **For any future redistribution decision** (e.g., a customer asks
  for a deployable package; the platform owner decides to release a
  source bundle; an OEM partnership requires shipping the platform
  as a self-contained installer): the platform owner MUST either:
  (a) replace `simplekml` with a permissive-licensed KML emitter
  (candidate replacements: `fastkml` BSD-3-Clause; `pykml`
  BSD-3-Clause; `simplekml`-free direct XML emission via the standard
  library `xml.etree.ElementTree`); OR (b) fulfil the LGPL-3.0+
  obligations for the `simplekml` portion of the distribution
  (source availability for the LGPL-licensed portion; dynamic linking
  configuration that allows the receiving party to replace the
  `simplekml` library; conspicuous notice in the distributed materials
  identifying the LGPL-3.0+ component).
- **The flag is a documented finding, not a current incident.** No
  redistribution decision has been made as of 2026-05-23; the
  platform's posture is purely-internal use; no LGPL obligation is
  currently in play. The flag exists so that any future redistribution
  decision triggers per-engagement counsel review with the
  `simplekml` row as the load-bearing input.

### 3.4 PyTorch CUDA / MKL bundled-components flag

The `torch` package distributes a BSD-3-Clause core, but when
installed with GPU support it bundles NVIDIA CUDA Toolkit binaries
(proprietary; NVIDIA SLA) and Intel MKL binaries (proprietary; Intel
End-User License Agreement). For the platform's current single-laptop
CPU-build posture, only the BSD-3-Clause core is installed; the
CUDA / MKL components are not present and no redistribution constraint
applies. For any future GPU-build deployment or redistribution
decision, the bundled-component licenses are part of the
counsel-review input.

### 3.5 Out-of-tree license dependencies (development surface)

The `bin/tnv-sca-scan.ps1` runner invokes `pip-audit==2.10.0` against
`requirements.txt`. pip-audit itself emits a CycloneDX v1.5 SBOM per
`compliance/frameworks/vulnerability_management.md` §5; the SBOM
payload includes per-component license metadata as a machine-readable
companion to the table in §3.1. The SBOM is the authoritative
machine-readable trail; this section is the human-readable index.

The `reviewer` agent's pre-merge review per CLAUDE.md WA#7 includes a
license-aware step: any new `requirements.txt` pin should be checked
against the §3.1 table before merge; new packages with non-permissive
licenses should be flagged for §5 cross-license-interaction review
before adoption.

---

## Section 4 — Model + training data IP

### 4.1 Model checkpoint ownership

**Platform owner retains copyright on every `.pt` file produced by
`ml/training/<domain>/*.py`.** The architecture (e.g., U-Net,
YOLOv8 / YOLO11, SAM2) is well-known and not platform IP; the
specific learned weights produced by the training run are the
platform's derivative work of the training data.

Per-model provenance is documented in the model card under
`ml/cards/<domain>/<head>.md` (13 cards across four domains as of
2026-05-23 — verified via Glob against `ml/cards/`):

| Domain | Model card | Current version |
|---|---|---|
| Solar | `ml/cards/solar/thermal/hotspot_unet.md` | `hotspot_unet-0.2.0-candidate` |
| Solar | `ml/cards/solar/thermal/pattern_classifier.md` | per card |
| Solar | `ml/cards/solar/thermal/soiling_detector.md` | per card |
| Oil & gas | `ml/cards/oil_gas/methane/ogi_plume_unet.md` | per card |
| Oil & gas | `ml/cards/oil_gas/methane/tdlas_plume_detector.md` | per card |
| Oil & gas | `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md` | per card |
| Substation | `ml/cards/substation/thermal_anomaly_detector.md` | per card |
| Substation | `ml/cards/substation/component_classifier.md` | per card |
| Substation | `ml/cards/substation/corona_detector.md` | per card |
| Substation | `ml/cards/substation/vegetation_encroachment.md` | per card |
| Agriculture | `ml/cards/agriculture/crop_stress_segmenter.md` | `crop_stress_segmenter-0.1.0-candidate` |
| Agriculture | `ml/cards/agriculture/plant_counter.md` | per card |
| Agriculture | `ml/cards/agriculture/weed_detector.md` | per card |

Each model card documents (per CLAUDE.md WA#4 and the cv-ml hard
rules at `.claude/agents/cv-ml.md`):

- **Training dataset license posture** — synthetic vs real; per-dataset
  source + license + citation + adaptation notes (e.g., the
  `hotspot_unet` card's 0.2.0 row documents IRSAD as Raptor Maps
  MIT-licensed with `scripts/adapt_irsad_to_npz.py` as the adapter +
  `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md` as the
  architecture-decision record).
- **Architecture provenance** — the architecture name + paper
  reference; the architecture is well-known IP (typically permissive
  research IP — published in NeurIPS / CVPR / ICLR / ICML proceedings
  or upstream OSS repos), not platform IP. The specific weights are
  the platform IP.
- **Stage gate** (`scaffold` → `candidate` → `shadow` → `prod`) per
  CLAUDE.md WA#4 and the per-domain `_version.py` registry. Only
  `-prod` model versions pass the publishability gate; `-candidate`
  and `-shadow` checkpoints are platform IP but explicitly NOT
  approved for customer-facing deliverable use.

**Tenant questions answered.** A tenant auditor asking "who owns the
model that produced detection X?" gets the answer: the platform owner
owns the model weights; the tenant owns the imagery the model
processed; the derived detection record is the tenant's derivation
(class 7) under the DPA flow-through.

### 4.2 Training data IP

Per-dataset IP posture as of 2026-05-23:

| Domain | Dataset | License posture | Authorisation trail | Model card row |
|---|---|---|---|---|
| Solar (`hotspot_unet-0.2.0-candidate`) | **IRSAD (NREL / Raptor Maps InfraRed Solar Module Anomaly Dataset)** | **MIT** per `github.com/RaptorMaps/InfraredSolarModules` — verified per `ml/cards/solar/thermal/hotspot_unet.md` row "Repo / license: github.com/RaptorMaps/InfraredSolarModules (MIT)". Citation: Bommert et al., ICLR 2020 AI for Earth Sciences workshop. | Operator-side prior approval to git-clone the dataset (under MIT's permissive grant); ADR at `docs/adr/ADR-0001-solar-hotspot-irsad-dataset.md`; adapter at `scripts/adapt_irsad_to_npz.py`. **Honest framing**: IRSAD is non-radiometric (uint8 intensity, not absolute °C) per the model card's "Still NOT production-ready" caveat — the dataset adoption is for the modelling pipeline + per-pixel mask learning surface, not for ground-truth radiometric calibration. The MIT license is fully permissive; redistribution constraints do not apply. | `ml/cards/solar/thermal/hotspot_unet.md` row 0.2.0 |
| Solar (`hotspot_unet-0.1.0-candidate`) | Synthetic (`scripts/generate_solar_hotspot_synthetic_dataset.py`, seed=42) | **Platform-owner copyright.** | In-repo generator; deterministic seed = full provenance. | `ml/cards/solar/thermal/hotspot_unet.md` row 0.1.0 |
| Oil & gas (methane OGI synthetic, `ogi_plume_unet-0.1.0-candidate`) | Synthetic (`scripts/generate_methane_ogi_synthetic_dataset.py`) | **Platform-owner copyright.** | In-repo generator; deterministic seed = full provenance. | `ml/cards/oil_gas/methane/ogi_plume_unet.md` synthetic training-data rows |
| Oil & gas (methane hyperspectral, `hyperspectral_plume_detector-0.2.0-candidate`, CURRENT 2026-05-25) | **ORNL DAAC AVIRIS-NG California 2016-2017** (DOI `10.3334/ORNLDAAC/1727`; ShortName `CH4_Plume_AVIRIS-NG_1727`) | **CC0** (Creative Commons Zero / Public Domain Dedication) via NASA Earth Science Data and Information Policy default — verified 2026-05-25 via NASA CMR collection metadata (`UseConstraints.LicenseURL` points to NASA Earth Science Data Policy with no per-dataset override) + NASA Earthdata default policy verbatim quote ("Unless the content is marked with a use restriction or license, data provided from a NASA-led mission are licensed as Creative Commons Zero (CC0)") per the 53rd audit-doc follow-up. **First CC0 row in this inventory.** | Stage 1 first-real-data adoption landed 2026-05-25 under **ADR-0011** (supersedes withdrawn ADR-0009): `docs/adr/ADR-0011-methane-hyperspectral-aviris-ng-first-real-data-adoption.md`. ADR-0010 architecture decision (per-pixel CNN; ~130K params) carried over verbatim. Adapter at `scripts/adapt_aviris_ng_california_to_npz.py`; trainer at `scripts/train_methane_hyperspectral_aviris_ng_california.py`. Source corpus = 100 AVIRIS-NG California flight lines (subset of 612 in the ORNL DAAC collection) → 87,068 train + 10,000 val tiles at 64×64 px single-channel column density (ppm·m). Plume threshold (200 ppm·m) is the load-bearing adapter parameter — derives binary supervised mask from the ch4.tif via thresholding. CC0 attribution is **operationally voluntary** but the platform commits citation as best practice. NASA Earthdata Login required for downloads (free open-registration at `urs.earthdata.nasa.gov`; access-tracking mechanism, NOT a license restriction). Best-epoch (8/10) val F1 = 0.9943; precision 0.9920; recall 0.9966; lift over learned-threshold baseline = 0.42 F1 (well past ADR-0010's 0.10 promotion margin). **Honest scope caveat**: F1 inflated by label-derivation circularity (supervised mask derived from same ch4.tif); platform's signal-of-learning is the lift over baseline, not absolute F1. Stays at `-candidate` per cv-ml held-out-customer-SITE rule — val is per-flight-from-same-corpus, NOT held-out-customer-site. `-shadow` gated on per-tenant Candidate 6 OR EMIT V002 cross-instrument validation. | `ml/cards/oil_gas/methane/hyperspectral_plume_detector.md` "Real-data training run (2026-05-25, PROMOTED to 0.2.0-candidate)" |
| Substation component (`component_classifier-0.1.0-candidate`, SUPERSEDED 2026-05-25) | Synthetic (`scripts/generate_substation_component_synthetic_dataset.py`) | **Platform-owner copyright.** | In-repo generator; deterministic seed = full provenance. Superseded for operational purposes by the HuggingFace AndrzejDD adoption below; diagnostic checkpoint preserved on disk. | `ml/cards/substation/component_classifier.md` synthetic training-data rows |
| Substation component (`component_classifier-0.2.0-candidate`, CURRENT 2026-05-25) | **HuggingFace `AndrzejDD/15-class-Substation-Equipment`** | **Apache-2.0 (SPDX)** explicit on dataset card landing page verified 2026-05-25 via WebFetch. License class already in §3.1 license inventory (joining `streamlit`, `opencv-python`, `pip-audit` Apache-2.0 rows). | Stage 1 first-real-data adoption landed 2026-05-25 under **ADR-0007**: `docs/adr/ADR-0007-substation-component-classifier-first-real-data-adoption.md`. Adapter at `scripts/adapt_huggingface_andrzejdd_to_npz.py`; trainer at `scripts/train_substation_component_huggingface_andrzejdd.py`. Source corpus = 5,023 train + 601 val images / 144,709 train + 17,334 val crops at 64×64 px single-channel luminance after RGB→ITU-R BT.601 luma channel reduction. Attribution string hard-coded in adapter as `ATTRIBUTION_VERBATIM` and preserved in MANIFEST.json + training-run JSON + this row. Honest scope: 3 of 10 platform classes (`bushing`, `transformer_radiator`, `conductor`) have ZERO source coverage and the head is at-or-near-random on those classes. `disconnect_switch` is heavily aggregated (6 of 15 source classes map to it). Mixed distribution + substation source scope (includes pole-mounted distribution equipment alongside substation-yard). NERC CIP-011-3 BCSI / 18 CFR § 388.113 CEII implications negligible at this corpus level (publicly distributed, anonymisation spot-check passed 0/20 images with privacy-relevant EXIF tags). Held-out-customer-SITE validation NOT performed — val split is same-distribution; `-shadow` advancement remains gated on per-tenant Candidate 3 (per ADR-0004 §155) or IEEE PES Substation benchmark. Best-epoch val_top1=0.9768; balanced_acc over 6 covered classes=0.9597. Citation = "AndrzejDD on HuggingFace, '15-class-Substation-Equipment'", available at `https://huggingface.co/datasets/AndrzejDD/15-class-Substation-Equipment`. Used under Apache License 2.0. | `ml/cards/substation/component_classifier.md` "Real-data training run (2026-05-25, PROMOTED to 0.2.0-candidate)" |
| Substation thermal anomaly (`thermal_anomaly_bias-0.1.0-candidate`) | Synthetic (`scripts/generate_substation_thermal_anomaly_synthetic_dataset.py`, seed=42) | **Platform-owner copyright.** | In-repo generator; deterministic seed = full provenance. Dataset format decided 2026-05-23 under `docs/adr/ADR-0002-substation-thermal-anomaly-dataset-format.md` (previously "synthetic generator TBD"); per-sample npz carries `features` (float32[19]) + `target` (GT corrected ΔT_phase_c scalar) + `severity_class_id` (int64 NETA fused-tier index 0..4). Class imbalance 45 / 30 / 15 / 7 / 3 % (none / monitor / minor / major / critical). **Real-data adoption framework**: candidate datasets + selection criteria + integration plan are documented in `docs/adr/ADR-0004-substation-thermal-anomaly-real-data-adoption.md` (`Status: Proposed`, 2026-05-23). Six candidates enumerated (EPRI Power Delivery Inspection Imagery; academic publication-accompanying substation infrared datasets; **per-tenant operator-collected utility O&M imagery — most-realistic first path**; NIST / IEEE general thermal imagery test suites; FLIR / Teledyne FLIR vendor-bundled reference imagery; continued synthetic-data augmentation as fallback). NERC CIP-011-3 BCSI + CIP-004-7 + 18 CFR § 388.113 CEII implications per-deployment. **Still synthetic-only until adoption lands**; per-dataset adoption ADR + IP framework §4.2 row refresh required at the moment of selection. | `ml/cards/substation/thermal_anomaly_detector.md` "Training data — Synthetic v1" + "Pending — production data plan" |
| Agriculture (`crop_stress_segmenter-0.1.0-candidate`) | Synthetic (`scripts/generate_agriculture_crop_stress_synthetic_dataset.py`, seed=42) | **Platform-owner copyright.** | In-repo generator; deterministic seed = full provenance. | `ml/cards/agriculture/crop_stress_segmenter.md` row 0.1.0 |
| Agriculture (`plant_counter-0.1.0-candidate`) | Synthetic (`scripts/generate_agriculture_plant_counter_synthetic_dataset.py`, seed=42) | **Platform-owner copyright.** | In-repo generator; deterministic seed = full provenance. Dataset format decided 2026-05-23 under `docs/adr/ADR-0003-agriculture-plant-counter-dataset-format.md` (previously "synthetic generator TBD"); per-tile npz carries `input` (float32[3, H, W]) + `density` (float32[1, H, W], Gaussian-kernel ground truth) + `plant_count_gt` (int64 scalar). 256×256 tiles; per-tile invariant `round(sum(density)) == plant_count_gt`. **Real-data adoption framework**: candidate datasets + selection criteria + integration plan are documented in `docs/adr/ADR-0005-agriculture-plant-counter-real-data-adoption.md` (`Status: Proposed`, 2026-05-23). Seven candidates enumerated (Agriculture-Vision; TerraSentia derivatives; **GWHD — Global Wheat Head Detection, CC-BY 4.0, cleanest-license first-adoption candidate**; TasselNet / MTC family; Plant Phenotyping Datasets; per-tenant operator-collected farmer-confidential UAV imagery; continued synthetic-data augmentation as fallback). CIPSEA / 7 U.S.C. § 2276 + USDA NASS handling per-deployment for operator-collected imagery. **Stage 1 first-adoption landed 2026-05-23 under `docs/adr/ADR-0006-gwhd-adoption.md`** (`Status: Accepted`): GWHD authors / CC-BY 4.0 verified verbatim against the Plant Phenomics paper at `https://spj.science.org/doi/10.34133/2020/3521852` + arXiv 2005.02162; ~6,000 RGB images at 1024×1024 px / 300,000+ bounding-box annotations across 11 countries / 44 measurement sessions; citation = **David et al. (2020). *Global Wheat Head Detection (GWHD) dataset: a large and diverse dataset of high resolution RGB labelled images to develop and benchmark wheat head detection methods*. Plant Phenomics, 2020, Article 3521852. DOI 10.34133/2020/3521852.** Attribution required on every derived artefact per CC-BY 4.0 §3(a)(1) — the citation must appear in MANIFEST.json + model card metrics rows + customer-facing deliverables when the head reaches `-prod`. Adapter = `scripts/adapt_gwhd_to_npz.py` (design spec at ADR-0006; follow-on workstream authors the script); output schema matches ADR-0003 unchanged. Honest scope: wheat-only crop coverage (corn / soybean require Stage 2 per-tenant operator-collected adoption per ADR-0005 Candidate 6 + a future ADR-0007); held-out-SESSION (not held-out-customer-SITE) validation surface keeps the head at `-candidate` post-adoption matching the IRSAD precedent. **Planned `0.2.0-candidate` checkpoint pending the follow-on training-run workstream.** | `ml/cards/agriculture/plant_counter.md` "Training data — Synthetic v1" + "Pending production data plan — GWHD first-adoption (ADR-0006)" |
| Agriculture (future) | **Agriculture-Vision** (UIUC / Intelinair, 2020 — affiliation refreshed 2026-05-23 per ADR-0005 WebSearch verification; prior "UMN" attribution was incorrect) | **Research-only by default; commercial use requires a separate agreement.** Per the agriculture model card "Real-data candidates (future, under license review)" section + ADR-0005 Candidate 1 row. Terms-of-use PDF verified at `https://agriculture-vision.intelinair.com/Agriculture-Vision+Dataset+Terms+of+Use.pdf`. | NOT YET ADOPTED. Adoption requires: (1) per-dataset adoption ADR documenting the commercial-vs-research determination + selection-criteria checklist per `docs/adr/ADR-0005-agriculture-plant-counter-real-data-adoption.md` Selection criteria table; (2) per-engagement license agreement with Intelinair Inc. where commercial use is intended; (3) operator IT lead onboarding per `compliance/frameworks/supplier_relationships.md` §4.1; (4) change-management procedure approval per the model-version stage progression. | `ml/cards/agriculture/plant_counter.md` "Real-data candidates (future, under license review)" + ADR-0005 Candidate 1 |
| Agriculture (future) | **USDA NASS Quick Stats / CropScape** | **U.S. Government public domain** for the NASS data (CIPSEA-aggregate; per-farm raw is non-disclosable per `compliance/jurisdictions/us_federal.md`). | Public-domain availability is unconstrained for use; the per-farm-confidentiality boundary lives downstream in the deliverable's tenant-data overlay (per `compliance/frameworks/privacy_pii_protection.md` §2 class 6). | `ml/cards/agriculture/crop_stress_segmenter.md` "Pending — production data plan" row |
| Agriculture (future) | **Customer field captures with operator-drawn vigor masks** | **Per per-tenant DPA + farmer consent.** | Gated by `data_classification = "farmer_confidential"` default (`ml/inference/agriculture/record.py` `_VALID_DATA_CLASSIFICATIONS`); compliance hard rule on PII into training datasets; per-tenant authorisation per DPA §4 (platform does NOT train production models on Tenant Confidential Data without explicit written authorisation). | `ml/cards/agriculture/crop_stress_segmenter.md` "Pending — production data plan" row |

**Honest framing — the dataset roadmap is uneven.** The solar domain
has one real dataset (IRSAD MIT) in use; methane / substation /
agriculture are synthetic-only at `-candidate` stage. Per the
agriculture model card's caveat: "These numbers reflect that the
architecture can fit class-conditional uniform VI distributions, NOT
that it can segment real crop-stress patterns." The publishability
gate refuses non-`-prod` records for customer-facing deliverables
across all four domains. The IP framework documents the dataset
license posture; the cv-ml work item is real-data validation per the
shadow-mode + held-out-site gating criteria documented in each
model card.

### 4.3 Customer-supplied imagery

**Tenant retains all IP rights** to raw imagery + derived analysis.
The platform processes under the limited license needed to perform
the services per DPA §3-§4. The platform's specific commitments:

- **No cross-tenant aggregation without explicit instruction** (DPA §4).
  Reinforced by working agreement #2 (tenant isolation is
  non-negotiable) and the 24 pytest invariants in
  `tests/test_invariants.py`.
- **No training on tenant data without explicit written authorisation**
  (DPA §4 + cv-ml hard rule + compliance hard rule). Documented per
  model card; default agriculture classification is
  `farmer_confidential` (the tenant's data is never aggregated; never
  used as training data without affirmative consent).
- **Per-tenant destruction certificate at offboarding**
  (`compliance/agreements/destruction_certificate_template.md` +
  `compliance/runbooks/operator_scheduled_deletion_procedure.md`) is
  the evidence that the limited processing license has terminated and
  the tenant's IP has been returned / destroyed per the destruction
  scope.
- **Audit-log evidence** — every `deliverable.egressed` event captures
  the channel + sensitivity-class + recipient + masking-policy summary
  for the per-deliverable IP transfer back to the tenant; every
  `data.destroyed` + `data.destruction_certificate_issued` event
  captures the offboarding lifecycle.

**Class 6 (customer-supplied imagery) is the most IP-sensitive class
in the inventory**, and the most-controlled. The platform's tenant
isolation invariants + DPA flow-through + cv-ml hard rules + per-tenant
destruction-certificate procedure are the platform-side enforcement
surface; the tenant retains the IP throughout.

---

## Section 5 — License compatibility analysis

This section documents cross-license interactions to watch. Each
interaction names the participating IP classes (from Section 2), the
controlling license, and the operational verdict.

### 5.1 OSS permissive stack interaction (Class 1 + Class 2 majority)

**Participating classes**: 1 (platform first-party code) + 2 (the
21-of-22 permissive-licensed pinned Python deps per Section 3.2 —
BSD-3-Clause / MIT / Apache-2.0 / MIT-CMU / PSF).

**Controlling licenses**: BSD-3-Clause + MIT + Apache-2.0 (plus PSF
for matplotlib, MIT-CMU for Pillow — both permissive variants).

**Operational verdict**: **No restriction on platform first-party code
combining freely with the permissive stack.** The platform's
proprietary first-party code may import any of these packages, run
them at runtime, and produce platform deliverables (class 7) without
triggering any source-disclosure obligation. Redistribution of a
bundle including these packages requires preserving the per-package
attribution notices (typically a `LICENSES/` directory or
`THIRD_PARTY_LICENSES.txt` aggregating each package's LICENSE +
NOTICE file). For Apache-2.0 specifically: the NOTICE file
requirement applies if the upstream provides one.

### 5.2 OSS copyleft interaction (Class 1 + `simplekml` LGPL-3.0+)

**Participating classes**: 1 (platform first-party code) + 2
(`simplekml` row in Section 3.1 — the single non-permissive runtime
dependency).

**Controlling license**: LGPL-3.0+.

**Operational verdict**: **Documented finding per Section 3.3.**
For purely-internal use (the platform's current posture): no
constraint. For redistribution: the platform must EITHER replace
`simplekml` with a permissive-licensed KML emitter (candidate:
`fastkml` BSD-3-Clause; `pykml` BSD-3-Clause; bare
`xml.etree.ElementTree`) OR fulfil the LGPL-3.0+ obligations
(source availability for the `simplekml` portion; dynamic linking
configuration; conspicuous notice). No redistribution decision has
been made as of 2026-05-23. The flag is the load-bearing input for
any future counsel review.

### 5.3 Commercial vendor SDK interaction (Class 1 + Class 3)

**Participating classes**: 1 (platform first-party code) + 3 (drone
SDK + camera firmware — DJI MSDK/PSDK / FLIR Atlas / Pix4D / Workswell
/ MicaSense / Sentera bindings per supplier-relationships §3.1-§3.2).

**Controlling licenses**: per-vendor commercial license. Typically
royalty-free for end-use; restricted for derivative works.

**Operational verdict**: **Platform-side processing is end-use; vendor
SDKs are consumed at runtime to extract imagery + telemetry from
operator-owned drone fleets.** The platform does NOT incorporate
vendor SDK source code or headers into the platform's first-party
code IP; vendor SDKs are external runtime dependencies invoked via
the operator's installed drone SDK installation. Redistribution of
platform deliverables (class 7) as PRODUCTS of vendor SDK consumption
may constitute derivative work per certain vendor terms — particularly
DJI's terms which restrict redistribution of derived imagery /
telemetry to authorised parties only. The per-tenant DPA + the
operator IT team's per-vendor commercial license review (per
`compliance/frameworks/supplier_relationships.md` §4.1 onboarding
criteria) is the controlling gate. Honest scope: the platform owner
does NOT hold or interpret the per-vendor commercial licenses; the
operator IT team holds the per-vendor contracts and the per-engagement
counsel review is the controlling determination.

NDAA Section 1709 (federal-procurement restriction for DJI / Autel
per supplier-relationships §3.1) is a procurement-side concern, not
an IP-side concern; this framework cross-references the supplier
framework but does not duplicate the federal-procurement analysis.

### 5.4 Customer data + platform-derived analysis interaction (Class 1 + Class 4 + Class 6 + Class 7)

**Participating classes**: 1 (platform first-party code) + 4 (model
checkpoints) + 6 (customer-supplied imagery) + 7 (derived
deliverables).

**Controlling instrument**: per-tenant DPA.

**Operational verdict**: **The derivation is a service output under
the master agreement.** The platform owner retains code + model
copyright (classes 1 + 4); the tenant retains the underlying imagery
IP (class 6); the derived deliverable (class 7) is the tenant's
derivation. The DPA §3-§4 documents the limited processing license
the platform receives + the prohibitions on cross-tenant aggregation
+ training. The tenant's downstream use of the deliverable is out of
this framework's scope per Section 1.3.

**No license grant is implied** to either party by the processing
relationship. Specifically:

- Tenant does NOT acquire any rights in the platform's first-party
  code (class 1) or model checkpoints (class 4) by virtue of
  receiving a deliverable; the deliverable is a service output, not
  a license grant.
- Platform does NOT acquire any rights in the tenant's underlying
  imagery (class 6) beyond the limited processing license per DPA;
  the platform does NOT acquire training rights, derivative-rights,
  or aggregation rights absent explicit authorisation.

This verdict is reinforced by the NDA template §9 (no license / IP
grants) per `compliance/agreements/non_disclosure_agreement_template.md`:
"Nothing in this NDA shall be construed as granting, by implication,
estoppel, or otherwise, any license or other right under any patent,
trademark, copyright, trade secret, or other intellectual property
right of the Disclosing Party." The NDA §9 obligation 4 specifically
prohibits training on the Disclosing Party's Confidential Information,
which mirrors the DPA §4 prohibition on training on Tenant
Confidential Data.

### 5.5 Cloud sub-service interaction (Class 4 + Class 5 + cloud sub-service)

**Participating classes**: 4 (model checkpoints) + 5 (training data)
+ Category 1 cloud sub-service per supplier-relationships §2 (W&B +
Databricks Managed MLflow).

**Controlling instrument**: cloud-service-governance framework + per-tenant
opt-in form.

**Operational verdict**: **Default off.** No cloud sub-service is
enabled at the platform baseline. Where the operator opts in via
the per-tenant counter-signed opt-in form
(`compliance/agreements/cloud_service_opt_in_template.md`) + the
corresponding cfg flag is set to true, training-time metadata may
flow to W&B / MLflow. **Vendor IP terms apply**:

- **W&B Inc.** terms state that customer projects + experiment data
  remain customer property; W&B holds licenses to operate the
  service. Vendor attestation cross-references per
  `compliance/audit/cloud_service_vendor_attestations.md`.
- **Databricks Managed MLflow** terms state that customer
  workspaces + experiments + registered models remain customer
  property; Databricks holds licenses to operate the service.

The platform's posture per cloud-service-governance §3
("Governance principles" — default off; per-tenant authorisation;
vendor attestation review within 12 months; audit-log corroboration;
exit-clean) is that the vendor IP terms must be reviewed by the
operator IT team + counsel before enablement, AND the per-tenant
opt-in form Section 4 data-scope checklist explicitly excludes raw
imagery + detection records (per cloud-service-governance §2 +
DLP framework §3 BCSI / CEII / `farmer_confidential` Prohibited
verdicts). The cloud sub-service receives ONLY training metadata +
hyperparameters + metrics — never the customer's raw IP-sensitive
imagery (class 6).

### 5.6 Audit log + documentation interaction (Class 1 + Class 8 + Class 9)

**Participating classes**: 1 (first-party code — the schema for
class 8 + 9) + 8 (audit logs — tenant data within) + 9 (documentation
— frameworks + runbooks).

**Controlling instrument**: this framework + the audit-log retention
matrix + the destruction-certificate template.

**Operational verdict**: **Platform owner holds copyright on the
schema + format**; tenant holds IP in the data within. Audit logs are
NEVER destroyed before their retention floor (per
`compliance/audit_log_retention.md`) — the destruction-certificate
procedure preserves the audit log even when the underlying data is
destroyed. Documentation (class 9) is platform-owner copyright with
a `<TODO: confirm and codify>` license per Section 7. Per-vendor
questionnaire docs (CAIQ + SIG Lite) paraphrase vendor question text
under the vendor's published license (CSA CAIQ v4.0.3 is CC-BY 4.0;
SIG license is Shared Assessments commercial — the platform's
SIG Lite template paraphrases rather than reproduces under fair-use
for compliance-attestation purposes).

---

## Section 6 — IP infringement / takedown procedure

This section documents the procedure for handling IP claims received
by the platform owner. The procedure aligns with the incident
response runbook's litigation-hold pattern (`compliance/runbooks/incident_response.md`
§D.3) and the change management procedure (`compliance/runbooks/change_management_procedure.md`).

### 6.1 Triggers

- **Takedown notice** received from a counter-party (e.g., DMCA
  takedown; cease-and-desist letter from a vendor's counsel; an OSS
  upstream maintainer challenging an unattributed use; a customer
  asserting that a deliverable contains material the customer did not
  authorise).
- **Self-discovered infringement** (e.g., the operator IT team's
  routine `bin/tnv-sca-scan.ps1` SBOM review surfaces a package whose
  upstream license has changed without the platform's pin being
  updated).
- **Per-vendor license violation discovered during onboarding**
  (e.g., a new training dataset is found to require commercial-use
  agreement that the platform has not obtained — per the
  Agriculture-Vision row in Section 4.2).

### 6.2 Steps

1. **Receipt of notice** → entry to IR runbook §D.3 (litigation hold
   notice) as the primary intake point. Within ≤24 hours of receipt,
   the operator IT team logs the notice in the per-incident directory
   pattern `compliance/incidents/<YYYY-MM-DD>-<short-slug>/` per
   `compliance/runbooks/README.md` Section 4 placeholder convention.
2. **Identify claimed material** → audit-log query for the affected
   artefact (`tnv.audit_log.read_events()` filtered to the relevant
   `tenant_id` / `site_id` / `mission_id` / event-type); git history
   for the affected commit; model card for the affected `model_version`
   per CLAUDE.md WA#4. The IP class affected (per Section 2) is the
   first triage output.
3. **Counsel review** → external counsel reviews the claim against the
   platform's IP inventory + the per-class control documented in
   Section 2. Per-engagement counsel review is mandatory — this
   framework documents the OPERATIONAL inputs (audit log + git history
   + model card + per-tenant DPA + supplier framework + per-vendor
   commercial license review record) but does NOT constitute legal
   advice.
4. **Tenant notification** (if applicable) → if the claim implicates a
   per-tenant deliverable (class 7) or customer-supplied imagery
   (class 6), the operator notifies the affected tenant per the DPA
   §8 (incident response) clock and the state-law breach-notification
   matrix where personal data is implicated.
5. **Remediation per change-management procedure** → per
   `compliance/runbooks/change_management_procedure.md` Section 5
   approval matrix: the affected change category (typically §6.1
   source code + §6.2 pinned dep + §6.3 model version + §6.4 compliance
   doc depending on the claim's scope) routes through the appropriate
   approval flow. A High-risk or Critical-Emergency tier triggers
   per the change-management §6.10 emergency-IR-triggered category.
6. **Closure** → the per-incident postmortem is filed per
   `compliance/runbooks/postmortem_template.md` (within 5 business
   days for P1 / 10 business days for P2); the supplier register
   (`compliance/audit/supplier_register.md`) is updated where the
   claim implicates a vendor relationship; the IP framework's review
   cadence trigger (per the front-matter "Review cadence" row) fires
   on closure.

### 6.3 Honest scope statement on the takedown procedure

- The platform has **never received** an IP takedown notice as of
  2026-05-23 (verified against `compliance/incidents/` — the
  directory is itself a placeholder per `compliance/runbooks/README.md`
  Section 4 row 2). The procedure documented here is an
  operational-readiness commitment, not a record of past incidents.
- **Counsel review is mandatory and is the controlling
  determination.** This framework documents the operational inputs to
  the counsel review (audit log, git history, model card, DPA,
  supplier framework, per-vendor license review record) — not the
  legal conclusion.
- **No automated takedown surface.** The platform has no DMCA agent
  registration, no automated takedown-request portal, no automated
  IP-monitoring tooling. The procedure is operator-mediated +
  counsel-routed.
- **Affected artefacts may need to be re-issued.** Where a takedown
  implicates a deliverable already in tenant possession, the operator
  may issue a corrective deliverable per the change-management
  procedure §6.4 (compliance-doc change category — extended by this
  framework's authoring follow-up to include corrective-deliverable
  re-issuance as an operational-only sub-category).

---

## Section 7 — Honest scope statement + document control

### 7.1 "Basic" vs "Advanced" — what the framework closes and what it does not

| Dimension | Basic (closed by this framework) | Advanced (NOT in scope) |
|---|---|---|
| IP class inventory | Documented 9-class master table + per-class control anchor + cross-references | A formal IP register holding per-class metadata in a structured database (e.g., a GRC platform's IP module) |
| License inventory for pinned deps | Per-package license table verified against PyPI metadata 2026-05-23 + license-distribution summary + LGPL-3.0+ honest finding flagged | Automated SBOM-driven license scanning (FOSSA / ScanCode Toolkit / OSS Review Toolkit / Snyk License Compliance / GitHub Dependency Graph license surface) with continuous license-policy enforcement in a CI gate |
| Model + training data IP | Per-domain model card + per-dataset license posture documented + per-tenant DPA flow-through | A model registry holding per-model lineage with cryptographic provenance attestation (e.g., Sigstore + SLSA Level 3+ model artefacts) |
| Cross-license interactions | Six documented interactions covering OSS permissive + LGPL + commercial vendor SDK + customer data + cloud sub-service + audit log | A formal license-compatibility matrix tooling integration (e.g., FOSSA's license policy engine with per-license compatibility rules + automated PR comments) |
| IP infringement / takedown | Documented procedure aligned with IR runbook §D.3 + change-management procedure §6 | A DMCA agent registration + automated takedown-request portal + IP-monitoring tooling subscription |
| Counsel involvement | Counsel review mandatory on redistribution decisions + takedown notices + commercial vendor license adoption | A retained IP counsel relationship with a documented per-quarter IP review + per-engagement counsel retainer for routine license questions |

The "basic" verdict reflects exactly the platform's posture: **documented
inventory + per-class control anchor + cross-references + honest
findings**. None of the advanced controls is on the platform's
roadmap. Tenants requesting "advanced"-level IP governance are
pointed to this Section 7 honest scope statement and asked to
escalate to per-tenant counsel.

### 7.2 What is NOT closed by this framework

- **The platform's LICENSE file.** No `LICENSE` or `LICENSE.md` file
  exists at repo root as of 2026-05-23 (verified via Glob against
  repo root). This is flagged in Section 2 row 1 + Section 2 row 9
  as a `<TODO: confirm and codify>`. The platform's default stance
  in the absence of a posted license is all-rights-reserved
  proprietary; per-tenant DPA + counsel review is required before
  any external distribution decision. **Closure shape**: a
  platform-owner decision on the license posture (proprietary /
  Apache-2.0 / MIT / GPL-3.0 / etc.) + an explicit
  `LICENSE` file at repo root + an updated Section 2 row 1 + Section 7
  row in this framework.
- **The platform's third-party-license aggregation file.** No
  `THIRD_PARTY_LICENSES.txt` or `LICENSES/` directory exists at repo
  root as of 2026-05-23. For purely-internal use this is not
  required; for any future redistribution decision the per-package
  LICENSE + NOTICE files must be aggregated. Closure shape: a script
  that walks the installed venv's `*.dist-info/LICENSE` files +
  emits a single aggregated file.
- **The simplekml LGPL-3.0+ replacement decision.** Honest finding
  flagged per Section 3.3 + Section 5.2; no closure planned at
  baseline. Closure shape: per-engagement counsel review at
  redistribution time + replacement-or-LGPL-fulfilment determination.
- **A formal model-registry with cryptographic provenance.** Each
  model card documents the lineage + the dataset + the architecture;
  no Sigstore / SLSA-level cryptographic attestation. Per the SOC 2
  scoping document + the change-management procedure §6.3 (model
  version stage progression) the stage-gate registry IS the
  platform-side anchor; a cryptographic provenance layer is
  out-of-scope.
- **Automated SBOM-driven license scanning in CI.** The platform has
  no CI today per `compliance/frameworks/vulnerability_management.md`
  §3A (per-PR scan is best-effort). SBOM emission via
  `bin/tnv-sca-scan.ps1 -EmitSBOM` is operator-team-staffed weekly.
  License-policy CI integration is out-of-scope.
- **Per-vendor commercial license tracking.** The operator IT team
  holds the per-vendor contracts (DJI / FLIR / Pix4D / Agisoft +
  whichever vendors are active per the operator's drone fleet); the
  platform does NOT operate a contract-management system. Per
  `compliance/frameworks/supplier_relationships.md` §7 honest scope
  statement, a contract-management system is permanently
  out-of-scope.
- **Patent / trademark management.** The platform asserts no patents
  + no trademarks beyond informal use of the "TerranovaDrones" name.
  Closure shape: per-business-decision filing.

### 7.3 No new code, no new audit-log event types, no new pytest tests

This control closure is documentation-only. The framework references
existing audit-log event types (`change.merged`, `deliverable.egressed`,
`deliverable.written`, `data.destroyed`,
`data.destruction_certificate_issued`,
`cloud_service.enabled`, `cloud_service.disabled`,
`dependency.cve_found`, `external_review.finding_remediated`,
`review.state_changed`, `data.masked`, `ingest.exif_scrubbed`,
`audit_log.exported_masked`) — the existing 21 `KNOWN_EVENT_TYPES`
cover the IP lifecycle surface via these events. No new event is
registered. No code change is required. No new pytest test is
introduced. Pytest result: 140 / 140 passing (unchanged).

A future TODO `ip.takedown_notice_received` event could provide a
machine-readable trail of takedown notices, but the existing
`change.merged` event (per IR §D.3 litigation hold per-incident
directory pattern + per-incident postmortem) covers the same ground
via the commit-level git history + the per-incident audit-log
references. Not on roadmap.

### 7.4 Document control

#### Change log

| Version | Date | Author | Change summary |
|---|---|---|---|
| v1.0 | 2026-05-23 | `compliance` agent | Initial authoring per twenty-eighth follow-up. Seven sections + front-matter table + preamble. Closes ISO/IEC 27001:2022 A.5.32 from **Implemented** (without "basic" qualifier) to **Implemented (basic)**; companion ISO/IEC 27001:2013 A.18.1.2 closes with the same refresh. |

#### Approval log

| Date | Role | Approver | Decision |
|---|---|---|---|
| 2026-05-23 | Platform owner | `<TODO: assign>` | Pending |
| 2026-05-23 | Operator IT lead | `<TODO: assign>` | Pending |
| 2026-05-23 | Counsel | `<TODO: assign>` | Pending — counsel review required before relying on Section 5 cross-license verdicts in customer-facing attestations |

#### Review cadence

- **Annual minimum** per the front-matter table.
- **Triggered review** on any of: new `requirements.txt` pin; new
  commercial vendor SDK adopted; new training dataset adopted (per
  ADR per change-management procedure §6.3); upstream license change
  in any pinned package (especially `simplekml` LGPL-3.0+ row); a
  redistribution decision (platform owner contemplates external
  deployment / source release); a customer IP claim or takedown
  notice received per Section 6.

#### Cross-references to ISO/IEC 27001 controls anchored by this framework

- **ISO/IEC 27001:2022 A.5.32** (Intellectual property rights) —
  primary anchor. Verdict refresh from **Implemented** (without
  "basic" qualifier) → **Implemented (basic)**. Anchor: this framework.
- **ISO/IEC 27001:2013 A.18.1.2** (Intellectual property rights) —
  predecessor. Same refresh trail.
- **ISO/IEC 27001:2022 A.5.31** (Legal, statutory, regulatory and
  contractual requirements) — cross-reference; not refreshed. The
  platform's per-vendor commercial license obligations + per-dataset
  research-vs-commercial obligations live in this framework + the
  supplier framework.
- **ISO/IEC 27001:2022 A.5.19 + A.5.20 + A.5.21 + A.5.22** (Supplier
  relationships cluster) — cross-reference; not refreshed. Vendor IP
  terms for Categories 1 / 8 / 9 / 10 are governed by the supplier
  framework + this framework jointly.
- **ISO/IEC 27001:2022 A.6.6** (Confidentiality or non-disclosure
  agreements) — cross-reference; not refreshed. NDA template §9
  (no-license / IP grants) is the platform-side companion anchor.
- **ISO/IEC 27001:2022 A.8.8** (Management of technical vulnerabilities)
  — cross-reference. License-aware SCA via pip-audit + CycloneDX SBOM
  per vulnerability-management framework §5 is the machine-readable
  companion of Section 3 of this framework.
- **ISO/IEC 27001:2022 A.5.34** (Privacy and protection of PII) —
  cross-reference. Class 6 (customer-supplied imagery) is the
  intersection of IP framework + privacy framework; Section 5 row 7
  of the privacy framework (automated decision-making, GDPR Article
  22) is the intersection of IP framework + model IP per Section 4.1
  of this framework.

— End of framework —
