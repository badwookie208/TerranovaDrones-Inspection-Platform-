"""FastAPI application factory and lifespan."""
from __future__ import annotations

from contextlib import asynccontextmanager

import asyncio

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select, text

from app.api.v1 import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.sentry import init_sentry
from app.db.models import DefectType, VerticalType
from app.db.session import AsyncSessionLocal, engine
from app.middleware.audit import AuditMiddleware
from app.middleware.errors import register_error_handlers
from app.middleware.rate_limit import (
    RateLimitExceeded,
    SlowAPIMiddleware,
    limiter,
    rate_limit_exceeded_handler,
)
from app.middleware.request_id import RequestIdMiddleware
from app.services.correlation_rules import validate_codes_against_taxonomy

# Initialise Sentry at module load — must happen before the app object is
# constructed so the FastAPI integration installs cleanly. No-op when
# SENTRY_DSN isn't set.
init_sentry()

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    settings = get_settings()
    log.info("startup", env=settings.env)

    # Say ONCE, at boot, whether confidential object URLs will actually be
    # signed. Without this the only symptom of a misconfigured S3_ENDPOINT is a
    # customer clicking a report and getting AccessDenied from S3 - the API
    # returns 200 with a well-formed URL either way, so nothing server-side ever
    # looks wrong. Cost a production diagnosis on 2026-08-18.
    try:
        from app.core.object_urls import signing_status

        can_sign, store_name = signing_status()
        if can_sign:
            log.info("object_signing_enabled", store=store_name)
        else:
            log.warning(
                "object_signing_UNAVAILABLE",
                store=store_name,
                detail=(
                    "confidential object URLs will be returned UNSIGNED and "
                    "customers cannot fetch them; check S3_ENDPOINT/S3_BUCKET"
                ),
            )
    except Exception:  # noqa: BLE001 - a diagnostic must never gate boot
        log.exception("object_signing_probe_failed")

    # Validate that defect codes referenced by correlation rules exist in the
    # seeded taxonomy. This is a best-effort sanity check on seed data, NOT a
    # startup gate: it must NEVER take down the whole API. The first DB
    # connection a fresh container makes can lose a startup race and raise a
    # raw driver error (asyncpg ConnectionDoesNotExistError: "connection was
    # closed in the middle of operation") that is NOT a SQLAlchemyError, so we
    # catch broadly. Real DB-liveness is owned by the /health probe, which
    # Render retries until a connection succeeds (as the worker does) and uses
    # to recycle a genuinely dead instance. A real taxonomy mismatch surfaces
    # via the logged warning rather than crashing prod boot.
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(DefectType.code).where(DefectType.vertical == VerticalType.SOLAR)
            )
            codes = {row[0] for row in result.all()}
            if codes:
                validate_codes_against_taxonomy(codes)
                log.info("taxonomy_validated", code_count=len(codes))
    except Exception as e:  # noqa: BLE001 — best-effort check must not gate boot
        log.warning("taxonomy_validation_skipped", error=str(getattr(e, "orig", None) or e))

    yield
    log.info("shutdown")


