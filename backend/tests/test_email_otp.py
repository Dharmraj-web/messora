from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import EmailOtpCode, Mess, MessStudent, User
from app.services import email_sender
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token, register_mess_via_api, verify_email_otp


@pytest.mark.asyncio
async def test_email_otp_send_verify_attempts_expiry_and_rate_limit(
    client: AsyncClient, db_session: AsyncSession
):
    email = "student.otp@messora.in"

    # 1. Valid send + verify returns email_verification_token
    s1 = await client.post("/api/v1/auth/email-otp/send", json={"email": email, "purpose": "STUDENT_SIGNUP"})
    assert s1.status_code == 200
    data1 = s1.json()
    assert data1["sent"] is True
    assert data1["expires_in_seconds"] == 300
    assert data1["cooldown_seconds"] == 60
    assert data1["remaining_this_hour"] == 1
    otp1 = s1.headers["X-Dev-Email-OTP"]
    assert len(otp1) == 6 and otp1.isdigit()

    # Immediate resend hits 60s cooldown
    cd = await client.post("/api/v1/auth/email-otp/send", json={"email": email, "purpose": "STUDENT_SIGNUP"})
    assert cd.status_code == 429
    assert cd.json()["error"]["code"] == "OTP_COOLDOWN"

    # Wrong OTP increments attempts and invalidates after 5 failures
    for expected_rem in [4, 3, 2, 1, 0]:
        bad = await client.post(
            "/api/v1/auth/email-otp/verify",
            json={"email": email, "otp": "000000" if otp1 != "000000" else "999999", "purpose": "STUDENT_SIGNUP"},
        )
        assert bad.status_code == 400
        assert bad.json()["error"]["code"] == "OTP_INVALID"
        assert f"{expected_rem} attempts remaining" in bad.json()["error"]["message"]

    # After 5 failed attempts row is consumed, even real OTP fails cleanly
    after_5 = await client.post(
        "/api/v1/auth/email-otp/verify",
        json={"email": email, "otp": otp1, "purpose": "STUDENT_SIGNUP"},
    )
    assert after_5.status_code == 400

    # 2. Age first OTP > 60s so 2nd OTP succeeds; then check expired OTP (> 5 min) returns 400 OTP_EXPIRED
    row1 = await db_session.scalar(select(EmailOtpCode).where(EmailOtpCode.email == email))
    assert row1 is not None
    row1.created_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    await db_session.commit()

    s2 = await client.post("/api/v1/auth/email-otp/send", json={"email": email, "purpose": "STUDENT_SIGNUP"})
    assert s2.status_code == 200
    assert s2.json()["remaining_this_hour"] == 0
    otp2 = s2.headers["X-Dev-Email-OTP"]

    # Age 2nd OTP past 5-min expiry
    row2 = (
        await db_session.scalars(
            select(EmailOtpCode).where(EmailOtpCode.email == email).order_by(EmailOtpCode.created_at.desc())
        )
    ).first()
    assert row2 is not None
    row2.created_at = datetime.now(timezone.utc) - timedelta(minutes=6)
    row2.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    await db_session.commit()

    exp_res = await client.post(
        "/api/v1/auth/email-otp/verify",
        json={"email": email, "otp": otp2, "purpose": "STUDENT_SIGNUP"},
    )
    assert exp_res.status_code == 400
    assert exp_res.json()["error"]["code"] == "OTP_EXPIRED"

    # 3. Sending a 3rd OTP within 60 minutes MUST return 429 OTP_RATE_LIMIT_EXCEEDED
    s3 = await client.post("/api/v1/auth/email-otp/send", json={"email": email, "purpose": "STUDENT_SIGNUP"})
    assert s3.status_code == 429
    assert s3.json()["error"]["code"] == "OTP_RATE_LIMIT_EXCEEDED"
    assert s3.json()["error"]["details"]["retry_after_seconds"] > 0

    # 4. Separate email succeeds with valid OTP
    tok = await verify_email_otp(client, "fresh.otp@messora.in", "STUDENT_SIGNUP")
    assert isinstance(tok, str) and len(tok) > 20


