# ADR-0031: Customer-facing review UI scaffold — view-policy + authentication discipline

- **Status**: Accepted (scaffold-layer adoption; closes ADR-0025 Priority 6 of 6 — final strategic-pivot priority). **Amended 2026-07-25 by [ADR-0033](ADR-0033-edge-cloud-detection-ingest-contract.md):** the `CustomerViewPolicy` read-side filter is retained and re-homed to the backend API (the shipped surface is the Next.js web app + Postgres DB, not the Streamlit page this ADR assumed); the export-pipeline forward work below is superseded by ADR-0033's edge→cloud findings contract. ADR-0033 also states the surface-of-record split this ADR left implicit: **Qt/operator = adjudication, web = read-and-track.**
- **Date**: 2026-06-28
- **Domain**: Platform-wide frontend layer. Extends the existing operator-facing `frontend/app.py` Streamlit application with the customer-facing discipline modules: tenant isolation, scaffold/diagnostic refusal, NERC CIP classification gate, and authentication.
- **Decision-makers**: Platform owner; frontend agent (primary; owns the customer-view utilities + auth scaffold); compliance agent (validates the customer-view policy against the NERC CIP customer playbook + solar onboarding playbook commitments); reviewer agent (gate-review at candidate-stage advancement).

## Honest scope statement — read first

**This is a scaffold-layer adoption ADR.** It establishes:

1. **`frontend/customer_view.py`** — pure utility functions for filtering detection records to the customer-displayable subset + producing customer-safe summary output. Does NOT couple to Streamlit; the future customer-facing Streamlit page (forward work) consumes these utilities.
2. **`frontend/auth.py`** — authentication scaffold: `AuthenticatedSession` dataclass + `Authenticator` ABC + three implementations (`StubAuthenticator` for local dev, `OidcAuthenticator` scaffold, `SamlAuthenticator` scaffold).
3. **`CustomerViewPolicy`** — frozen dataclass encoding the view rules: exclude scaffold + exclude diagnostic artifacts + nerc_cip_only_public + tenant_isolation_required. Operator-overridable per-tenant per the NERC CIP customer playbook §5 + solar onboarding playbook §5 DPA addendum fields.

**What this ADR does NOT do**:

- Does NOT touch the pre-existing `frontend/app.py` (1159 lines) or `frontend/review_data.py` (410 lines) or `frontend/report.py` (1153 lines). Those are operator-facing tooling per the existing README: *"single-tenant local-laptop tool"*.
- Does NOT implement OIDC or SAML authentication. `OidcAuthenticator.authenticate()` and `SamlAuthenticator.authenticate()` raise `NotImplementedError` pointing at per-tenant IdP integration as forward work.
- Does NOT build the customer-facing Streamlit page. The page is forward work; this scaffold provides the utilities + auth scaffold the page will consume.
- Does NOT integrate orthomosaic + tile pyramid display. Per ADR-0030 those are still scaffold tier; once they reach candidate-stage, a follow-on commit can wire them into the customer page.
- Does NOT alter `_version.py` files or any model registry. This is documentation + utility + scaffold layer.

## Context

### Pre-existing frontend state

Per `frontend/README.md`:

> A read-only Streamlit app for inspecting drone detection results without
> opening XLSX or QGIS files. Operators point their browser at localhost
> and see detections on a map plus a filterable table.

The existing app explicitly scopes out (per README "Out of scope"):

- Authentication / multi-tenant isolation (single-tenant local-laptop tool)
- Detection editing or annotation (read-only by design)
- Report / PDF export — but `frontend/report.py` exists; possibly partial
- Mission planner, flight telemetry
- Per-domain ML re-runs from the UI

Per ADR-0025 Priority 6 — "Customer-facing review UI" — the GAP is the discipline layer above the existing operator-facing tooling:

