# Per-tenant onboarding checklist — trigger-surface audit

| Tenant | Domicile state(s) | Audit completed | Reviewed by | DPA reference |
|---|---|---|---|---|
| ___________________________ | ___________________________ | ___________________________ | ___________________________ | ___________________________ |

**This is a short-form checklist a sales engineer / compliance reviewer
ticks at every new-tenant onboarding.** The full framework, field
catalogue, per-state trigger matrix template, and pseudonymisation
safe-harbour analysis live at
`compliance/audit/per_tenant_trigger_surface.md`. The state-law clocks
referenced below live at
`compliance/jurisdictions/us_state_breach_notification_matrix.md`.

NOT LEGAL ADVICE. Counsel review required before first delivery,
especially for Florida or Washington exposure.

---

## Onboarding steps

- [ ] **Tenant domicile state identified.** Match against the 10-state
      matrix in `compliance/jurisdictions/us_state_breach_notification_matrix.md`.
      If the domicile is outside the 10 in-scope states (TX, CA, CO,
      NM, IA, IN, NY, IL, WA, FL), escalate to counsel BEFORE
      proceeding. Outcome: ___________________________

- [ ] **Multi-state exposure mapped.** Enumerate every state in which
      the tenant operates a site (TX, CA, ...). The trigger-surface
      audit fires per data-subject residency state, NOT per tenant
      domicile alone. Outcome: ___________________________

- [ ] **EXIF Author / Copyright / Artist scrub configured.** Either
      (a) confirm `tnv/ingest_scrub.py` is shipped and enabled (FUTURE
      BUILD as of 2026-05-22; see `compliance/audit/per_tenant_trigger_surface.md` §6.1),
      OR (b) document the operator-side pre-upload scrub process
      (typically `exiftool -Author= -Copyright= -Artist= -OwnerName= -SerialNumber= <files>`).
      Outcome: ___________________________

- [ ] **`[masking]` policy in tenant's site.toml configured** per the
      §3 trigger-matrix verdict. Default per-tenant baseline (consider
      raising for FL or WA exposure):
      - [ ] `coordinate_precision_m = 100`
      - [ ] `pseudonymise_tenant_id = true`
      - [ ] `pseudonymise_reviewer = true`
      - [ ] `redact_metadata_keys = [...]` populated per domain
            (substation: `bay_id`, `bay_name`; agriculture: `field_name`;
            methane: `sensor_calibration_id`; solar: `module_id`,
            `inverter_id`, `string_id`)
      - [ ] `salt = "delivery-<YYYY-MM-DD>-<tenant-slug>"` — rotate
            per delivery for unlinkability.

- [ ] **Free-text fields disclosed to the tenant.** `[acquisition].notes`
      in site.toml and `notes` in the review sidecar / audit log are
      unbounded free-text. Operator must not write PII into these
      fields. Outcome: documented in tenant operations runbook? Y / N.

- [ ] **`[flight].pilot_credential` policy confirmed.** Only the
      certificate TYPE ("Part 107 sUAS") is to be stored — never the
      certificate NUMBER. A certificate number is a credential under
      most state PII definitions. Outcome: ___________________________

- [ ] **Pseudonymisation safe-harbour reliance posture documented in
      DPA addendum §6.1.** Per
      `compliance/audit/per_tenant_trigger_surface.md` §4, the platform's
      SHA-256 px-hash is pseudonymisation-friendly under NY (most
      explicit), WA, FL, IA, NM; probably-eligible-but-untested under
      TX, CA, CO, IN, IL. Document the reliance posture per state in
      scope. Outcome: ___________________________

- [ ] **Biometric ingest screened.** If any mission for this tenant
      will ingest facial imagery, voice recordings, or fingerprint /
      iris data: (a) NY § 899-aa biometric trigger fires under the
      2024 amendment; (b) IL BIPA's separate private-right-of-action
      regime applies; (c) the platform's mission specifically does NOT
      need biometric data — escalate to compliance lead. Outcome:
      ___________________________

- [ ] **`extraction_provenance.raw_paths` operator-name segments
      reviewed.** If the file-path convention embeds the tenant's
      legal name (`customers/<tenant-legal-name>/...`) rather than a
      slug, document the residual exposure or sanitise the path
      convention to a slug. Outcome: ___________________________

- [ ] **Trigger-surface audit signed off by sales engineer.** Sales
      engineer name + date: ___________________________

- [ ] **If Florida exposure**: trigger-surface audit signed off by
      tenant counsel before first delivery. Florida is the geolocation
      outlier — § 501.171(1)(g) (Ch. 2023-201) includes geolocation in
      "personal information." The (name, GPS) co-presence triggers
      under FL. Counsel sign-off name + date: ___________________________

- [ ] **If Washington exposure**: trigger-surface audit signed off by
      tenant counsel before first delivery. WA has an explicit private
      right of action under RCW 19.255.040; the safe-harbour defense
      will be litigated more often than in AG-only states. Counsel
      sign-off name + date: ___________________________

- [ ] **Tenant counter-signs the DPA referencing the trigger-surface
      audit reference number.** DPA §6.1 fill-in must reference this
      onboarding checklist + the per-tenant audit reference number in
      `compliance/audit/per_tenant_trigger_surface.md`. Outcome:
      ___________________________

- [ ] **Re-audit triggers documented.** The per-tenant audit re-runs
      on any of: (a) change to the tenant's site footprint (new
      state), (b) change to the platform field set (any new EXIF tag
      consumed, any new site.toml field added), (c) amendment to a
      covered state's PII definition (the matrix's annual review or an
      out-of-cycle amendment). Outcome: ___________________________

---

## Sign-off

| Role | Name | Date | Signature |
|---|---|---|---|
| Sales engineer | ___________________________ | ___________________________ | ___________________________ |
| Compliance lead | ___________________________ | ___________________________ | ___________________________ |
| Tenant counsel (if FL / WA exposure) | ___________________________ | ___________________________ | ___________________________ |