@pytest.mark.asyncio
async def test_failed_smtp_delivery_does_not_burn_hourly_quota(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    async def fail_send(**kwargs):
        raise ConnectionRefusedError("SMTP connection refused")

    monkeypatch.setattr("app.api.v1.auth.send_verification_email", fail_send)
    res = await client.post(
        "/api/v1/auth/email-otp/send",
        json={"email": "smtpfail@messora.in", "purpose": "STUDENT_SIGNUP"},
    )
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "EMAIL_DELIVERY_FAILED"

    rows = (await db_session.scalars(select(EmailOtpCode).where(EmailOtpCode.email == "smtpfail@messora.in"))).all()
    assert len(rows) == 0


@pytest.mark.asyncio
async def test_signup_enforces_email_verification_token_and_auto_links_verified_email(
    client: AsyncClient, db_session: AsyncSession
):
    # Setup approved mess + offline student with matching email
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    reg = await register_mess_via_api(
        client,
        owner_name="Email Link Owner",
        owner_email="emaillinkowner@messora.in",
        owner_mobile="9888000001",
        mess_name="Email Link Mess",
        area="Shirpur",
    )
    mess_id = reg["user"]["mess_id"]
    owner_tok = reg["access_token"]
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Approved"},
    )
    await client.post(
        "/api/v1/owner/students",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "full_name": "Verified Email Offline Student",
            "mobile_number": "9888000077",
            "email": "linked.offline@messora.in",
        },
    )

    # Verify Email A
    tok_a = await verify_email_otp(client, "linked.offline@messora.in", "STUDENT_SIGNUP")

    # 1. Attempting student registration with wrong token or mismatched Email B -> 403 EMAIL_NOT_VERIFIED
    bad_tok = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Spoofer",
            "mobile_number": "9888000055",
            "email": "linked.offline@messora.in",
            "email_verification_token": "not.a.valid.token",
            "password": "Password1",
            "city": "Shirpur",
        },
    )
    assert bad_tok.status_code == 403 and bad_tok.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"

    mismatch_stu = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Spoofer B",
            "mobile_number": "9888000056",
            "email": "other.person@messora.in",
            "email_verification_token": tok_a,
            "password": "Password1",
            "city": "Shirpur",
        },
    )
    assert mismatch_stu.status_code == 403 and mismatch_stu.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"

    # 2. Attempting mess owner registration with unverified/mismatched email -> 403 EMAIL_NOT_VERIFIED
    bad_mess = await client.post(
        "/api/v1/messes/register",
        json={
            "owner_full_name": "Bad Owner",
            "owner_mobile": "9888000066",
            "owner_email": "badowner@messora.in",
            "email_verification_token": tok_a,  # wrong purpose & wrong email!
            "owner_password": "Password1",
            "mess_name": "Unverified Mess",
            "registered_address": "Main Rd",
            "area": "Main Rd",
            "city": "Shirpur",
            "pincode": "425405",
            "contact_phone": "9888000066",
        },
    )
    assert bad_mess.status_code == 403 and bad_mess.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"
    assert await db_session.scalar(select(Mess).where(Mess.name == "Unverified Mess")) is None

    # 3. Valid verified Student signup creates verified user & auto-links matching offline MessStudent
    ok_stu = await client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Verified Offline Student",
            "mobile_number": "9888000088",  # Note: DIFFERENT mobile -> proves linking uses verified EMAIL
            "email": "linked.offline@messora.in",
            "email_verification_token": tok_a,
            "password": "Password1",
            "city": "Shirpur",
        },
    )
    assert ok_stu.status_code == 201
    assert ok_stu.json()["user"]["is_email_verified"] is True

    ms = await db_session.scalar(
        select(MessStudent).where(MessStudent.mess_id == UUID(mess_id), MessStudent.email == "linked.offline@messora.in")
    )
    assert ms is not None and str(ms.user_id) == ok_stu.json()["user"]["id"]


@pytest.mark.asyncio
async def test_email_sender_postfix_and_starttls_and_google_removed(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    sent_calls: list[dict] = []

    async def fake_smtp_send(msg, **kwargs):
        sent_calls.append({"subject": msg["Subject"], "to": msg["To"], "kwargs": kwargs})

    monkeypatch.setattr(email_sender.aiosmtplib, "send", fake_smtp_send)
    settings = get_settings()

    # 1. Local Postfix mode (port 25, no credentials, no TLS)
    monkeypatch.setattr(settings, "EMAIL_OTP_PROVIDER", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "SMTP_PORT", 25)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    monkeypatch.setattr(settings, "SMTP_USE_STARTTLS", False)
    monkeypatch.setattr(settings, "SMTP_USE_TLS", False)

    await email_sender.send_verification_email(to_email="u1@messora.in", otp="123456", purpose="STUDENT_SIGNUP")
    assert sent_calls[0]["subject"] == "Your Messora verification code: 123456"
    assert sent_calls[0]["kwargs"]["hostname"] == "127.0.0.1"
    assert sent_calls[0]["kwargs"]["port"] == 25
    assert sent_calls[0]["kwargs"]["start_tls"] is False
    assert "username" not in sent_calls[0]["kwargs"]

    # 2. Authenticated STARTTLS SMTP (port 587)
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USERNAME", "noreply@messora.in")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "app-password")
    monkeypatch.setattr(settings, "SMTP_USE_STARTTLS", True)

    await email_sender.send_verification_email(to_email="u2@messora.in", otp="654321", purpose="OWNER_REGISTER")
    assert sent_calls[1]["kwargs"]["port"] == 587
    assert sent_calls[1]["kwargs"]["start_tls"] is True
    assert sent_calls[1]["kwargs"]["username"] == "noreply@messora.in"
    assert sent_calls[1]["kwargs"]["password"] == "app-password"

    # 3. Google OAuth routes are completely removed (404)
    g_res = await client.get("/api/v1/auth/google/start")
    assert g_res.status_code == 404