- **Tenant isolation**: refuse cross-tenant data display.
- **Scaffold refusal**: refuse to show detections from `-scaffold` model versions.
- **Diagnostic-artifact refusal**: refuse to show `*-diagnostic` outputs per ADR-0021's 5th honesty pattern.
- **NERC CIP gate**: refuse non-public detections per ADR-0027 NERC CIP customer playbook §6.4.
- **Authentication**: enforce per-tenant identity before granting access.

### Distinction: operator-facing vs customer-facing

| Dimension | Operator (frontend/app.py) | Customer (this scaffold) |
|---|---|---|
| Audience | Operator IT lead + sales engineering | Utility-tenant + asset-owner + lender / insurer / warranty processor |
| Tenant isolation | NOT enforced (single-tenant local tool) | REQUIRED |
| Scaffold-tagged detections | Visible (operator debugging) | REFUSED (customer protection) |
| Diagnostic artifacts (ADR-0021) | Visible (operator analysis) | REFUSED (5th honesty pattern) |
| NERC CIP classification gate | Operator chooses | REFUSED unless `"public"` |
| Authentication | None (localhost) | REQUIRED (OIDC / SAML at candidate stage) |
| Internal model version disclosure | Visible (operator audit) | NOT in summary (customer-safe) |
| Cross-tenant aggregate counts | Visible (operator overview) | NEVER (tenant_id always required) |

### Why now (2026-06-28)

Per ADR-0025 (2026-06-21), Priority 6 was customer-facing review UI — the LAST of the 6 reallocated capacity targets. Priorities 1-5 landed 2026-06-22 → 2026-06-27:

- P1: flight-ops scaffold (ADR-0026)
- P2: NERC CIP customer playbook (ADR-0027)
- P3: solar per-tenant onboarding playbook (ADR-0028)
- P4: substation per-tenant DPA flow runbook (ADR-0029)
- P5: geo pipeline scaffold (ADR-0030)

This ADR-0031 closes the strategic-pivot's 6-priority arc.

Sequencing this AFTER ADR-0027 + ADR-0028 + ADR-0029 was deliberate — the customer-view policy encodes commitments from those playbooks (tenant isolation per the DPA addendums; nerc_cip_only_public per the NERC CIP playbook §6.4). Authoring this scaffold earlier would have either (a) re-derived the commitments or (b) created forward-references to non-existent playbooks.

---

## Decision

### CustomerViewPolicy (frozen dataclass)

```python
@dataclass(frozen=True)
class CustomerViewPolicy:
    exclude_scaffold: bool = True              # ADR-0026 + ADR-0030 + ML head registries
    exclude_diagnostic_artifacts: bool = True  # ADR-0021 5th honesty pattern
    nerc_cip_only_public: bool = True          # ADR-0027 §6.4
    tenant_isolation_required: bool = True     # working agreement #2
```

Strictest sensible defaults. Per-tenant overrides via DPA addendum field per NERC CIP playbook §5 (substation) + solar onboarding playbook §5 (solar).

### Pure utility functions

- `filter_detections_for_customer(detections, *, tenant_id, policy=None) -> list[dict]` — empty tenant_id raises ValueError.
- `is_detection_publishable_for_customer(detection, *, tenant_id, policy=None) -> bool` — applies all four policy gates in tenant→scaffold→diagnostic→NERC-CIP order.
- `customer_view_summary(detections, *, tenant_id) -> dict` — produces customer-safe summary; does NOT expose `model_version` or other internal fields.

The functions operate on JSON-serializable dicts (matching the existing `frontend/review_data.py` loader output), not on dataclass types — this avoids per-domain coupling.

### Authentication scaffold

`AuthenticatedSession` (frozen dataclass): user_id + tenant_id + roles + issued_at_utc + expires_at_utc + authenticator_kind. Validates non-empty + expiry > issued at construction.

`Authenticator` ABC: `authenticate(**kwargs) -> AuthenticatedSession` + `authorize_tenant_access(session, tenant_id) -> bool`.

