import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import status

from app.core.config import get_settings
from app.core.errors import AppError


def hash_email_otp(email: str, purpose: str, otp: str) -> str:
    settings = get_settings()
    raw = f"{email.strip().lower()}:{purpose}:{otp.strip()}".encode("utf-8")
    return hmac.new(settings.JWT_SECRET_KEY.encode("utf-8"), raw, hashlib.sha256).hexdigest()


def create_email_verification_token(*, email: str, purpose: str, otp_id: Optional[str] = None) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload: dict = {
        "typ": "email_verification",
        "email": email.strip().lower(),
        "purpose": purpose,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=20)).timestamp()),
    }
    if otp_id:
        payload["otp_id"] = otp_id
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_email_verification_token(
    token: Optional[str],
    *,
    expected_email: str,
    expected_purpose: str,
) -> dict:
    if not token:
        raise AppError(
            "EMAIL_NOT_VERIFIED",
            "Please verify your email address with OTP before continuing.",
            status.HTTP_403_FORBIDDEN,
        )
    settings = get_settings()
    try:
        claims = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise AppError(
            "EMAIL_NOT_VERIFIED",
            "Email verification token is invalid or expired. Please verify your email again.",
            status.HTTP_403_FORBIDDEN,
        ) from exc

    clean_email = expected_email.strip().lower()
    if (
        claims.get("typ") != "email_verification"
        or claims.get("purpose") != expected_purpose
        or claims.get("email") != clean_email
    ):
        raise AppError(
            "EMAIL_NOT_VERIFIED",
            "Email verification token does not match this email address.",
            status.HTTP_403_FORBIDDEN,
        )
    return claims


def verify_email_verification_token(
    token: Optional[str],
    *,
    expected_email: str,
    expected_purpose: str,
) -> str:
    decode_email_verification_token(
        token,
        expected_email=expected_email,
        expected_purpose=expected_purpose,
    )
    return expected_email.strip().lower()
