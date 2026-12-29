from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.config import get_settings


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Applies baseline security headers and Cache-Control defaults."""

    async def dispatch(self, request: Request, call_next) -> Response:
        settings = get_settings()
        response = await call_next(request)

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"

        if settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        path = request.url.path
        if "Cache-Control" not in response.headers:
            if request.method == "GET" and path.startswith("/api/v1/marketplace/messes") and "/reviews" not in path:
                response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=120"
            elif path.startswith("/api/v1/"):
                response.headers["Cache-Control"] = "no-store"

        return response


def redact_sensitive_dict(data: dict) -> dict:
    redacted = {}
    sensitive_keys = {"authorization", "cookie", "password", "password_hash", "otp", "otp_code", "pass_secret", "razorpay_signature"}
    for k, v in data.items():
        if k.lower() in sensitive_keys:
            redacted[k] = "[REDACTED]"
        else:
            redacted[k] = v
    return redacted
