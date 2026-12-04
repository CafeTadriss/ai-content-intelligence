"""Consistent application error types and handlers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base class for expected application errors."""

    status_code: int = 400
    code: str = "application_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class AuthenticationError(AppError):
    status_code = 401
    code = "unauthenticated"


class PermissionDeniedError(AppError):
    status_code = 403
    code = "forbidden"


class BusinessRuleError(AppError):
    """A request is well-formed but violates a domain invariant."""

    status_code = 422
    code = "business_rule_violation"


class ProviderError(AppError):
    status_code = 502
    code = "provider_error"


class UpstreamTimeoutError(AppError):
    status_code = 504
    code = "upstream_timeout"


def error_payload(code: str, message: str, details: Any = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details is not None:
        payload["error"]["details"] = details
    return payload


def _handle_app_error(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_payload(exc.code, exc.message, exc.details),
    )


def _handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [
        {"loc": list(error.get("loc", [])), "msg": error.get("msg", ""), "type": error.get("type")}
        for error in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=error_payload("validation_error", "اعتبارسنجی درخواست انجام نشد.", errors),
    )


def _handle_integrity_error(_: Request, exc: IntegrityError) -> JSONResponse:
    logger.warning("database_integrity_error", extra={"extra_fields": {"error": str(exc.orig)}})
    return JSONResponse(
        status_code=409,
        content=error_payload(
            "database_conflict",
            "این عملیات با داده‌های موجود تعارض دارد؛ احتمالاً منبع قبلاً ثبت شده است.",
        ),
    )


def _handle_database_error(_: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.exception("database_error")
    return JSONResponse(
        status_code=503,
        content=error_payload("database_error", "خطایی در پایگاه داده رخ داد."),
    )


def _handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("unexpected_error")
    return JSONResponse(
        status_code=500,
        content=error_payload("internal_error", "An unexpected internal error occurred."),
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _handle_app_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _handle_validation_error)  # type: ignore[arg-type]
    app.add_exception_handler(IntegrityError, _handle_integrity_error)  # type: ignore[arg-type]
    app.add_exception_handler(SQLAlchemyError, _handle_database_error)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _handle_unexpected_error)
