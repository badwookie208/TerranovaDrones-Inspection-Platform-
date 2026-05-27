# Security Posture

Current state, known gaps, and roadmap. This doc is referenced in enterprise sales conversations and during security questionnaires.

## Summary

Terranova is in pre-revenue v1. Our security posture is appropriate for that stage: solid defaults, no known critical vulnerabilities, but no formal certifications. We pursue SOC 2 Type 2 when the first enterprise contract requires it.

## Data Classification

| Category | Examples | Handling |
|----------|----------|----------|
| Public | Marketing site content | No restrictions |
| Internal | Build logs, internal docs | Repo access |
| Customer | Site data, defect findings, imagery | Multi-tenant isolation, encryption |
| Sensitive PII | Names, emails | Encrypted at rest, accessed only by org members |
| Highly sensitive | None handled currently | N/A (no financial data, no health data, no government identifiers) |

We do not currently handle: SSNs, payment data (Stripe handles billing if/when added), HIPAA-covered data, or classified information.

## Access Control

- **Authentication:** Clerk (SOC 2 Type 2 certified) — JWT-based, MFA available, SSO supported on paid tiers
- **Authorization:** Role-based (admin, analyst, viewer, field_tech) within organizations
- **Multi-tenancy:** Enforced at the query layer; every customer-data query scoped by `organization_id` via middleware
- **API access:** Bearer JWT on every request; tokens rotate per Clerk's policy

## Encryption

- **In transit:** TLS 1.2+ everywhere (Vercel, ECS, RDS)
- **At rest:** RDS encryption enabled, S3 SSE-S3 (or SSE-KMS for sensitive buckets)
- **Backups:** RDS automated daily backups, 7-day retention, encrypted

## Infrastructure

- **Production hosting:** AWS (us-east-1 by default; multi-region not yet)
- **Network:** Backend in private VPC subnets; only ALB exposed publicly
- **Frontend:** Vercel edge network
- **Database:** RDS Postgres in private subnet, no public IP
- **Storage:** S3 buckets private by default; customer access via short-lived signed URLs (TTL 1 hour)
- **Secrets:** AWS Secrets Manager (production), `.env` files for local dev (never committed)

## Customer Data Isolation

- Every Site, Asset, Inspection, Defect, and Report row carries `organization_id`
- API middleware extracts the user's org from their JWT and scopes all queries
- S3 paths prefixed by `orgs/{org_id}/` — signed URLs cannot cross org boundaries
- Database access in code goes through an org-scoped session; raw cross-org queries require code review

## Logging & Monitoring

- **Application errors:** Sentry (PII scrubbed before send)
- **Product analytics:** PostHog (anonymized event tracking, opt-out available)
- **Audit logging:** Basic in v1 (login events, key state changes); comprehensive audit log a v2 enhancement
- **Access logs:** AWS CloudWatch on ECS and RDS

We do not log: passwords, JWT contents, S3 URLs with signed parameters, or customer imagery contents.

## Known Gaps (Roadmap)

| Gap | Severity | Target |
|-----|----------|--------|
| No formal SOC 2 | Medium | When enterprise contract requires |
| No SIEM | Low | Year 2 |
| No DAST/SAST in CI | Medium | Q3 2026 (add Snyk or similar) |
| No penetration test | Medium | Pre-Series A |
| Limited audit log | Low | When customer requests |
| No DLP | Low | Year 3 |
| No GDPR-grade data subject tooling | Medium | When EU customer requires |
| Single-region (no DR site) | Low | Year 2 |

## Incident Response

Current state: small team, ad-hoc response, founder-led.

- Detection: Sentry alerts → email to founder + on-call contractor
- Triage: severity assessment within 1 hour business hours, 4 hours off-hours
- Customer notification: within 72 hours of confirmed customer-impacting incident
- Postmortem: shared internally for any P0/P1; with affected customers for P0

Formal IR plan is a Year 2 deliverable alongside SOC 2.

## Vendor Security

We use:

- **Clerk** (auth) — SOC 2 Type 2
- **AWS** (infra) — SOC 2 Type 2, ISO 27001, others
- **Vercel** (frontend hosting) — SOC 2 Type 2
- **Sentry** (error tracking) — SOC 2 Type 2
- **PostHog** (analytics) — SOC 2 Type 2 (cloud option)
- **Mapbox** (maps) — SOC 2 Type 2
- **GitHub** (code hosting) — SOC 2 Type 2

All vendors are commercially established and reviewed for security posture before adoption.

## Customer Responsibilities

Customers are responsible for:

- Protecting their Clerk credentials (use MFA)
- Managing user access within their organization
- Reviewing exported reports before sharing externally
- Notifying us of suspected credential compromise

## Security Reporting

Suspected security issues: security@terranova.example (placeholder — update with real address).

We acknowledge reports within 24 hours and aim to resolve P0 issues within 7 days.

## Compliance Statement

Terranova is not currently:
- HIPAA-covered (no PHI)
- PCI-DSS scope (Stripe handles payments when added)
- ITAR-covered (no defense-controlled tech)
- FedRAMP-authorized (not pursuing federal contracts in v1)

We aim for:
- SOC 2 Type 2 within 12 months of first enterprise contract requiring it
- GDPR compliance when first EU customer onboards
- State-level privacy laws (CCPA, CPRA) compliance from launch

## Last Reviewed

This document should be reviewed quarterly and updated whenever significant infrastructure or process changes occur. Last review: scaffold (initial).