def create_app() -> FastAPI:
    settings = get_settings()
    # This process serves POST /api/v1/clerk/webhook, so this is the process
    # that must refuse to start without a signing secret. Checked here rather
    # than in a Settings validator so non-HTTP processes sharing this image
    # (terranova-report-worker) aren't killed by a guard for a path they do
    # not expose. See Settings.assert_webhook_signing_configured.
    settings.assert_webhook_signing_configured()
    # Hide auto-generated docs in prod unless the operator explicitly opts
    # in via expose_openapi_docs. Prevents anonymous visitors from
    # enumerating the 27-endpoint surface — see customer-onboarding
    # newcomer-assessment-2026-06-28 S2.2.
    docs_visible = settings.env != "prod" or settings.expose_openapi_docs
    app = FastAPI(
        title="Terranova Inspection API",
        version="0.1.0",
        description="Drone-based asset inspection for solar PV (v1).",
        lifespan=lifespan,
        docs_url="/docs" if docs_visible else None,
        redoc_url="/redoc" if docs_visible else None,
        openapi_url="/openapi.json" if docs_visible else None,
    )

    # Innermost first (CORS). Outermost last (RequestId, so structlog has
    # request_id bound before anything else runs).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # AuditMiddleware runs inside RequestIdMiddleware so the audit row can
    # quote the same request_id structlog binds. SlowAPIMiddleware wraps
    # AuditMiddleware so rate-limited (429) requests do NOT pollute the
    # audit log — only legitimate authenticated mutations get recorded.
    app.add_middleware(AuditMiddleware)
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(RequestIdMiddleware)
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    register_error_handlers(app)
    app.include_router(api_router, prefix="/api/v1")

    @app.get("/health", tags=["health"])
    @limiter.exempt
    async def health() -> JSONResponse:
        # A4 pilot-readiness: probe must report DB reachability so Render's
        # auto-recycle restarts an instance whose DB connection has died,
        # not just whose Python process is alive. 2-second timeout so a
        # hung DB fails the probe fast instead of holding the response.
        # Response body is intentionally minimal — load-balancer is the
        # consumer; details belong in Sentry/logs, not the public probe.
        try:
            async with asyncio.timeout(2.0):
                async with engine.connect() as conn:
                    await conn.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse(
                {"status": "unhealthy", "reason": "db"},
                status_code=503,
            )
        return JSONResponse({"status": "ok"})

    @app.get("/version", tags=["health"])
    async def version() -> JSONResponse:
        """What code and schema this instance is actually running.

        🔴 WHY THIS EXISTS. `/health` returns 200 from a container running ANY
        version, so a failed deploy is invisible from outside: the backend once
        sat in `Failed deploy` for SEVEN DAYS while `/health` answered 200 from
        the previous image. Nothing served over HTTP could distinguish
        "deployed and healthy" from "healthy, and three weeks stale".

        Deliberately NOT folded into `/health`: that body is minimal because a
        load balancer is its consumer, and a probe that grows a DB query for
        schema metadata is a probe that can fail for a new reason.

        ⛔ AN ABSENT VALUE IS `null`, NEVER A PLAUSIBLE ONE. Off Render there is
        no commit to report, and inventing "unknown"/"dev"/"local" would make a
        stale deploy and an un-instrumented one look identical — which is the
        failure this endpoint exists to end. `null` is checkable; a friendly
        string is not.
        """
        import os

        # `RENDER_GIT_COMMIT` is injected by Render into every service, at
        # build and at runtime (verified against Render's environment-variable
        # docs, 2026-09-08). Its LENGTH is not documented, so it is returned
        # verbatim rather than sliced to an assumed width.
        commit = os.environ.get("RENDER_GIT_COMMIT") or None

        # ⚠️ THE SCHEMA REVISION IS THE HALF THAT CATCHES A HALF-DEPLOY: an
        # image can start correctly while its migrations never ran. Read from
        # the DATABASE, not from the migration files on disk — the files say
        # what SHOULD be applied, and whether it was applied is the entire
        # question.
        schema = None
        try:
            async with asyncio.timeout(2.0):
                async with engine.connect() as conn:
                    row = await conn.execute(
                        text("SELECT version_num FROM alembic_version"))
                    schema = row.scalar_one_or_none()
        except Exception:
            # Unreachable or absent: report null. `/health` already owns "is
            # the database up", and duplicating that verdict here would give
            # two endpoints that can disagree about it.
            schema = None

        return JSONResponse({
            "commit": commit,
            "branch": os.environ.get("RENDER_GIT_BRANCH") or None,
            "service": os.environ.get("RENDER_SERVICE_NAME") or None,
            "instance": os.environ.get("RENDER_INSTANCE_ID") or None,
            "schema_revision": schema,
        })

    return app


app = create_app()
