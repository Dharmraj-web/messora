from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EmailOtpCode
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token, register_mess_via_api
from tests.test_messora_phases_4_to_6 import register_student


@pytest.mark.asyncio
async def test_persistent_session_refresh_cookie_and_explicit_logout(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    await register_student(client, "9765000001", "persist.student@messora.in")

    # 1. Non-admin login sets persistent Max-Age cookie and refreshes across reloads until logout
    stu_login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "persist.student@messora.in", "password": "Student@1234"},
    )
    assert stu_login.status_code == 200
    cookie_header = "; ".join(stu_login.headers.get_list("set-cookie"))
    assert "messora_refresh_token=" in cookie_header
    assert "Max-Age=" in cookie_header

    # Simulate app reload -> /auth/refresh succeeds and rotates token
    ref_1 = await client.post("/api/v1/auth/refresh")
    assert ref_1.status_code == 200
    assert ref_1.json()["user"]["role"] == "STUDENT"

    # Explicit logout revokes DB token & clears cookie -> subsequent /auth/refresh fails
    out = await client.post("/api/v1/auth/logout")
    assert out.status_code == 200
    ref_after_logout = await client.post("/api/v1/auth/refresh")
    assert ref_after_logout.status_code == 401

    # 2. Super Admin cookie stays non-persistent (no Max-Age on Set-Cookie)
    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "superadmin@messora.in", "password": "Admin@1234"},
    )
    assert admin_login.status_code == 200
    admin_cookie = "; ".join(admin_login.headers.get_list("set-cookie"))
    assert "messora_refresh_token=" in admin_cookie
    assert "Max-Age=" not in admin_cookie


@pytest.mark.asyncio
async def test_name_plus_password_login_ambiguity_and_super_admin_block(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)

    # Register student ("Test Student"), owner + mess with employee ("Counter Staff")
    await register_student(client, "9765100001", "unique.stu@messora.in")
    reg = await register_mess_via_api(
        client,
        owner_name="Unique Mess Owner",
        owner_email="unique.owner@messora.in",
        owner_mobile="9765100002",
        mess_name="Name Login Mess",
        area="SVKM Gate",
        add_employees=True,
        employees=[
            {
                "full_name": "Counter Staff One",
                "mobile_number": "9765100003",
                "username": "counter_staff_1",
                "password": "Password123",
                "permissions": ["MANAGE_MENU"],
            }
        ],
    )
    assert reg["user"]["role"] == "MESS_OWNER"

    # Unique full_name + password (case-insensitive) succeeds for STUDENT, MESS_OWNER, MESS_EMPLOYEE
    r_stu = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "  student   tester ", "password": "Student@1234"},
    )
    assert r_stu.status_code == 200
    assert r_stu.json()["user"]["role"] == "STUDENT"

    r_own = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "unique mess owner", "password": "Owner@1234"},
    )
    assert r_own.status_code == 200
    assert r_own.json()["user"]["role"] == "MESS_OWNER"

    r_emp = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "Counter Staff One", "password": "Password123"},
    )
    assert r_emp.status_code == 200
    assert r_emp.json()["user"]["role"] == "MESS_EMPLOYEE"

    # SUPER_ADMIN is BLOCKED from full_name lookup (must use email/username)
    admin_by_name = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "Super Admin", "password": "Admin@1234"},
    )
    assert admin_by_name.status_code == 401

    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    assert isinstance(admin_tok, str) and len(admin_tok) > 10

    # Creating a 2nd student sharing full_name="Student Tester" causes 409 AMBIGUOUS_NAME on name login
    await register_student(client, "9765100004", "second.same.name@messora.in")
    ambig = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "Student Tester", "password": "Student@1234"},
    )
    assert ambig.status_code == 409
    assert ambig.json()["error"]["code"] == "AMBIGUOUS_NAME"

    # Both users can still log in cleanly with their unique email
    by_email = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "second.same.name@messora.in", "password": "Student@1234"},
    )
    assert by_email.status_code == 200


