import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import ALL_EMPLOYEE_PERMISSIONS, AuthContext, bearer_scheme, get_current_auth, get_db
from app.core.errors import AppError
from app.core.rate_limit import client_ip, enforce_rate_limit
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.db.models import EmailOtpCode, EmployeePermission, Mess, MessEmployee, MessStudent, RefreshToken, User
from app.schemas.auth import (
    AuthResponse,
    EmailOtpSendRequest,
    EmailOtpSendResponse,
    EmailOtpVerifyRequest,
    EmailOtpVerifyResponse,
    LoginRequest,
    MessageResponse,
    OtpSendRequest,
    OtpVerifyRequest,
    OtpVerifyResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    StudentRegisterRequest,
    UserSummary,
)
from app.services.email_otp import (
    create_email_verification_token,
    decode_email_verification_token,
    hash_email_otp,
    verify_email_verification_token,
)
from app.services.email_sender import send_verification_email
from app.services.otp import create_and_dispatch_otp, verify_otp_code

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_refresh_cookie(response: Response, raw_token: str, *, persistent: bool = True) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=settings.REFRESH_COOKIE_SECURE,
        max_age=(settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400) if persistent else None,
        path="/api/v1/auth",
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(key=settings.REFRESH_COOKIE_NAME, path="/api/v1/auth")


async def build_user_summary(db: AsyncSession, user: User) -> tuple[UserSummary, Optional[Mess]]:
    mess: Optional[Mess] = None
    permissions: list[str] = []

    if user.role == "MESS_OWNER":
        mess = await db.scalar(select(Mess).where(Mess.owner_id == user.id))
        permissions = sorted(ALL_EMPLOYEE_PERMISSIONS)
    elif user.role == "MESS_EMPLOYEE":
        emp = await db.scalar(select(MessEmployee).where(MessEmployee.user_id == user.id))
        if emp:
            mess = await db.scalar(select(Mess).where(Mess.id == emp.mess_id))
            perm_rows = (
                await db.scalars(
                    select(EmployeePermission.permission).where(EmployeePermission.employee_id == emp.id)
                )
            ).all()
            permissions = sorted(perm_rows)

    summary = UserSummary(
        id=user.id,
        role=user.role,
        full_name=user.full_name,
        email=user.email,
        mobile_number=user.mobile_number,
        username=user.username,
        city=user.city,
        college_name=user.college_name,
        is_active=user.is_active,
        is_mobile_verified=user.is_mobile_verified,
        is_email_verified=user.is_email_verified,
        mess_id=mess.id if mess else None,
        mess_name=mess.name if mess else None,
        mess_status=mess.status if mess else None,
        permissions=permissions,
    )
    return summary, mess


async def issue_auth_tokens(
    db: AsyncSession,
    response: Response,
    user: User,
) -> AuthResponse:
    settings = get_settings()
    summary, mess = await build_user_summary(db, user)
    access_token = create_access_token(
        user_id=user.id,
        role=user.role,
        token_version=user.token_version,
        mess_id=mess.id if mess else None,
    )
    raw_refresh = generate_refresh_token()
    refresh_row = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw_refresh),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(refresh_row)
    await db.flush()
    _set_refresh_cookie(response, raw_refresh, persistent=(user.role != "SUPER_ADMIN"))
    return AuthResponse(
        access_token=access_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=summary,
    )


