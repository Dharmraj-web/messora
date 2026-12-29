import hashlib
import hmac
import io
import json
from datetime import timedelta
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import get_db
from app.core.rate_limit import reset_rate_limiter
from app.db.models import MessDocument, Notification, PushSubscription, User
from app.db.rls import set_rls_context
from app.main import app
from app.services import notifications as notif_service
from app.services.mess_helpers import now_ist
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token, register_mess_via_api, verify_email_otp


@pytest.mark.asyncio
async def test_security_headers_and_strict_cors(client: AsyncClient):
    res = await client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "camera=(self)" in (res.headers.get("Permissions-Policy") or "")
    assert "no-store" in (res.headers.get("Cache-Control") or "")

    mkt = await client.get("/api/v1/marketplace/messes")
    assert mkt.status_code == 200
    assert "max-age=60" in (mkt.headers.get("Cache-Control") or "")

    # Unlisted origin must not receive Access-Control-Allow-Origin
    bad_cors = await client.options(
        "/api/v1/marketplace/messes",
        headers={"Origin": "https://evil-phishing.example", "Access-Control-Request-Method": "GET"},
    )
    assert bad_cors.headers.get("access-control-allow-origin") is None


@pytest.mark.asyncio
async def test_production_error_handler_hides_details(db_session: AsyncSession):
    from fastapi import APIRouter

    temp_router = APIRouter()

    @temp_router.get("/api/v1/_test_boom")
    async def boom():
        raise RuntimeError("SECRET_DB_DSN=postgres://secret:pw@host/db")

    app.include_router(temp_router)
    settings = get_settings()
    orig_env = settings.APP_ENV
    settings.APP_ENV = "production"

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://testserver") as prod_client:
            resp = await prod_client.get("/api/v1/_test_boom")
            assert resp.status_code == 500
            body = resp.json()
            assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"
            assert "SECRET_DB_DSN" not in resp.text
            assert "Traceback" not in resp.text
    finally:
        settings.APP_ENV = orig_env
        app.dependency_overrides.clear()
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != "/api/v1/_test_boom"]


@pytest.mark.asyncio
async def test_rate_limiting_login_and_pass_fallback_code(client: AsyncClient, db_session: AsyncSession):
    # 1. Login rate limit (>10/min -> 429)
    for i in range(10):
        r = await client.post("/api/v1/auth/login", json={"identifier": "nobody@messora.in", "password": "wrong"})
        assert r.status_code == 401, f"Expected 401 before rate limit on attempt {i+1}, got {r.status_code}"

    blocked = await client.post("/api/v1/auth/login", json={"identifier": "nobody@messora.in", "password": "wrong"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"

    # 2. Pass fallback 6-digit code rate limit (>5 failed attempts/min -> 429)
    reset_rate_limiter()
    admin = await create_super_admin(db_session)
    admin_tok = await login_token(client, admin.email, "Admin@1234")
    reg = await register_mess_via_api(
        client,
        owner_name="Rate Owner",
        owner_email="rateowner@messora.in",
        owner_mobile="9800001111",
        mess_name="Rate Mess",
        area="Shirpur",
    )
    mess_id = reg["user"]["mess_id"]
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Approved"},
    )
    owner_tok = await login_token(client, "rateowner@messora.in", "Owner@1234")

    for i in range(5):
        vr = await client.post(
            "/api/v1/passes/verify",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={"fallback_code": "000000", "meal_slot": "LUNCH"},
        )
        assert vr.status_code == 404, f"Expected 404 on attempt {i+1}, got {vr.status_code}"

    vr_blocked = await client.post(
        "/api/v1/passes/verify",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"fallback_code": "000000", "meal_slot": "LUNCH"},
    )
    assert vr_blocked.status_code == 429
    assert vr_blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"


