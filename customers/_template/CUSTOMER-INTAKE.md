# Terranova Drones — Customer Intake Form

Fill this out during onboarding (typically a 30–45 min call with the customer's
primary + technical contacts). When complete, transcribe the values into
`customer.toml` in the same folder. The TOML is what drives report generation;
this Markdown is the human-readable source of truth.

---

## 0. Intake meta

- **Date of this intake**: ________________
- **Onboarding lead (Terranova)**: ________________
- **Customer participants**: ________________
- **Stage**: [ ] First contact  [ ] Proposal sent  [ ] Contract signed  [ ] Active

---

## 1. Customer identity

| Field | Value |
|---|---|
| Legal company name | |
| Trade name (if different) | |
| URL-safe slug (lowercase, dashes) | |
| NAICS code | 221114 |
| MSA reference / NDA on file | |
| Date onboarded | YYYY-MM-DD |
| Website | |
| HQ address | |

---

## 2. Contacts

### Primary contact (decision-maker / champion)

| Field | Value |
|---|---|
| Name | |
| Title | |
| Email | |
| Phone | |
| Best way to reach | |

### Technical contact (who acts on findings)

> Usually a site manager, asset engineer, or O&M director. Often different from Primary.

| Field | Value |
|---|---|
| Name | |
| Title | |
| Email | |
| Phone | |

### Billing contact

| Field | Value |
|---|---|
| Name | |
| Email | |
| AP email (if different) | |
| Phone | |
| Billing address | |
| PO required before work? | [ ] Yes  [ ] No |
| Payment terms | [ ] Net 15  [ ] Net 30  [ ] Net 45  [ ] Net 60  [ ] Other: _____ |
| Tax-exempt? | [ ] Yes (provide cert)  [ ] No |

---

## 3. Portfolio

| Question | Answer |
|---|---|
| Total sites in their portfolio they want inspected with us | |
| Total nameplate capacity (MW DC) | |
| Recurring inspections or one-time? | [ ] Annual  [ ] Semi-annual  [ ] Quarterly  [ ] One-time / ad-hoc |
| On-call for storm-response inspections? | [ ] Yes  [ ] No |
| Geographic concentration of sites | |
| Sites are: [ ] Owned  [ ] Operated for others  [ ] Both | |

### Site list (high level — one row per site, full profile per site goes in `sites/`)

| Site name | State | Capacity (MW) | Inspected before? | Last inspection date |
|---|---|---|---|---|
| | | | | |
| | | | | |
| | | | | |

---

## 4. Technical context (their fleet's typical configuration)

> Captures the customer's portfolio-wide defaults. Per-site overrides go in each site's `site.toml`.

### 4a. Solar PV (skip if customer has no solar work)

| Question | Answer |
|---|---|
| Module technology | [ ] Mono-Si  [ ] Poly-Si  [ ] Thin-film  [ ] Mixed |
| Typical module nameplate (Wp) | |
| Mounting | [ ] Fixed tilt  [ ] Single-axis tracker  [ ] Dual-axis  [ ] Mixed |
| DC architecture | [ ] String inverters  [ ] Central inverters  [ ] Microinverters  [ ] DC optimizers (MLPE) |
| Module-level monitoring (MLPE) present? | [ ] Yes  [ ] No  [ ] Some sites |
| MLPE vendor (if applicable) | |
| SCADA / monitoring platform | |
| **String addressing convention they use** | e.g. `INV-03/STR-12/MOD-08` |
| Inverter manufacturer(s) | |

### 4b. Substation (skip if customer has no substation work)

> Captures the customer's portfolio-wide substation defaults. Used by the substation site wizards + the substation SaaS surface (`/substations` page in the customer web app). Per-substation overrides go in each site's `site.toml [substation]` block.

| Question | Answer |
|---|---|
| **Fleet-wide NERC CIP classification convention** | [ ] BCSI  [ ] CEII  [ ] public  [ ] unknown  [ ] mixed (per-bay) |
| **Bay-ID naming convention** | e.g. `Bay {bay:02d} / {voltage}kV / Breaker {bkr}` |
| Total substations in portfolio | |
| Total transformer count across fleet | |
| Transformer OEM mix | e.g. GE, Siemens, ABB |
| **Voltage levels typically inspected (kV)** | e.g. `69, 138, 230, 345` |
| NETA inspection class preference | [ ] MTS  [ ] ATS  [ ] both  [ ] none |
| Standards alignment | [ ] IEEE 1247 (thermography)  [ ] IEEE 1248 (insulation)  [ ] Other: _____ |
| **BES Cyber Asset review required before delivery?** | [ ] Yes  [ ] No |
| BCA reviewer (name + role on customer side, if Yes) | |

**NERC CIP heads-up**: the substation site wizard treats classification as a per-bay safety field with no Enter-to-accept-default; the customer-level value above is informational context only. Operators still type the four-letter classification verbatim per mission. See [`docs/operator/substation-bootstrap.md`](../../docs/operator/substation-bootstrap.md) § NERC CIP for the operator-side enforcement.

---

## 5. Site-level economics (used for $ loss modeling)

> These are portfolio defaults. Per-site values (real PPA / actual yield) override in `site.toml`.

