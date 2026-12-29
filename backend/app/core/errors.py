import logging
from typing import Any, Optional

from fastapi import HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.config import get_settings

logger = logging.getLogger("messora.errors")


class AppError(HTTPException):
    """Domain exception producing Messora's structured JSON error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Optional[Any] = None,
    ) -> None:
        self.code = code
        self.message = message
        self.details = details
        super().__init__(status_code=status_code, detail=message)


def error_envelope(code: str, message: str, details: Optional[Any] = None) -> dict:
    payload: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details is not None:
        payload["error"]["details"] = details
    if code == "UPGRADE_REQUIRED":
        payload["code"] = code
        payload["message"] = message
        if isinstance(details, dict) and details.get("feature"):
            payload["feature"] = details["feature"]
    return payload


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_envelope(exc.code, exc.message, exc.details),
    )


async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=error_envelope(f"HTTP_{exc.status_code}", str(exc.detail)),
    )


async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    settings = get_settings()
    details = None if settings.is_production else exc.errors()
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=error_envelope("VALIDATION_ERROR", "Request validation failed", details),
    )


async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    settings = get_settings()
    logger.exception("Unhandled server exception: %s", exc.__class__.__name__)
    if settings.is_production:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=error_envelope("INTERNAL_SERVER_ERROR", "An unexpected error occurred. Please try again."),
        )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=error_envelope("INTERNAL_SERVER_ERROR", f"{exc.__class__.__name__}: {exc}"),
    )