@pytest.mark.asyncio
async def test_employee_deactivation_revokes_refresh_tokens_immediately(client: AsyncClient, db_session: AsyncSession):
    admin = await create_super_admin(db_session)
    admin_tok = await login_token(client, admin.email, "Admin@1234")
    reg = await register_mess_via_api(
        client,
        owner_name="Revoke Owner",
        owner_email="revokeowner@messora.in",
        owner_mobile="9800002222",
        mess_name="Revoke Mess",
        area="Shirpur",
        add_employees=True,
        employees=[
            {
                "full_name": "Staff One",
                "mobile_number": "9800002223",
                "username": "staffone_revoke",
                "password": "Staff@1234",
                "permissions": ["MANAGE_MENU"],
            }
        ],
    )
    await client.post(
        f"/api/v1/admin/messes/{reg['user']['mess_id']}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Approved"},
    )
    owner_tok = await login_token(client, "revokeowner@messora.in", "Owner@1234")

    # Employee logs in and obtains HTTP-only refresh cookie
    emp_login = await client.post(
        "/api/v1/auth/login",
        json={"identifier": "staffone_revoke", "password": "Staff@1234"},
    )
    assert emp_login.status_code == 200
    assert emp_login.cookies.get("messora_refresh_token")

    # Refresh works while active
    r1 = await client.post("/api/v1/auth/refresh")
    assert r1.status_code == 200

    # Owner deactivates employee
    emp_list = await client.get("/api/v1/owner/employees", headers={"Authorization": f"Bearer {owner_tok}"})
    emp_id = emp_list.json()[0]["id"]
    deact = await client.patch(
        f"/api/v1/owner/employees/{emp_id}/status",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"is_active": False},
    )
    assert deact.status_code == 200

    # Refresh MUST immediately fail (401) because refresh_tokens are revoked + token_version++
    r2 = await client.post("/api/v1/auth/refresh")
    assert r2.status_code == 401


