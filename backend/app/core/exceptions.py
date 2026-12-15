"""Centralized domain exceptions and FastAPI error handlers."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.app.core.logging import get_logger, request_id_ctx

logger = get_logger("exceptions")


class CareConnectError(Exception):
    """Base domain error for CareConnect."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    error_code: str = "CARECONNECT_ERROR"

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if error_code:
            self.error_code = error_code
        if status_code:
            self.status_code = status_code
        self.details = details or {}


class AuthenticationError(CareConnectError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "AUTHENTICATION_FAILED"


class AuthorizationError(CareConnectError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "AUTHORIZATION_DENIED"


class TenantIsolationError(CareConnectError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "TENANT_ISOLATION_VIOLATION"


class ResourceNotFoundError(CareConnectError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "RESOURCE_NOT_FOUND"


class ValidationConflictError(CareConnectError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "VALIDATION_CONFLICT"


HTTP_422_CODE = getattr(status, "HTTP_422_UNPROCESSABLE_CONTENT", 422)


class ClinicalSafetyError(CareConnectError):
    status_code = HTTP_422_CODE
    error_code = "CLINICAL_SAFETY_CHECK_FAILED"


class RateLimitExceededError(CareConnectError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    error_code = "RATE_LIMIT_EXCEEDED"


class ExternalIntegrationUnavailableError(CareConnectError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "EXTERNAL_INTEGRATION_UNAVAILABLE"


def _error_payload(
    *,
    error_code: str,
    message: str,
    details: Any = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": error_code,
            "message": message,
            "details": details or {},
            "request_id": request_id_ctx.get(),
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Attach standardized JSON exception handlers to the FastAPI app."""

    @app.exception_handler(CareConnectError)
    async def handle_domain_error(_request: Request, exc: CareConnectError) -> JSONResponse:
        logger.warning(
            "Domain error %s: %s",
            exc.error_code,
            exc.message,
            extra={"extra_data": exc.details},
        )
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(
                error_code=exc.error_code,
                message=exc.message,
                details=exc.details,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=HTTP_422_CODE,
            content=_error_payload(
                error_code="REQUEST_VALIDATION_ERROR",
                message="Input validation failed.",
                details={"errors": exc.errors()},
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_payload(
                error_code="INTERNAL_SERVER_ERROR",
                message="An unexpected error occurred. Contact system administrator.",
            ),
        )