| Field | Value |
|---|---|
| Default tariff / PPA rate (USD/kWh) | |
| Typical specific yield (kWh/kW/yr) | |
| Typical performance ratio | |
| Currency | USD / EUR / GBP / Other: |

---

## 6. Branding & report preferences

| Question | Answer |
|---|---|
| Customer logo provided? | [ ] Yes — path: ____________  [ ] No |
| Co-brand logo on report cover? | [ ] Yes  [ ] No |
| Custom report accent color (hex)? | Default = Terranova teal |
| Custom footer/disclaimer text? | |
| File-naming convention preference | Default: `{site_slug}_{flight_date}_{type}` |

### Which deliverable formats?

- [ ] PDF report (always included)
- [ ] KML (Google Earth, anything that reads KML)
- [ ] GeoJSON (modern GIS)
- [ ] XLSX punch-list (O&M routing)
- [ ] Raw thermal GeoTIFF (radiometric °C, customer-owned)
- [ ] Raw RGB GeoTIFF
- [ ] Other: ________________

### Report sections — what do they want included?

- [ ] Executive summary
- [ ] IEC TS 62446-3 / IEA PVPS T13-10 compliance section
- [ ] Methodology
- [ ] Per-inverter / per-string heatmap
- [ ] Per-anomaly thermal+RGB tile pairs
- [ ] Year-over-year comparison (requires baseline)
- [ ] Other custom sections: ________________

### Severity thresholds

- [ ] Use IEC TS 62446-3 defaults (recommended)
- [ ] Customer wants overrides — fill in the table below

| Anomaly class | Default ΔT (°C) | Customer override | Customer-requested severity |
|---|---|---|---|
| Single-cell hotspot | +20 to +50 | | |
| Bypass-diode | +15 to +30 | | |
| PID | +2 to +8 | | |
| Other | | | |

### Marketing / portfolio rights

- [ ] OK to use anonymized findings in our marketing
- [ ] NDA-bound — site identity must be redacted in any external materials
- [ ] Can we list them as a customer? Yes / No / With written approval

---

## 7. Delivery

| Question | Answer |
|---|---|
| Delivery method | [ ] Secure-link  [ ] Customer's S3 bucket  [ ] Email attachment  [ ] USB on-site |
| Secure-link TTL (days) | Default 30 |
| Customer S3 bucket + path (if applicable) | |
| **Delivery SLA — turnaround commitment for finished report** | 48 h / 72 h / 7 days / Other: ____ |
| Weekend delivery OK? | [ ] Yes  [ ] No |
| Recipients on each delivery (email list) | |

---

## 8. Operations / site access

| Question | Answer |
|---|---|
| Site access notes (gates, badging, escort) | |
| Pre-flight notification required to | (name, email) |
| Notification lead time (hours) | Default 24 |
| Airspace coordination | [ ] We handle (Part 107 + LAANC)  [ ] Customer flight desk  [ ] Customer-coordinated |
| LOTO procedures required for any inspection activities? | [ ] Yes  [ ] No |
| Insurance certificate (COI) required? | [ ] Yes  [ ] No |
| Additional-insured entity name (if COI required) | |
| Liability limits required | $1M / $2M / $5M / Other: |

---

## 9. Compliance & data

| Question | Answer |
|---|---|
| IEC TS 62446-3 alignment required? | [ ] Yes (default)  [ ] No |
| IEA PVPS Task 13 Report 10 reference required? | [ ] Yes  [ ] No |
| Additional standards | UL 1703 / NEC 690 / Other: |
| Jurisdiction | Country / state(s) |
| Data residency requirements | [ ] None  [ ] USA only  [ ] EU only  [ ] Other: ____ |
| Data retention period | Default 7 years |
| Right-to-be-forgotten clauses? | [ ] Yes  [ ] No |

---

## 10. Context & relationship notes (free-form)

### Onboarding summary

> 2–4 sentences. Who are they, what do they own, what brought them to us, what's the immediate need?

```
[ Write 2-4 sentences here ]
```

### Known pain points

> What did they complain about with their prior inspection vendor? This is where we win or lose on retention.

```
[ List what they're tired of ]
```

### Buying decision driver

> Of the four wedges — speed, ownership, price, service — which one matters most to them? (Single answer ideal.)

- [ ] Turnaround speed (storm response, warranty deadlines, end-of-month reporting)
- [ ] Data ownership / privacy concerns (don't want cloud lock-in)
- [ ] Price (flat per-inspection beats Raptor's SaaS)
- [ ] Service / relationship (they want a human to call, not a portal)
- [ ] Other: ____________

### Red flags / risks

> Anything we noticed during onboarding that could complicate the engagement. Honesty here saves trouble later.

```
[ Honest assessment ]
```

---

## 11. Sign-off

| | Name | Date |
|---|---|---|
| Terranova onboarding lead | | |
| Customer primary contact (verbal confirm OK) | | |

---

## After completing this form

1. Transcribe structured fields into `customer.toml` (same folder).
2. Save customer logo as `logo.png` in this folder if provided.
3. Run `.\bin\tnv-new-site.ps1 -CustomerSlug <slug> -SiteName ... -CapacityMW ...` for each site
   in the portfolio. Customer defaults will cascade into the site profile automatically.
4. File the signed PDF version of this form in the customer's records folder.
5. Schedule the first inspection. Use `docs/customer-onboarding-process.md` for the full SOP.
