"""Structured error responses.

All API errors are returned as:
    {"error": {"code": "...", "message": "...", "details": {...}}}

Use `AppError` from route/service code when you want a specific error code.
Generic `HTTPException`s are auto-coded based on status.
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, NoResultFound

from app.core.logging import get_logger

log = get_logger(__name__)


class AppError(HTTPException):
    """Carries a stable error code and structured details in addition to status."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(
            status_code=status_code,
            detail={"code": code, "message": message, "details": details or {}},
        )
        self.code = code


def _envelope(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}}}


_DEFAULT_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_ERROR",
}


def _jsonable_errors(errors: list[Any]) -> list[Any]:
    """Make pydantic's error list safe to serialise.

    🔴 A 422 THAT 500s. Pydantic coerces a numeric bound to the FIELD's type,
    so any constraint on a `Decimal` field (`Field(ge=0)` on a money column)
    lands a `Decimal` in the error's `ctx`. `JSONResponse` cannot encode it, so
    the handler raised TypeError and the client got a 500 — telling the caller
    the server broke when in fact their input was invalid, and hiding which
    field was wrong.

    Live before this change, not introduced by it: `app/schemas/pilot.py`
    bounds `pilot_fee_usd` and `platform_markup_pct`, both Decimal. It only
    surfaced when a bound was added to the invoice total.

    Values are stringified rather than dropped — the caller needs to see the
    bound they violated, and a `ValueError` carried in `ctx` has a useful
    message.
    """
    def clean(value: Any) -> Any:
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        if isinstance(value, dict):
            return {k: clean(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [clean(v) for v in value]
        return str(value)

    return [clean(e) for e in errors]


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_exc_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, dict) and {"code", "message"} <= set(detail):
            return JSONResponse(
                status_code=exc.status_code,
                content=_envelope(
                    detail["code"], detail["message"], detail.get("details") or {}
                ),
            )
        code = _DEFAULT_CODES.get(exc.status_code, "ERROR")
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope(code, str(detail) if detail else code),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_envelope(
                "VALIDATION_ERROR",
                "Request validation failed",
                {"errors": _jsonable_errors(exc.errors())},
            ),
        )

    @app.exception_handler(NoResultFound)
    async def no_result_handler(_request: Request, _exc: NoResultFound) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content=_envelope("NOT_FOUND", "Resource not found"),
        )

    @app.exception_handler(IntegrityError)
    async def integrity_handler(_request: Request, exc: IntegrityError) -> JSONResponse:
        log.warning("integrity_error", error=str(exc.orig) if exc.orig else str(exc))
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=_envelope("CONFLICT", "Database integrity constraint violated"),
        )

    @app.exception_handler(Exception)
    async def fallback_handler(_request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", error=str(exc))
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_envelope("INTERNAL_ERROR", "Internal server error"),
        )