@pytest.mark.asyncio
async def test_email_otp_password_reset_rate_limit_expiry_revocation_and_super_admin_block(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    email = "reset.student@messora.in"
    await register_student(client, "9765200001", email)

    # Clear signup EmailOtpCode rows so password reset starts with fresh 2/hour budget
    signup_otps = (await db_session.scalars(select(EmailOtpCode).where(EmailOtpCode.email == email))).all()
    for row in signup_otps:
        await db_session.delete(row)
    await db_session.commit()

    # Sign in to capture an active access JWT + refresh cookie before reset
    pre_login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "Student@1234"},
    )
    assert pre_login.status_code == 200
    old_access_token = pre_login.json()["access_token"]

    # 1. SUPER_ADMIN request returns generic success WITHOUT dispatching any OTP
    admin_req = await client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "superadmin@messora.in"},
    )
    assert admin_req.status_code == 200
    assert "X-Dev-Email-OTP" not in admin_req.headers

    # Also blocked directly at confirm and email-otp/verify
    admin_conf = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": "superadmin@messora.in", "otp": "123456", "new_password": "HackedPassword123"},
    )
    assert admin_conf.status_code == 403
    assert admin_conf.json()["error"]["code"] == "SUPER_ADMIN_RESET_FORBIDDEN"

    # 2. Request 1st reset OTP -> 60s cooldown + 5-min expiry check
    r1 = await client.post("/api/v1/auth/password-reset/request", json={"email": email})
    assert r1.status_code == 200
    otp1 = r1.headers["X-Dev-Email-OTP"]

    cd = await client.post("/api/v1/auth/password-reset/request", json={"email": email})
    assert cd.status_code == 429
    assert cd.json()["error"]["code"] == "OTP_COOLDOWN"

    # Expire OTP1 past 5 minutes -> confirm rejects with OTP_EXPIRED
    otp1_row = await db_session.scalar(
        select(EmailOtpCode).where(EmailOtpCode.email == email, EmailOtpCode.purpose == "PASSWORD_RESET")
    )
    assert otp1_row is not None
    otp1_row.created_at = datetime.now(timezone.utc) - timedelta(minutes=6)
    otp1_row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
    await db_session.commit()

    exp = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": email, "otp": otp1, "new_password": "NewPassword@99"},
    )
    assert exp.status_code == 400
    assert exp.json()["error"]["code"] == "OTP_EXPIRED"

    # 3. Request 2nd reset OTP (allowed under 2/hour limit), verify wrong OTP hits attempt tracking, then confirm
    r2 = await client.post("/api/v1/auth/password-reset/request", json={"email": email})
    assert r2.status_code == 200
    assert r2.json()["remaining_this_hour"] == 0
    otp2 = r2.headers["X-Dev-Email-OTP"]

    # 3rd OTP within hour hits 429 OTP_RATE_LIMIT_EXCEEDED
    r3 = await client.post("/api/v1/auth/password-reset/request", json={"email": email})
    assert r3.status_code == 429
    assert r3.json()["error"]["code"] == "OTP_RATE_LIMIT_EXCEEDED"

    wrong_confirm = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": email, "otp": "000000" if otp2 != "000000" else "999999", "new_password": "NewPassword@99"},
    )
    assert wrong_confirm.status_code == 400
    assert wrong_confirm.json()["error"]["code"] == "OTP_INVALID"

    # Confirm with valid 2nd OTP
    ok_confirm = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"email": email, "otp": otp2, "new_password": "NewPassword@99"},
    )
    assert ok_confirm.status_code == 200

    # Prior access token (token_version++) & refresh session are immediately revoked
    old_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {old_access_token}"},
    )
    assert old_me.status_code == 401
    old_refresh = await client.post("/api/v1/auth/refresh")
    assert old_refresh.status_code == 401

    # Old password fails, new password succeeds
    old_pw = await client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "Student@1234"},
    )
    assert old_pw.status_code == 401
    new_pw = await client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "NewPassword@99"},
    )
    assert new_pw.status_code == 200