Three implementations:

| Class | Purpose | Status |
|---|---|---|
| `StubAuthenticator(allow_local_dev=True)` | Allows-anyone for local dev | Working; emits RuntimeWarning at construction; refuses construction with `allow_local_dev=False` |
| `OidcAuthenticator(idp_issuer_url, client_id)` | OpenID Connect SSO | SCAFFOLD; raises NotImplementedError on `authenticate()` and `authorize_tenant_access()` |
| `SamlAuthenticator(idp_metadata_url, sp_entity_id)` | SAML 2.0 SSO | SCAFFOLD; same |

OIDC is named per-tenant DPA addendum field in solar onboarding playbook §4.5; SAML is more common for large NERC-CIP-applicable utilities. The candidate-stage advancement choice (OIDC vs SAML vs both) is per-tenant — operator IT lead negotiates in the DPA.

### Refiner-combined model version handling

The `+refine:` solar M1 reviewer fix is preserved: when model_version contains `+`, the version string is split + each component's stage is checked. A scaffold-stage ORIGINATOR (left side) blocks publication even if the refiner (right side) is candidate-stage. Reflects the operator view that the scaffold originator is the limiting factor.

---

## Forward work (named; not in this commit)

| Surface | Owner |
|---|---|
| Customer-facing Streamlit page (`frontend/customer_app.py`) that uses `customer_view.py` filters + `auth.py` session | frontend |
| OIDC integration at `OidcAuthenticator` candidate-stage (per-tenant IdP issuer URL + client_id + client_secret) | frontend + compliance |
| SAML integration at `SamlAuthenticator` candidate-stage (per-tenant IdP metadata + SP entity_id + signing certs) | frontend + compliance |
| Orthomosaic + tile pyramid overlay integration once `geo/pipelines/` reach candidate-stage | frontend + geospatial |
| Per-customer branding (logo + color palette per tenant DPA) | frontend |
| ~~`tnv/customer_export.py` — customer-deliverable export pipeline~~ **SUPERSEDED 2026-07-25 by [ADR-0033](ADR-0033-edge-cloud-detection-ingest-contract.md)** — this export pipeline is the edge→cloud detection-ingest seam in structured form; see ADR-0033 | backend + frontend |
| Reviewer-agent gate-review at candidate-stage advancement | reviewer |
| Audit log of customer-view sessions per `compliance/frameworks/monitoring_activities.md` §4 | backend |

---

## Consequences

### Positive

- **Customer-facing discipline layer lands** without disturbing the working operator-facing tooling.
- **CustomerViewPolicy is the single source of truth** for what a customer can see; per-tenant overrides happen at the DPA layer (already documented in NERC CIP playbook §5 + solar playbook §5).
- **Authentication scaffold matches per-tenant DPA fields**: OIDC + SAML both available for per-tenant choice; the choice happens at the playbook + DPA addendum layer, not at the platform code layer.
- **ADR-0025 strategic-pivot's 6-priority arc closed**. All six priorities delivered in 7 days post-pivot.
- **Diagnostic-artifact refusal (ADR-0021) is now enforced at the customer-view layer** — the 5th honesty pattern is preserved through to customer delivery.
- **Tests cover the gates** — 39 new tests validate every policy + every authenticator path including scaffold gates.

### Negative

- **No customer-facing Streamlit page exists yet** — first customer engagement still requires either (a) custom per-customer page implementation OR (b) reading the operator-facing app + manually applying the customer-view filters.
- **OIDC + SAML are scaffolded; per-tenant IdP integration is operator-side**. Each utility-tenant onboarding will require integration work specific to that utility's IdP.
- **Per-customer branding + custom-styled page is forward work**. The platform's default Streamlit page styling may not match every utility's brand guidelines.
- **Orthomosaic + tile pyramid overlay is gated on `geo/pipelines/` candidate-stage advancement** (ADR-0030). Customer page won't show real maps until those land.

