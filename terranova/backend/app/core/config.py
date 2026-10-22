"""Application settings, loaded from environment variables.

Single Settings class; everything else imports from here.
"""
from __future__ import annotations

import ssl
from functools import lru_cache
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Service
    env: Literal["local", "dev", "staging", "prod", "test"] = "local"
    log_level: str = "INFO"
    sentry_dsn: str | None = None

    # Database
    database_url: str = (
        "postgresql+asyncpg://terranova:terranova@localhost:5432/terranova"
    )

    @field_validator("database_url", mode="after")
    @classmethod
    def _normalize_to_asyncpg(cls, v: str) -> str:
        """Render's managed-PG `connectionString` arrives as
        `postgresql://...` (no driver suffix). SQLAlchemy's
        `create_async_engine` interprets a bare `postgresql://` URL as
        the default psycopg2 driver, which isn't installed; the app
        uses asyncpg. Rewrite the scheme so the same env var works
        whether it comes from Render (no suffix) or from a local
        `.env` (explicit suffix). Idempotent."""
        if v.startswith("postgresql://"):
            return "postgresql+asyncpg://" + v[len("postgresql://"):]
        if v.startswith("postgres://"):  # Heroku-style alias, just in case
            return "postgresql+asyncpg://" + v[len("postgres://"):]
        return v

    @property
    def db_connect_args(self) -> dict:
        """asyncpg connect-args, adding TLS for remote (managed) Postgres.

        Render's managed Postgres requires a TLS connection; asyncpg
        connects in plaintext unless given an ``ssl`` argument and it
        ignores libpq's ``?sslmode=`` query param, so this cannot be
        fixed via the DATABASE_URL alone. We hand asyncpg an SSL context
        that encrypts but skips cert/hostname verification: Render's
        internal host (``dpg-*-a``) doesn't match the server certificate,
        and the traffic never leaves Render's private network. Loopback
        connections (local dev, tests, docker-compose PG) stay plaintext.
        """
        if "@localhost" in self.database_url or "@127.0.0.1" in self.database_url:
            return {}
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return {"ssl": ctx}

    # CORS — comma-separated list of allowed origins
    cors_origins: str = "http://localhost:3000"

    # Auth (Clerk)
    clerk_issuer: str = ""
    clerk_jwks_url: str = ""
    clerk_audience: str = ""
    auth_dev_bypass: bool = False
    # Clerk webhook signing secret (`svix` HMAC). Set the same value in your
    # Clerk dashboard's webhook endpoint. Required in prod; if blank, the
    # webhook handler logs a warning per request and skips signature checks.
    clerk_webhook_signing_secret: str = ""
    # Clerk Backend API secret (`sk_live_…`). Used to send customer invitations
    # during in-app onboarding. Blank in dev/CI → invitations are skipped (the
    # onboard flow still creates the org + pending user, just doesn't email).
    clerk_secret_key: str = ""

    # Edge->cloud detection-findings ingest, service-token path (ADR-0033
    # PR-4a). A SINGLE platform-wide HMAC secret that authenticates a
    # *machine* caller (the field-laptop `tnv.delivery.saas` sender) on
    # `POST /inspections/{id}/detection-findings` and `.../substation-defects`,
    # in ADDITION to (never instead of) the existing role-gated human
    # Bearer-token path. Verified via HMAC-SHA256 over the raw request body
    # in the `X-Terranova-Signature: sha256=<hex>` header — the same
    # signature `tnv.delivery.cmms.post_to_webhook` already computes + sends
    # on every POST (ADR-0033 D4 "reuse cmms.py's HMAC machinery"); this
    # closes the "receiver never checks it" gap the shipped PR-4 sender's
    # own docstring flagged. Blank (default) => the service-token path is
    # disabled and every caller must use the human Bearer path — fully
    # backward compatible until an operator sets this. The value is shared
    # across ALL tenants (it is not per-org): the org a service-
    # authenticated call writes into is always resolved from the target
    # `inspection_id`'s own `Site.organization_id`
    # (`defect_service.resolve_org_for_inspection`), never from the token
    # itself — a compromised secret can forge findings on any org's
    # inspection ids it can guess (practically infeasible — they're
    # UUIDs), but it cannot escalate role or read/write anything outside
    # these two ingest routes.
    edge_ingest_shared_secret: str = ""

    # Storage (S3 / MinIO)
    s3_endpoint: str = ""
    s3_region: str = "us-east-1"
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""

    # Feedback widget → Slack incoming webhook (optional).
    slack_feedback_webhook_url: str = ""

    # Email (weekly digest + future transactional). When SMTP_HOST is blank,
    # the mailer logs to stdout instead — useful in dev / CI.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    smtp_from: str = "Terranova <noreply@terranova.dev>"
    digest_dashboard_url: str = "http://localhost:3000/dashboard"
    # Where "new lead" notifications go (a prospect submitting the "Request an
    # inspection" form). Blank → no email is attempted (dev/CI); set to the
    # founder/ops inbox in prod. Delivery is best-effort — a mail failure never
    # blocks the public submission.
    lead_notification_email: str = ""

    # Audit log — 90 days is the NERC CIP CIP-007-6 R4 "accessible" minimum
    # and the documented default in audit-logging-arc-2026-06-23.md. Bump per
    # customer if a longer retention is required; archival of older rows is
    # a separate concern (not yet implemented).
    audit_log_retention_days: int = 90

    # Rate limiting (Tier-S3 pilot-readiness). Defaults to disabled in test
    # env so the suite doesn't flake on parallel requests. `default` applies
    # to every authenticated v1 route; `upload` overrides for S3-cost
    # endpoints (defect photos, report generation, org logo). Behind Render's
    # edge the key is the rightmost PUBLIC X-Forwarded-For entry that is not
    # one of `trusted_proxies` (see app/middleware/rate_limit.py): the
    # edge's own addresses, comma-separated IPs or CIDRs, for an edge that
    # appends a public hop of its own. Set it from the three-request probe at
    # `GET /api/v1/ops/client-ip` (bare, spoofed header, duplicated header),
    # never from assumption, and REDEPLOY: settings are cached per process.
    rate_limit_enabled: bool = True
    rate_limit_default: str = "60/minute"
    rate_limit_upload: str = "5/minute"
    rate_limit_trusted_proxies: str = ""
    # Stricter than the default — public, no-auth endpoint vulnerable to
    # form-spam. 10/min/IP allows legitimate users (typos, double-clicks)
    # but blocks bot bursts.
    rate_limit_lead_create: str = "10/minute"

    # OpenAPI / Swagger UI / ReDoc visibility. In `env=prod` the auto-
    # generated docs at `/docs`, `/redoc`, `/openapi.json` are hidden
    # (returns 404) so the full API surface isn't enumerable to anonymous
    # visitors — closes the recon vector from customer-onboarding
    # newcomer-assessment-2026-06-28 S2.2. Override = expose_openapi_docs=true
    # for staging + the internal-integrator workflow.
    expose_openapi_docs: bool = False

    @model_validator(mode="after")
    def _require_prod_auth_controls(self) -> "Settings":
        """Fail CLOSED when a prod/staging process would run with auth
        verification silently disabled.

        ``auth_dev_bypass=True`` makes the auth middleware accept unsigned
        ``Bearer dev-<email>`` tokens with no Clerk JWT check. It is a
        process-independent kill switch — anything that authenticates a caller
        is affected — so it is checked here, on every ``Settings``
        construction, in every process.

        **The Clerk webhook-secret check deliberately does NOT live here.**
        See :meth:`assert_webhook_signing_configured` for why.
        """
        if self.env in ("prod", "staging") and self.auth_dev_bypass:
            raise ValueError(
                f"Refusing to boot with ENV={self.env!r} and disabled auth "
                "controls: AUTH_DEV_BYPASS is true — the API would accept "
                "unsigned 'dev-<email>' bearer tokens with no Clerk JWT check"
            )
        return self

    def assert_webhook_signing_configured(self) -> None:
        """Fail CLOSED when a process that SERVES the Clerk webhook would run
        without a signing secret.

        A blank ``clerk_webhook_signing_secret`` used to make
        ``clerk_webhook_service.verify_signature`` skip svix verification and
        return, so an unauthenticated caller could POST
        ``organizationMembership.created`` (role=admin) into any org, or
        ``organization.deleted`` to cascade-delete one. ``render.yaml`` ships
        the var as ``sync: false`` (prompted, may be left blank), so the
        misconfiguration is reachable — hence the guard.

        **Why this is a method and not a `Settings` validator (2026-07-28):**
        it was a validator, which meant it fired in EVERY process that built
        ``Settings`` with ``ENV=prod`` — including
        ``terranova-report-worker``, which has no HTTP surface at all and
        therefore cannot serve the webhook. The worker's env block carries no
        ``CLERK_WEBHOOK_SIGNING_SECRET``, so it crashed at import on every
        boot and async report-PDF rendering was dead in prod for ~3 days
        before anyone noticed. The guard was protecting the worker against a
        hole the worker does not have, and took the service down to do it.

        So the check now runs where the vulnerable path actually exists: the
        API process (``app.main.create_app``) and its pre-deploy gate
        (``scripts/migrate.py``), which aborts the deploy before the
        misconfigured API can serve.

        Defence in depth is unchanged either way: ``verify_signature`` itself
        hard-raises on a blank secret in prod/staging (PR #441), so the
        webhook path fails closed even if this guard were removed entirely.
        """
        if self.env in ("prod", "staging") and not self.clerk_webhook_signing_secret.strip():
            raise ValueError(
                f"Refusing to serve with ENV={self.env!r} and disabled auth "
                "controls: CLERK_WEBHOOK_SIGNING_SECRET is blank — Clerk "
                "webhook signature verification would be skipped, leaving an "
                "unauthenticated org/membership write path"
            )

    @property
    def is_local(self) -> bool:
        return self.env in ("local", "dev", "test")

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
