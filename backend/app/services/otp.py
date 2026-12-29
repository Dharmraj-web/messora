from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import generate_otp_code, hash_otp
from app.db.models import OtpVerification


async def create_and_dispatch_otp(
    db: AsyncSession,
    *,
    mobile_number: str,
    purpose: str,
) -> tuple[OtpVerification, Optional[str]]:
    settings = get_settings()
    code = generate_otp_code()
    now = datetime.now(timezone.utc)
    otp = OtpVerification(
        mobile_number=mobile_number.strip(),
        purpose=purpose,
        otp_hash=hash_otp(mobile_number.strip(), purpose, code),
        attempts=0,
        max_attempts=5,
        expires_at=now + timedelta(minutes=10),
    )
    db.add(otp)
    await db.flush()

    if settings.is_development:
        print(f"[MESSORA DEV OTP] mobile={mobile_number} purpose={purpose} code={code}", flush=True)
        return otp, code
    return otp, None


async def verify_otp_code(
    db: AsyncSession,
    *,
    mobile_number: str,
    purpose: str,
    otp_code: str,
) -> OtpVerification:
    now = datetime.now(timezone.utc)
    otp = await db.scalar(
        select(OtpVerification)
        .where(
            OtpVerification.mobile_number == mobile_number.strip(),
            OtpVerification.purpose == purpose,
            OtpVerification.verified_at.is_(None),
        )
        .order_by(desc(OtpVerification.created_at))
    )
    if not otp:
        raise AppError("OTP_NOT_FOUND", "No active OTP found for this mobile number", status.HTTP_400_BAD_REQUEST)
    if otp.expires_at < now:
        raise AppError("OTP_EXPIRED", "OTP has expired; please request a new one", status.HTTP_400_BAD_REQUEST)
    if otp.attempts >= otp.max_attempts:
        raise AppError(
            "OTP_LOCKED",
            "Maximum verification attempts exceeded; please request a new OTP",
            status.HTTP_429_TOO_MANY_REQUESTS,
        )

    expected_hash = hash_otp(mobile_number.strip(), purpose, otp_code.strip())
    if otp.otp_hash != expected_hash:
        otp.attempts += 1
        await db.commit()
        remaining = max(0, otp.max_attempts - otp.attempts)
        raise AppError(
            "OTP_INVALID",
            f"Incorrect OTP. {remaining} attempts remaining.",
            status.HTTP_400_BAD_REQUEST,
        )

    otp.verified_at = now
    await db.flush()
    return otp