### Mitigating actions

- **Customer-view utilities are pure functions** — they work regardless of how the customer-facing page is implemented. Future operator IT lead can rapidly prototype per-customer pages by composing the utilities.
- **OIDC + SAML are commonly-needed integration paths** — both standards are well-documented + have mature Python libraries (`authlib`, `python-keycloak`, `python3-saml`, `pysaml2`). Per-tenant integration is bounded.
- **Forward work explicitly named** so the customer-facing page work can begin once a specific utility engagement starts.
- **`tnv/customer_export.py` forward-work item** ensures that PDF + GeoJSON exports for customer delivery use the same `CustomerViewPolicy` discipline as the on-screen view.

---

## Alternatives considered

### A. Add customer-facing logic directly to the existing `frontend/app.py`

**Rejected**. Mixing operator + customer concerns in one Streamlit app would (a) introduce conditional rendering branches throughout the existing 1159 lines + the working tooling, (b) risk operator-view code paths accidentally leaking customer data, and (c) make audit-of-customer-view-discipline harder. Separation respects the strategic-pivot's tenant-isolation discipline.

### B. Build the full customer-facing Streamlit page in this commit

**Rejected (scope reason)**. The page needs orthomosaic overlay integration that depends on `geo/pipelines/` candidate-stage advancement (still scaffold per ADR-0030). The page also needs per-customer branding decisions that are best made at first-customer-engagement time. Better to land the scaffold + utilities now + author the page when the first customer asks.

### C. Implement OIDC for real (not scaffold) since `authlib` is a mature library

**Rejected (sequence reason)**. OIDC integration requires per-tenant IdP issuer URL + client_id + client_secret negotiation that happens in the DPA addendum at customer-onboarding time. Authoring a generic OIDC integration with no per-tenant config would either (a) hard-code a particular IdP (limiting) or (b) require per-tenant configuration scaffolding that's better landed at first-customer-engagement.

### D. Skip authentication entirely (defer to per-tenant operator IT lead handling)

**Rejected**. Per the NERC CIP customer playbook §6 + solar onboarding playbook §6, authentication is a customer-facing commitment. Lacking the scaffold would propagate the gap. Auth scaffold lands; per-tenant integration is forward work.

### E. Add a single combined `CustomerView` Streamlit component (vs pure utilities)

**Rejected**. Streamlit components couple to runtime + Streamlit lifecycle; pure utilities don't. Pure utilities work in:

- Future Streamlit page (forward work).
- `tnv/customer_export.py` PDF / GeoJSON export pipeline (forward work).
- Tests (this commit).
- Per-customer custom pages (operator IT lead may build a non-Streamlit alternative).

Coupling to Streamlit would foreclose options 2-4.

---

## Verification

After this commit:

1. **Imports work**: `python -c "from frontend.customer_view import CustomerViewPolicy, filter_detections_for_customer, is_detection_publishable_for_customer, customer_view_summary; from frontend.auth import AuthenticatedSession, StubAuthenticator, OidcAuthenticator, SamlAuthenticator"` succeeds.
2. **Pytest 381/381 + 39 new = 420 unchanged at framework + scaffold level**. Run `python -m pytest tests/test_frontend_customer_scaffold.py` confirms.
3. **CustomerViewPolicy defaults are strict** (all 4 gates True).
4. **Pure utility tests pass**: tenant mismatch / scaffold / diagnostic / NERC CIP / refiner-combined all properly blocked.
5. **Customer summary does NOT expose model_version** — `model_version` key absent from `customer_view_summary` output; "hotspot_unet" / "component_classifier" / etc. not in str(summary).
6. **StubAuthenticator emits RuntimeWarning** at construction time + refuses `allow_local_dev=False`.
7. **OidcAuthenticator + SamlAuthenticator raise NotImplementedError** with ADR-0031 pointer.
8. **No imports from `ml.inference.*` / `thermography.*` / `tnv.*` / `flight_ops.*` / `geo.*`** — `frontend/` is the consumer; isolation preserved.
9. **No changes to existing `frontend/app.py` / `review_data.py` / `report.py`** — confirmed via `git diff HEAD --stat`.