@pytest.mark.asyncio
async def test_postgresql_rls_tenant_isolation(client: AsyncClient, db_session: AsyncSession):
    admin = await create_super_admin(db_session)
    admin_tok = await login_token(client, admin.email, "Admin@1234")

    reg_a = await register_mess_via_api(
        client,
        owner_name="RLS Owner A",
        owner_email="rlsa@messora.in",
        owner_mobile="9800003331",
        mess_name="RLS Mess A",
        area="Shirpur",
    )
    reg_b = await register_mess_via_api(
        client,
        owner_name="RLS Owner B",
        owner_email="rlsb@messora.in",
        owner_mobile="9800003332",
        mess_name="RLS Mess B",
        area="Shirpur",
    )
    for mid in (reg_a["user"]["mess_id"], reg_b["user"]["mess_id"]):
        await client.post(
            f"/api/v1/admin/messes/{mid}/approve",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"note": "Approved"},
        )
        await client.post(
            f"/api/v1/admin/messes/{mid}/plan",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"plan_tier": "PRO", "billing_cycle": "MONTHLY"},
        )

    tok_a = await login_token(client, "rlsa@messora.in", "Owner@1234")
    tok_b = await login_token(client, "rlsb@messora.in", "Owner@1234")
    await client.post(
        "/api/v1/owner/students",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"full_name": "Student Alpha", "mobile_number": "9111111111"},
    )
    await client.post(
        "/api/v1/owner/students",
        headers={"Authorization": f"Bearer {tok_b}"},
        json={"full_name": "Student Beta", "mobile_number": "9222222222"},
    )

    # Enable RLS policy on mess_students (matching migration 0003) and query via a non-superuser role
    await db_session.execute(
        text(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'messora_rls_tester') THEN
                    CREATE ROLE messora_rls_tester NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
                END IF;
            END $$;
            """
        )
    )
    await db_session.execute(text("GRANT USAGE ON SCHEMA public TO messora_rls_tester;"))
    await db_session.execute(text("GRANT SELECT, UPDATE ON mess_students TO messora_rls_tester;"))
    await db_session.execute(text('ALTER TABLE "mess_students" ENABLE ROW LEVEL SECURITY;'))
    await db_session.execute(text('ALTER TABLE "mess_students" FORCE ROW LEVEL SECURITY;'))
    await db_session.execute(text('DROP POLICY IF EXISTS "mess_students_tenant_isolation" ON "mess_students";'))
    await db_session.execute(
        text(
            """
            CREATE POLICY "mess_students_tenant_isolation" ON "mess_students"
            USING (
                coalesce(nullif(current_setting('app.bypass_rls', true), ''), 'true') = 'true'
                OR mess_id::text = nullif(current_setting('app.current_mess_id', true), '')
            )
            WITH CHECK (
                coalesce(nullif(current_setting('app.bypass_rls', true), ''), 'true') = 'true'
                OR mess_id::text = nullif(current_setting('app.current_mess_id', true), '')
            );
            """
        )
    )
    await db_session.commit()

    await db_session.execute(text("SET LOCAL ROLE messora_rls_tester;"))
    await set_rls_context(db_session, mess_id=UUID(reg_a["user"]["mess_id"]), bypass=False)

    visible_names = (await db_session.execute(text("SELECT full_name FROM mess_students"))).scalars().all()
    assert visible_names == ["Student Alpha"]

    # Attempting to update Mess B's student row under Mess A RLS context affects 0 rows
    upd = await db_session.execute(
        text("UPDATE mess_students SET full_name = 'Hacked' WHERE mobile_number = '9222222222'")
    )
    assert upd.rowcount == 0
    await db_session.rollback()

    # Cleanup RLS from test schema so later tests run cleanly
    await db_session.execute(text('DROP POLICY IF EXISTS "mess_students_tenant_isolation" ON "mess_students";'))
    await db_session.execute(text('ALTER TABLE "mess_students" NO FORCE ROW LEVEL SECURITY;'))
    await db_session.execute(text('ALTER TABLE "mess_students" DISABLE ROW LEVEL SECURITY;'))
    await db_session.commit()


@pytest.mark.asyncio
async def test_media_presign_validation_and_private_doc_access_control(client: AsyncClient, db_session: AsyncSession):
    admin = await create_super_admin(db_session)
    admin_tok = await login_token(client, admin.email, "Admin@1234")
    reg_a = await register_mess_via_api(
        client,
        owner_name="Media Owner A",
        owner_email="mediaa@messora.in",
        owner_mobile="9800004441",
        mess_name="Media Mess A",
        area="Shirpur",
    )
    reg_b = await register_mess_via_api(
        client,
        owner_name="Media Owner B",
        owner_email="mediab@messora.in",
        owner_mobile="9800004442",
        mess_name="Media Mess B",
        area="Shirpur",
    )
    for mid in (reg_a["user"]["mess_id"], reg_b["user"]["mess_id"]):
        await client.post(
            f"/api/v1/admin/messes/{mid}/approve",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"note": "Approved"},
        )
        await client.post(
            f"/api/v1/admin/messes/{mid}/plan",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"plan_tier": "PRO", "billing_cycle": "MONTHLY"},
        )

    tok_a = await login_token(client, "mediaa@messora.in", "Owner@1234")
    tok_b = await login_token(client, "mediab@messora.in", "Owner@1234")

    # Student signup
    stu_email_tok = await verify_email_otp(client, "mediastu@messora.in", "STUDENT_SIGNUP")
    stu = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "Media Student",
            "mobile_number": "9800004449",
            "email": "mediastu@messora.in",
            "email_verification_token": stu_email_tok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    assert stu.status_code == 201
    stu_tok = stu.json()["access_token"]

    # Reject disallowed MIME type
    bad_mime = await client.post(
        "/api/v1/media/presign-upload",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"scope": "PUBLIC", "mime_type": "text/html", "size_bytes": 100, "sha256_hex": "a" * 64},
    )
    assert bad_mime.status_code == 400

    # Reject oversized file (>5 MB)
    too_big = await client.post(
        "/api/v1/media/presign-upload",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"scope": "PUBLIC", "mime_type": "image/webp", "size_bytes": 6 * 1024 * 1024, "sha256_hex": "b" * 64},
    )
    assert too_big.status_code == 422

    # Private document access denied to student and Mess B owner, allowed for Mess A owner and Super Admin
    doc = MessDocument(
        mess_id=UUID(reg_a["user"]["mess_id"]),
        doc_type="FSSAI",
        file_name="fssai.pdf",
        file_url="private/test/fssai.pdf",
    )
    db_session.add(doc)
    await db_session.commit()
    await db_session.refresh(doc)

    assert (
        await client.get(f"/api/v1/media/private-doc/{doc.id}", headers={"Authorization": f"Bearer {stu_tok}"})
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/media/private-doc/{doc.id}", headers={"Authorization": f"Bearer {tok_b}"})
    ).status_code == 403
    ok_a = await client.get(f"/api/v1/media/private-doc/{doc.id}", headers={"Authorization": f"Bearer {tok_a}"})
    assert ok_a.status_code == 200
    assert ok_a.json()["expires_in_seconds"] == 90


@pytest.mark.asyncio
async def test_csv_export_formula_escaping_and_isolation(client: AsyncClient, db_session: AsyncSession):
    admin = await create_super_admin(db_session)
    admin_tok = await login_token(client, admin.email, "Admin@1234")
    reg_a = await register_mess_via_api(
        client,
        owner_name="CSV Owner A",
        owner_email="csva@messora.in",
        owner_mobile="9800005551",
        mess_name="CSV Mess A",
        area="Shirpur",
    )
    reg_b = await register_mess_via_api(
        client,
        owner_name="CSV Owner B",
        owner_email="csvb@messora.in",
        owner_mobile="9800005552",
        mess_name="CSV Mess B",
        area="Shirpur",
    )
    for mid in (reg_a["user"]["mess_id"], reg_b["user"]["mess_id"]):
        await client.post(
            f"/api/v1/admin/messes/{mid}/approve",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"note": "Approved"},
        )
        await client.post(
            f"/api/v1/admin/messes/{mid}/plan",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"plan_tier": "PRO", "billing_cycle": "MONTHLY"},
        )

    tok_a = await login_token(client, "csva@messora.in", "Owner@1234")
    tok_b = await login_token(client, "csvb@messora.in", "Owner@1234")

    # Insert formula injection attempt in Mess A and normal student in Mess B
    await client.post(
        "/api/v1/owner/students",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"full_name": "=CMD|' /C calc'!A0", "mobile_number": "9700005551", "plan_notes": "+HYPERLINK()"},
    )
    await client.post(
        "/api/v1/owner/students",
        headers={"Authorization": f"Bearer {tok_b}"},
        json={"full_name": "Only Mess B Student", "mobile_number": "9700005552"},
    )

    csv_a = await client.get("/api/v1/owner/export/students", headers={"Authorization": f"Bearer {tok_a}"})
    assert csv_a.status_code == 200
    assert "'=CMD|' /C calc'!A0" in csv_a.text
    assert "'+HYPERLINK()" in csv_a.text
    assert "Only Mess B Student" not in csv_a.text


@pytest.mark.asyncio
async def test_reconciliation_auth_and_webpush_410_cleanup_and_public_pii(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    settings = get_settings()

    # 1. Reconciliation rejects bad secret & succeeds with right secret
    bad = await client.post("/api/v1/internal/reconcile-payments", headers={"X-Cron-Secret": "wrong"})
    assert bad.status_code == 403

    good = await client.post(
        "/api/v1/internal/reconcile-payments",
        headers={"X-Cron-Secret": settings.INTERNAL_CRON_SECRET},
    )
    assert good.status_code == 200
    assert good.json()["mode"] == "mock"
    assert good.json()["reconciled"] == 0

    # 2. Web Push deletes 410 Gone subscription
    admin = await create_super_admin(db_session)
    sub = PushSubscription(
        user_id=admin.id,
        endpoint="https://fcm.googleapis.com/fcm/send/gone-endpoint",
        p256dh="test_p256dh",
        auth="test_auth",
    )
    db_session.add(sub)
    await db_session.commit()

    monkeypatch.setattr(settings, "VAPID_PUBLIC_KEY", "dummy-public-key")
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "dummy-private-key")
    monkeypatch.setattr(notif_service, "_send_single_webpush", lambda *args, **kwargs: 410)

    sent = await notif_service.dispatch_web_push_for_user(
        db_session,
        recipient_user_id=admin.id,
        title="Test",
        body="Body",
        action_url="/",
        event_type="TEST",
    )
    await db_session.commit()
    assert sent == 0
    remaining = (await db_session.scalars(select(PushSubscription).where(PushSubscription.user_id == admin.id))).all()
    assert len(remaining) == 0

    # 3. Public marketplace never leaks sensitive fields
    admin_tok = await login_token(client, admin.email, "Admin@1234")
    reg = await register_mess_via_api(
        client,
        owner_name="Public PII Check Owner",
        owner_email="piicheck@messora.in",
        owner_mobile="9800006666",
        mess_name="PII Safe Mess",
        area="Shirpur",
    )
    await client.post(
        f"/api/v1/admin/messes/{reg['user']['mess_id']}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Approved"},
    )
    mkt_list = await client.get("/api/v1/marketplace/messes")
    assert mkt_list.status_code == 200
    raw = json.dumps(mkt_list.json())
    assert "password_hash" not in raw
    assert "pass_secret" not in raw
    assert "piicheck@messora.in" not in raw
    assert "9800006666" not in raw