async def _dispatch_email_otp(
    db: AsyncSession,
    *,
    email: str,
    purpose: str,
    response: Response,
) -> EmailOtpSendResponse:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    hour_ago = now - timedelta(minutes=60)
    hourly_rows = (
        await db.scalars(
            select(EmailOtpCode)
            .where(EmailOtpCode.email == email, EmailOtpCode.created_at >= hour_ago)
            .order_by(desc(EmailOtpCode.created_at))
        )
    ).all()

    if len(hourly_rows) >= settings.OTP_MAX_PER_EMAIL_PER_HOUR:
        oldest_in_window = hourly_rows[-1].created_at
        retry_after = max(1, int((oldest_in_window + timedelta(minutes=60) - now).total_seconds()))
        raise AppError(
            "OTP_RATE_LIMIT_EXCEEDED",
            "Maximum 2 OTPs per hour reached for this email. Please try again later.",
            status.HTTP_429_TOO_MANY_REQUESTS,
            details={"retry_after_seconds": retry_after},
        )

    if hourly_rows:
        elapsed = (now - hourly_rows[0].created_at).total_seconds()
        if elapsed < settings.OTP_COOLDOWN_SECONDS:
            retry_after = max(1, int(settings.OTP_COOLDOWN_SECONDS - elapsed))
            raise AppError(
                "OTP_COOLDOWN",
                f"Please wait {retry_after} seconds before requesting another OTP.",
                status.HTTP_429_TOO_MANY_REQUESTS,
                details={"retry_after_seconds": retry_after},
            )

    await db.execute(
        update(EmailOtpCode)
        .where(
            EmailOtpCode.email == email,
            EmailOtpCode.purpose == purpose,
            EmailOtpCode.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )

    otp = f"{secrets.randbelow(1_000_000):06d}"
    otp_row = EmailOtpCode(
        email=email,
        purpose=purpose,
        otp_hash=hash_email_otp(email, purpose, otp),
        attempts=0,
        max_attempts=5,
        expires_at=now + timedelta(minutes=5),
    )
    db.add(otp_row)
    await db.flush()

    try:
        await send_verification_email(to_email=email, otp=otp, purpose=purpose)
    except Exception as exc:
        await db.rollback()
        raise AppError(
            "EMAIL_DELIVERY_FAILED",
            "Could not deliver verification email. Please verify your email address and try again.",
            status.HTTP_503_SERVICE_UNAVAILABLE,
        ) from exc

    await db.commit()
    if settings.is_development:
        response.headers["X-Dev-Email-OTP"] = otp

    remaining = max(0, settings.OTP_MAX_PER_EMAIL_PER_HOUR - (len(hourly_rows) + 1))
    return EmailOtpSendResponse(
        sent=True,
        message="Verification code sent.",
        expires_in_seconds=300,
        cooldown_seconds=settings.OTP_COOLDOWN_SECONDS,
        remaining_this_hour=remaining,
    )


async def _verify_email_otp_row(
    db: AsyncSession,
    *,
    email: str,
    purpose: str,
    otp: str,
) -> EmailOtpCode:
    now = datetime.now(timezone.utc)
    otp_row = await db.scalar(
        select(EmailOtpCode)
        .where(
            EmailOtpCode.email == email,
            EmailOtpCode.purpose == purpose,
            EmailOtpCode.consumed_at.is_(None),
        )
        .order_by(desc(EmailOtpCode.created_at))
    )
    if not otp_row:
        raise AppError("OTP_INVALID", "Invalid or already used verification code.", status.HTTP_400_BAD_REQUEST)

    if now > otp_row.expires_at:
        otp_row.consumed_at = now
        await db.commit()
        raise AppError(
            "OTP_EXPIRED",
            "This OTP has expired (5-minute limit). Please request a new code.",
            status.HTTP_400_BAD_REQUEST,
        )

    if otp_row.attempts >= otp_row.max_attempts:
        otp_row.consumed_at = now
        await db.commit()
        raise AppError(
            "OTP_MAX_ATTEMPTS",
            "Maximum verification attempts exceeded. Please request a new OTP.",
            status.HTTP_400_BAD_REQUEST,
        )

    expected_hash = hash_email_otp(email, purpose, otp)
    if not hmac.compare_digest(otp_row.otp_hash, expected_hash):
        otp_row.attempts += 1
        if otp_row.attempts >= otp_row.max_attempts:
            otp_row.consumed_at = now
        await db.commit()
        remaining = max(0, otp_row.max_attempts - otp_row.attempts)
        raise AppError(
            "OTP_INVALID",
            f"Incorrect OTP. {remaining} attempts remaining.",
            status.HTTP_400_BAD_REQUEST,
        )

    otp_row.consumed_at = now
    return otp_row


@router.post("/email-otp/send", response_model=EmailOtpSendResponse)
async def send_email_otp(
    payload: EmailOtpSendRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> EmailOtpSendResponse:
    settings = get_settings()
    email = str(payload.email).strip().lower()
    await enforce_rate_limit(f"email_otp_ip:{client_ip(request)}", limit=20, window_seconds=60)

    if payload.purpose in {"STUDENT_SIGNUP", "OWNER_REGISTER"}:
        if await db.scalar(select(User.id).where(func.lower(User.email) == email)):
            raise AppError(
                "EMAIL_ALREADY_EXISTS",
                "An account with this email already exists",
                status.HTTP_409_CONFLICT,
            )

    if payload.purpose == "PASSWORD_RESET":
        target = await db.scalar(select(User).where(func.lower(User.email) == email))
        if not target or not target.is_active or target.role == "SUPER_ADMIN":
            # Never dispatch reset OTP for SUPER_ADMIN or reveal non-existent accounts
            return EmailOtpSendResponse(
                sent=True,
                message="If an eligible account exists for this email, a 6-digit verification code has been sent.",
                expires_in_seconds=300,
                cooldown_seconds=settings.OTP_COOLDOWN_SECONDS,
                remaining_this_hour=1,
            )

    return await _dispatch_email_otp(db, email=email, purpose=payload.purpose, response=response)


@router.post("/email-otp/verify", response_model=EmailOtpVerifyResponse)
async def verify_email_otp(
    payload: EmailOtpVerifyRequest,
    response: Response,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> EmailOtpVerifyResponse:
    email = str(payload.email).strip().lower()
    now = datetime.now(timezone.utc)

    if payload.purpose == "PASSWORD_RESET":
        target = await db.scalar(select(User).where(func.lower(User.email) == email))
        if target and target.role == "SUPER_ADMIN":
            raise AppError(
                "SUPER_ADMIN_RESET_FORBIDDEN",
                "Self-service password reset is disabled for Super Admin accounts.",
                status.HTTP_403_FORBIDDEN,
            )

    otp_row = await _verify_email_otp_row(db, email=email, purpose=payload.purpose, otp=payload.otp)

    if payload.purpose == "EMAIL_VERIFY" and credentials and credentials.credentials:
        try:
            tok = decode_access_token(credentials.credentials)
            auth_user = await db.scalar(select(User).where(User.id == tok["sub"]))
            if auth_user and auth_user.email and auth_user.email.lower() == email:
                auth_user.is_email_verified = True
                auth_user.email_verified_at = auth_user.email_verified_at or now
                if auth_user.role == "STUDENT":
                    await db.execute(
                        update(MessStudent)
                        .where(func.lower(MessStudent.email) == email, MessStudent.user_id.is_(None))
                        .values(user_id=auth_user.id)
                    )
        except Exception:
            pass

    await db.commit()
    token = create_email_verification_token(email=email, purpose=payload.purpose, otp_id=str(otp_row.id))
    settings = get_settings()
    response.set_cookie(
        key="messora_email_verified",
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.REFRESH_COOKIE_SECURE,
        max_age=1200,
        path="/api/v1",
    )
    return EmailOtpVerifyResponse(
        verified=True,
        email=email,
        purpose=payload.purpose,
        email_verification_token=token,
    )


@router.post("/password-reset/request", response_model=EmailOtpSendResponse)
async def request_password_reset_otp(
    payload: PasswordResetRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> EmailOtpSendResponse:
    settings = get_settings()
    email = str(payload.email).strip().lower()
    await enforce_rate_limit(f"pw_reset_ip:{client_ip(request)}", limit=20, window_seconds=60)

    target = await db.scalar(select(User).where(func.lower(User.email) == email))
    if not target or not target.is_active or target.role == "SUPER_ADMIN":
        return EmailOtpSendResponse(
            sent=True,
            message="If an eligible account exists for this email, a 6-digit reset code has been sent.",
            expires_in_seconds=300,
            cooldown_seconds=settings.OTP_COOLDOWN_SECONDS,
            remaining_this_hour=1,
        )

    res = await _dispatch_email_otp(db, email=email, purpose="PASSWORD_RESET", response=response)
    res.message = "If an eligible account exists for this email, a 6-digit reset code has been sent."
    return res


@router.post("/password-reset/confirm", response_model=MessageResponse)
async def confirm_password_reset(
    payload: PasswordResetConfirmRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    email = str(payload.email).strip().lower()
    target = await db.scalar(select(User).where(func.lower(User.email) == email))

    if target and target.role == "SUPER_ADMIN":
        raise AppError(
            "SUPER_ADMIN_RESET_FORBIDDEN",
            "Self-service password reset is disabled for Super Admin accounts.",
            status.HTTP_403_FORBIDDEN,
        )
    if not target or not target.is_active:
        raise AppError("OTP_INVALID", "Invalid verification code or account.", status.HTTP_400_BAD_REQUEST)

    if payload.otp:
        otp_row = await _verify_email_otp_row(db, email=email, purpose="PASSWORD_RESET", otp=payload.otp)
        otp_row.purpose = "PASSWORD_RESET_DONE"
    elif payload.email_verification_token:
        claims = decode_email_verification_token(
            payload.email_verification_token,
            expected_email=email,
            expected_purpose="PASSWORD_RESET",
        )
        otp_id_str = claims.get("otp_id")
        if otp_id_str:
            try:
                otp_uuid = UUID(str(otp_id_str))
            except ValueError as exc:
                raise AppError("EMAIL_NOT_VERIFIED", "Invalid verification token.", status.HTTP_403_FORBIDDEN) from exc
            otp_row = await db.scalar(
                select(EmailOtpCode).where(
                    EmailOtpCode.id == otp_uuid,
                    EmailOtpCode.email == email,
                    EmailOtpCode.purpose == "PASSWORD_RESET",
                )
            )
            if not otp_row:
                raise AppError(
                    "EMAIL_NOT_VERIFIED",
                    "This verification code has already been used. Please request a new OTP.",
                    status.HTTP_403_FORBIDDEN,
                )
            otp_row.purpose = "PASSWORD_RESET_DONE"
    else:
        raise AppError(
            "OTP_REQUIRED",
            "Provide the 6-digit OTP code or verified email token.",
            status.HTTP_400_BAD_REQUEST,
        )

    now = datetime.now(timezone.utc)
    target.password_hash = hash_password(payload.new_password)
    target.token_version += 1
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    _clear_refresh_cookie(response)
    await db.commit()
    return MessageResponse(message="Password updated successfully. Please sign in with your new password.")


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
@router.post("/student/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register_student(
    payload: StudentRegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    await enforce_rate_limit(f"student_register:{client_ip(request)}", limit=10, window_seconds=60)
    mobile = payload.mobile_number.strip()
    email = verify_email_verification_token(
        payload.email_verification_token,
        expected_email=str(payload.email),
        expected_purpose="STUDENT_SIGNUP",
    )

    existing_mobile = await db.scalar(select(User.id).where(User.mobile_number == mobile))
    if existing_mobile:
        raise AppError("MOBILE_EXISTS", "An account with this mobile number already exists", status.HTTP_409_CONFLICT)

    existing_email = await db.scalar(select(User.id).where(func.lower(User.email) == email))
    if existing_email:
        raise AppError("EMAIL_EXISTS", "An account with this email already exists", status.HTTP_409_CONFLICT)

    now = datetime.now(timezone.utc)
    user = User(
        role="STUDENT",
        full_name=payload.full_name.strip(),
        mobile_number=mobile,
        email=email,
        password_hash=hash_password(payload.password),
        city=payload.city.strip(),
        college_name=payload.college_name.strip() if payload.college_name else None,
        is_active=True,
        is_mobile_verified=False,
        is_email_verified=True,
        email_verified_at=now,
    )
    db.add(user)
    await db.flush()

    # Auto-link unlinked offline MessStudent rows matching verified email ONLY (never unverified phone)
    await db.execute(
        update(MessStudent)
        .where(func.lower(MessStudent.email) == email, MessStudent.user_id.is_(None))
        .values(user_id=user.id)
    )

    auth_res = await issue_auth_tokens(db, response, user)
    await db.commit()
    return auth_res


@router.post("/otp/send", response_model=MessageResponse)
async def send_otp(
    payload: OtpSendRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    ip = client_ip(request)
    await enforce_rate_limit(f"otp_send_ip:{ip}", limit=8, window_seconds=60)
    await enforce_rate_limit(f"otp_send_mob:{payload.mobile_number.strip()}", limit=5, window_seconds=60)
    _, dev_code = await create_and_dispatch_otp(
        db,
        mobile_number=payload.mobile_number.strip(),
        purpose=payload.purpose,
    )
    await db.commit()
    if dev_code:
        response.headers["X-Dev-OTP-Code"] = dev_code
    return MessageResponse(message="OTP sent successfully. Valid for 10 minutes.")


@router.post("/otp/verify", response_model=OtpVerifyResponse)
async def verify_otp(
    payload: OtpVerifyRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> OtpVerifyResponse:
    await enforce_rate_limit(f"otp_verify:{client_ip(request)}", limit=10, window_seconds=60)
    mobile = payload.mobile_number.strip()
    await verify_otp_code(
        db,
        mobile_number=mobile,
        purpose=payload.purpose,
        otp_code=payload.otp_code,
    )
    linked = False
    user = await db.scalar(select(User).where(User.mobile_number == mobile))
    if user and payload.purpose == "SIGNUP":
        user.is_mobile_verified = True
        link_res = await db.execute(
            update(MessStudent)
            .where(MessStudent.mobile_number == mobile, MessStudent.user_id.is_(None))
            .values(user_id=user.id)
        )
        linked = (link_res.rowcount or 0) > 0
    await db.commit()
    return OtpVerifyResponse(message="OTP verified successfully.", linked_account=linked)


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    ident = " ".join(payload.identifier.strip().split())
    ident_lower = ident.lower()
    await enforce_rate_limit(f"login:{client_ip(request)}:{ident_lower}", limit=10, window_seconds=60)

    user = await db.scalar(
        select(User).where(
            or_(
                func.lower(User.email) == ident_lower,
                User.mobile_number == ident,
                func.lower(User.username) == ident_lower,
            )
        )
    )
    if not user:
        name_matches = (
            await db.scalars(
                select(User).where(
                    User.role != "SUPER_ADMIN",
                    func.lower(func.trim(User.full_name)) == ident_lower,
                )
            )
        ).all()
        if len(name_matches) > 1:
            raise AppError(
                "AMBIGUOUS_NAME",
                "Multiple accounts share this name. Please sign in using your email address.",
                status.HTTP_409_CONFLICT,
            )
        if len(name_matches) == 1:
            user = name_matches[0]
    if not user or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise AppError("INVALID_CREDENTIALS", "Invalid login identifier or password", status.HTTP_401_UNAUTHORIZED)

    if not user.is_active:
        raise AppError("ACCOUNT_DISABLED", "This account has been deactivated", status.HTTP_403_FORBIDDEN)

    if user.role == "MESS_EMPLOYEE":
        emp = await db.scalar(select(MessEmployee).where(MessEmployee.user_id == user.id))
        if not emp or not emp.is_active:
            raise AppError(
                "EMPLOYEE_DEACTIVATED",
                "Employee access is currently deactivated by the mess owner",
                status.HTTP_403_FORBIDDEN,
            )

    auth_res = await issue_auth_tokens(db, response, user)
    await db.commit()
    return auth_res


@router.post("/refresh", response_model=AuthResponse)
async def refresh_session(
    response: Response,
    messora_refresh_token: Optional[str] = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    if not messora_refresh_token:
        raise AppError("MISSING_REFRESH_TOKEN", "Refresh token cookie missing", status.HTTP_401_UNAUTHORIZED)

    token_hash = hash_token(messora_refresh_token)
    rt = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    now = datetime.now(timezone.utc)
    if not rt or rt.revoked_at is not None or rt.expires_at < now:
        _clear_refresh_cookie(response)
        raise AppError("INVALID_REFRESH_TOKEN", "Refresh token is invalid or expired", status.HTTP_401_UNAUTHORIZED)

    user = await db.scalar(select(User).where(User.id == rt.user_id))
    if not user or not user.is_active:
        _clear_refresh_cookie(response)
        raise AppError("ACCOUNT_DISABLED", "Account unavailable", status.HTTP_401_UNAUTHORIZED)

    if user.role == "MESS_EMPLOYEE":
        emp = await db.scalar(select(MessEmployee).where(MessEmployee.user_id == user.id))
        if not emp or not emp.is_active:
            _clear_refresh_cookie(response)
            raise AppError("EMPLOYEE_DEACTIVATED", "Employee access revoked", status.HTTP_401_UNAUTHORIZED)

    # Rotate refresh token
    settings = get_settings()
    raw_new = generate_refresh_token()
    new_rt = RefreshToken(
        user_id=user.id,
        token_hash=hash_token(raw_new),
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(new_rt)
    await db.flush()
    rt.revoked_at = now
    rt.replaced_by_id = new_rt.id

    summary, mess = await build_user_summary(db, user)
    access_token = create_access_token(
        user_id=user.id,
        role=user.role,
        token_version=user.token_version,
        mess_id=mess.id if mess else None,
    )
    _set_refresh_cookie(response, raw_new, persistent=(user.role != "SUPER_ADMIN"))
    await db.commit()
    return AuthResponse(
        access_token=access_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=summary,
    )


@router.post("/logout", response_model=MessageResponse)
async def logout(
    response: Response,
    messora_refresh_token: Optional[str] = Cookie(default=None),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    if messora_refresh_token:
        token_hash = hash_token(messora_refresh_token)
        rt = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
        if rt and rt.revoked_at is None:
            rt.revoked_at = datetime.now(timezone.utc)
            await db.commit()
    _clear_refresh_cookie(response)
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=UserSummary)
async def get_me(
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> UserSummary:
    summary, _ = await build_user_summary(db, auth.user)
    return summary