---

## Cross-references

- ADR-0021: solar Stage 2 retrospective honest-negative selection (5th honesty pattern). The `*-diagnostic` artifact refusal gate is the customer-view layer enforcement of this pattern.
- ADR-0025: platform-focus strategic pivot — Priority 6 closed by this commit; strategic-pivot arc complete.
- ADR-0026: flight-ops module scaffold. Sibling-package scaffold precedent.
- ADR-0027: NERC CIP customer playbook. The `nerc_cip_only_public` gate enforces §6.4.
- ADR-0028: solar per-tenant onboarding playbook. The OIDC integration path is named in playbook §4.5.
- ADR-0029: substation per-tenant DPA flow runbook. Step 8 (platform activation) cites per-tenant OIDC/SAML config.
- ADR-0030: geo pipeline scaffold. Forward-cross-reference for future orthomosaic + tile pyramid overlay integration.
- `frontend/app.py`: existing operator-facing Streamlit app; unchanged by this commit.
- `frontend/customer_view.py`: this commit's pure utility module.
- `frontend/auth.py`: this commit's authentication scaffold.
- `compliance/frameworks/nerc_cip_customer_playbook.md` §6.4: customer-deliverable refusal logic the customer-view enforces.
- `compliance/frameworks/solar_per_tenant_onboarding_playbook.md` §5: DPA addendum fields for per-tenant authentication + branding.
- `compliance/runbooks/substation_per_tenant_dpa_flow.md` Step 8 (platform activation): per-tenant config that determines customer-view defaults.

---

## Honest scope reminder

**This is a scaffold-layer adoption ADR.** Pure utilities + auth scaffold land; no Streamlit page; no real OIDC/SAML integration; no orthomosaic overlay. The discipline layer is in place; per-customer adoption is forward work driven by first-customer engagement.

**ADR-0025 strategic-pivot's 6-priority arc is now COMPLETE post-this-commit**:

| Priority | Date | ADR | Type |
|---|---|---|---|
| 1 | 2026-06-22 → 2026-06-24 | ADR-0026 | Engineering (flight-ops scaffold) |
| 2 | 2026-06-24 | ADR-0027 | Compliance (NERC CIP playbook) |
| 3 | 2026-06-25 | ADR-0028 | Compliance (solar onboarding playbook) |
| 4 | 2026-06-26 | ADR-0029 | Compliance (substation DPA flow runbook) |
| 5 | 2026-06-27 | ADR-0030 | Engineering (geo pipeline scaffold) |
| **6** | **2026-06-28** | **ADR-0031** | **Engineering (customer-facing review UI scaffold)** |

**Strategic pivot fully translated**: from documentation (ADR-0025; 2026-06-21) to executable scaffolds + compliance artifacts (2026-06-22 → 2026-06-28). 7-day arc. 6 priorities. 3 engineering scaffolds. 3 compliance playbooks/runbooks. 6 new ADRs (0026-0031). 184+ new tests.

**ADR landscape post-this-commit**:

| ADR | Type | Status |
|---|---|---|
| 0025 | Platform-focus strategic pivot | Accepted |
| 0026 | Flight-ops module scaffold | Accepted |
| 0027 | NERC CIP customer playbook | Accepted |
| 0028 | Solar per-tenant onboarding playbook | Accepted |
| 0029 | Substation per-tenant DPA flow runbook | Accepted |
| 0030 | Geo pipeline scaffold | Accepted |
| **0031** | **Customer-facing review UI scaffold (this)** | **Accepted (scaffold layer)** |

**Pytest target**: 381 → 381 + 39 = 420. No code touched in existing modules.
