from datetime import datetime, timedelta, timezone
import io
import uuid

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import normalize_async_database_url
from app.core.errors import AppError
from app.db.models import EmailOtpCode, Notification, Payment, User
from app.services.mess_helpers import today_ist
from app.services.storage_service import MAX_QR_UPLOAD_BYTES, save_upi_qr_image
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token
from tests.test_messora_phases_4_to_6 import register_student, setup_approved_mess_with_plan


def _make_png_bytes(width: int = 64, height: int = 64) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=(15, 61, 46))
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_cleanup_service_prunes_bloat_and_preserves_critical_records(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner_tok, mess_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="scale_cleanup_owner@messora.in",
        owner_mobile="9766000001",
        mess_name="Scale Cleanup Mess",
    )
    stu_tok = await register_student(client, "9766000002", "scale_cleanup_stu@messora.in")
    stu = await db_session.scalar(select(User).where(User.email == "scale_cleanup_stu@messora.in"))
    assert stu is not None

    now = datetime.now(timezone.utc)

    # 1. Expired OTP (> 1 day past expiry) vs fresh OTP
    expired_otp = EmailOtpCode(
        email="old@messora.in",
        purpose="STUDENT_SIGNUP",
        otp_hash="hash1",
        expires_at=now - timedelta(days=2),
        created_at=now - timedelta(days=2),
    )
    fresh_otp = EmailOtpCode(
        email="fresh@messora.in",
        purpose="STUDENT_SIGNUP",
        otp_hash="hash2",
        expires_at=now + timedelta(minutes=5),
        created_at=now,
    )
    db_session.add_all([expired_otp, fresh_otp])

    # 2. Old read notification (35d) vs recent read (5d) vs old UNREAD (45d)
    old_read_notif = Notification(
        recipient_user_id=stu.id,
        mess_id=uuid.UUID(mess_id),
        event_type="PAYMENT_CONFIRMED",
        title="Old Read",
        body="Should be deleted",
        read_at=now - timedelta(days=34),
        created_at=now - timedelta(days=35),
    )
    recent_read_notif = Notification(
        recipient_user_id=stu.id,
        mess_id=uuid.UUID(mess_id),
        event_type="PAYMENT_CONFIRMED",
        title="Recent Read",
        body="Should stay",
        read_at=now - timedelta(days=4),
        created_at=now - timedelta(days=5),
    )
    old_unread_notif = Notification(
        recipient_user_id=stu.id,
        mess_id=uuid.UUID(mess_id),
        event_type="SUBSCRIPTION_ACTIVATED",
        title="Old Unread",
        body="Unread must stay",
        read_at=None,
        created_at=now - timedelta(days=45),
    )
    db_session.add_all([old_read_notif, recent_read_notif, old_unread_notif])

    # 3. Stale UPI draft (9d) vs fresh draft (1d) vs PENDING_OWNER_APPROVAL (15d) vs APPROVED (20d)
    stale_draft = Payment(
        mess_id=uuid.UUID(mess_id),
        student_id=stu.id,
        target_type="INDIVIDUAL_MEAL",
        target_id=uuid.uuid4(),
        amount_paise=8000,
        method="UPI_DIRECT",
        status="PENDING_UPI_SUBMISSION",
        messora_txn_ref=f"MSR-STALE-{uuid.uuid4().hex[:6]}",
        created_at=now - timedelta(days=9),
    )
    fresh_draft = Payment(
        mess_id=uuid.UUID(mess_id),
        student_id=stu.id,
        target_type="INDIVIDUAL_MEAL",
        target_id=uuid.uuid4(),
        amount_paise=8000,
        method="UPI_DIRECT",
        status="PENDING_UPI_SUBMISSION",
        messora_txn_ref=f"MSR-FRESH-{uuid.uuid4().hex[:6]}",
        created_at=now - timedelta(days=1),
    )
    pending_owner_pay = Payment(
        mess_id=uuid.UUID(mess_id),
        student_id=stu.id,
        target_type="INDIVIDUAL_MEAL",
        target_id=uuid.uuid4(),
        amount_paise=8000,
        method="CASH",
        status="PENDING_OWNER_APPROVAL",
        messora_txn_ref=f"MSR-PEND-{uuid.uuid4().hex[:6]}",
        created_at=now - timedelta(days=15),
    )
    approved_pay = Payment(
        mess_id=uuid.UUID(mess_id),
        student_id=stu.id,
        target_type="INDIVIDUAL_MEAL",
        target_id=uuid.uuid4(),
        amount_paise=8000,
        method="UPI_DIRECT",
        status="APPROVED",
        messora_txn_ref=f"MSR-APPR-{uuid.uuid4().hex[:6]}",
        created_at=now - timedelta(days=20),
    )
    db_session.add_all([stale_draft, fresh_draft, pending_owner_pay, approved_pay])
    await db_session.commit()

    # Non-admin blocked from maintenance endpoint
    for tok in (owner_tok, stu_tok):
        denied = await client.post(
            "/api/v1/admin/maintenance/cleanup",
            headers={"Authorization": f"Bearer {tok}"},
        )
        assert denied.status_code == 403

    res = await client.post(
        "/api/v1/admin/maintenance/cleanup",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True
    assert body["deleted_expired_otps"] == 1
    assert body["deleted_old_read_notifications"] == 1
    assert body["deleted_stale_upi_drafts"] == 1

    # Confirm preserved rows
    assert await db_session.scalar(select(EmailOtpCode.id).where(EmailOtpCode.id == fresh_otp.id)) is not None
    assert await db_session.scalar(select(EmailOtpCode.id).where(EmailOtpCode.id == expired_otp.id)) is None

    assert await db_session.scalar(select(Notification.id).where(Notification.id == recent_read_notif.id)) is not None
    assert await db_session.scalar(select(Notification.id).where(Notification.id == old_unread_notif.id)) is not None
    assert await db_session.scalar(select(Notification.id).where(Notification.id == old_read_notif.id)) is None

    assert await db_session.scalar(select(Payment.id).where(Payment.id == fresh_draft.id)) is not None
    assert await db_session.scalar(select(Payment.id).where(Payment.id == pending_owner_pay.id)) is not None
    assert await db_session.scalar(select(Payment.id).where(Payment.id == approved_pay.id)) is not None
    assert await db_session.scalar(select(Payment.id).where(Payment.id == stale_draft.id)) is None


@pytest.mark.asyncio
async def test_pagination_max_limit_50_and_public_messes_cache(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner_tok, mess_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="scale_page_owner@messora.in",
        owner_mobile="9766111111",
        mess_name="Scale Page Mess",
    )
    stu_tok = await register_student(client, "9766111112", "scale_page_stu@messora.in")
    stu = await db_session.scalar(select(User).where(User.email == "scale_page_stu@messora.in"))
    assert stu is not None

    # Save private bank account number to confirm list endpoints NEVER leak it
    await client.patch(
        "/api/v1/owner/payment-details",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"upi_id": "scalepage@okicici", "bank_account_number": "998877665544"},
    )

    now = datetime.now(timezone.utc)
    for i in range(55):
        db_session.add(
            Notification(
                recipient_user_id=stu.id,
                mess_id=uuid.UUID(mess_id),
                event_type="SYSTEM_ALERT",
                title=f"Notice {i}",
                body=f"Notice body {i}",
                created_at=now - timedelta(minutes=i),
            )
        )
        db_session.add(
            Payment(
                mess_id=uuid.UUID(mess_id),
                student_id=stu.id,
                target_type="INDIVIDUAL_MEAL",
                target_id=uuid.uuid4(),
                amount_paise=8000,
                method="CASH",
                status="PENDING_OWNER_APPROVAL",
                messora_txn_ref=f"MSR-PAGE-{i}-{uuid.uuid4().hex[:6]}",
                owner_message=f"Student Tester has done the payment of ₹80",
                created_at=now - timedelta(minutes=i),
            )
        )
    await db_session.commit()

    # /notifications enforces max limit=50 & offset pagination
    notif_p1 = await client.get(
        "/api/v1/notifications?limit=100",
        headers={"Authorization": f"Bearer {stu_tok}"},
    )
    assert notif_p1.status_code == 200
    assert notif_p1.headers.get("x-limit") == "50"
    assert notif_p1.json()["limit"] == 50
    assert len(notif_p1.json()["notifications"]) == 50

    notif_p2 = await client.get(
        "/api/v1/notifications?limit=100&offset=50",
        headers={"Authorization": f"Bearer {stu_tok}"},
    )
    assert notif_p2.status_code == 200
    assert len(notif_p2.json()["notifications"]) == 5

    # /owner/payments/pending enforces max limit=50 & lean payload without bank_account_number
    pend_p1 = await client.get(
        "/api/v1/owner/payments/pending?limit=100",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert pend_p1.status_code == 200
    assert pend_p1.headers.get("x-limit") == "50"
    assert len(pend_p1.json()) == 50
    assert "998877665544" not in pend_p1.text

    pend_p2 = await client.get(
        "/api/v1/owner/payments/pending?limit=100&offset=50",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert pend_p2.status_code == 200
    assert len(pend_p2.json()) == 5

    # /messes enforces max limit=50, sets Cache-Control, and invalidates on new mess approval
    mess_res = await client.get("/api/v1/messes?limit=100")
    assert mess_res.status_code == 200
    assert mess_res.headers.get("x-limit") == "50"
    assert "max-age=60" in mess_res.headers.get("cache-control", "")
    assert "998877665544" not in mess_res.text
    initial_names = {m["name"] for m in mess_res.json()}
    assert "Scale Page Mess" in initial_names

    # Approve a second mess and verify cache was invalidated immediately
    await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="scale_page_owner2@messora.in",
        owner_mobile="9766222222",
        mess_name="Scale Page Mess Two",
    )
    mess_res_after = await client.get("/api/v1/messes?limit=50")
    assert mess_res_after.status_code == 200
    after_names = {m["name"] for m in mess_res_after.json()}
    assert "Scale Page Mess Two" in after_names


@pytest.mark.asyncio
async def test_storage_service_rejects_invalid_and_oversized_qr_and_neon_pooler_url(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner_tok, mess_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="scale_qr_owner@messora.in",
        owner_mobile="9766333333",
        mess_name="Scale QR Mess",
    )

    # Non-image content rejected
    with pytest.raises(AppError) as exc_bad_mime:
        save_upi_qr_image(mess_id=uuid.UUID(mess_id), content=b"plain-text", mime_type="text/plain")
    assert exc_bad_mime.value.code == "INVALID_FILE_TYPE"

    # Magic-byte mismatch rejected
    with pytest.raises(AppError) as exc_magic:
        save_upi_qr_image(mess_id=uuid.UUID(mess_id), content=b"not-a-real-png", mime_type="image/png")
    assert exc_magic.value.code == "INVALID_FILE_CONTENT"

    # Oversized (> 2 MB) rejected cleanly
    oversized = b"\x89PNG\r\n\x1a\n" + (b"0" * (MAX_QR_UPLOAD_BYTES + 1024))
    over_res = await client.post(
        "/api/v1/owner/payment-qr",
        headers={"Authorization": f"Bearer {owner_tok}"},
        files={"file": ("huge_qr.png", oversized, "image/png")},
    )
    assert over_res.status_code == 413
    assert over_res.json()["error"]["code"] == "FILE_TOO_LARGE"

    # Valid PNG stored externally with only short URL in DB (never data:image/ or raw blob)
    ok_res = await client.post(
        "/api/v1/owner/payment-qr",
        headers={"Authorization": f"Bearer {owner_tok}"},
        files={"file": ("crisp_qr.png", _make_png_bytes(), "image/png")},
    )
    assert ok_res.status_code == 200
    qr_url = ok_res.json()["upi_qr_url"]
    assert qr_url.startswith("/uploads/")
    assert "data:image" not in qr_url
    assert len(qr_url) < 500

    # Neon -pooler URL disables asyncpg statement cache & preserves SSL
    pooled_url, pooled_args = normalize_async_database_url(
        "postgresql://user:pass@ep-cool-leaf-123456-pooler.ap-southeast-1.aws.neon.tech/messora?sslmode=require"
    )
    assert pooled_url.startswith("postgresql+asyncpg://")
    assert pooled_args.get("ssl") == "require"
    assert pooled_args.get("statement_cache_size") == 0
