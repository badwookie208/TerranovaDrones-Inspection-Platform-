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

    # TEMP DIAGNOSTIC (2026-07-01 incident) — runs in the SERVICE process,
    # which is where the runtime DB connection fails while alembic's pre-deploy
    # succeeds. Tries the raw driver connect three ways and logs which works,
    # so we can see it in the deploy logs (Render Shell won't stay up on an
    # unhealthy instance). REMOVE once the connection is fixed.
    try:
        import ssl as _ssl

        import asyncpg as _asyncpg
        from sqlalchemy.engine.url import make_url as _make_url

        _u = _make_url(settings.database_url)
        log.info("db_diag_target", host=_u.host, port=_u.port, db=_u.database, user=_u.username)
        _ctx = _ssl.create_default_context()
        _ctx.check_hostname = False
        _ctx.verify_mode = _ssl.CERT_NONE
        for _name, _kw in (
            ("ssl-context", {"ssl": _ctx}),
            ("ssl-require", {"ssl": "require"}),
            ("no-ssl", {}),
        ):
            try:
                _c = await _asyncpg.connect(
                    host=_u.host, port=_u.port or 5432, user=_u.username,
                    password=_u.password, database=_u.database, timeout=10, **_kw,
                )
                await _c.fetchval("select 1")
                await _c.close()
                log.info("db_diag_result", mode=_name, result="OK")
            except Exception as _e:  # noqa: BLE001 — diagnostic
                log.warning(
                    "db_diag_result", mode=_name, result="FAIL",
                    error=f"{type(_e).__name__}: {str(_e)[:140]}",
                )
    except Exception as _e:  # noqa: BLE001 — diagnostic must never gate boot
        log.warning("db_diag_error", error=f"{type(_e).__name__}: {str(_e)[:140]}")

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

    return app


app = create_app()
