from datetime import datetime, timedelta, timezone
import io
import uuid

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Mess
from app.services.mess_helpers import today_ist
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token, register_mess_via_api, verify_email_otp
from tests.test_messora_phases_4_to_6 import register_student, setup_approved_mess_with_plan


def _make_png_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=(21, 128, 61))
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_free_vs_pro_gates_upgrade_flow_and_expiration_fallback(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    # Register & approve a fresh mess -> starts on FREE
    owner_tok, mess_id, _plan1_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="pro_gate_owner@messora.in",
        owner_mobile="9777990001",
        mess_name="Pro Gate Mess",
    )

    plan_res = await client.get("/api/v1/owner/plan", headers={"Authorization": f"Bearer {owner_tok}"})
    assert plan_res.status_code == 200
    pj = plan_res.json()
    assert pj["plan_tier"] == "FREE"
    assert pj["is_pro_active"] is False
    assert pj["pricing"]["monthly_inr"] == 399
    assert pj["pricing"]["monthly_list_inr"] == 600
    assert pj["pricing"]["yearly_inr"] == 4449
    assert pj["pricing"]["yearly_list_inr"] == 7200

    # 1. Free Subscription Plans limit (max 2)
    p2 = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "name": "Breakfast Plan",
            "plan_type": "CALENDAR",
            "duration_days": 30,
            "included_slots": ["BREAKFAST"],
            "price": 1200,
        },
    )
    assert p2.status_code == 201
    p3 = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "name": "Third Extra Plan",
            "plan_type": "CALENDAR",
            "duration_days": 30,
            "included_slots": ["DINNER"],
            "price": 1500,
        },
    )
    assert p3.status_code == 403
    assert p3.json()["code"] == "UPGRADE_REQUIRED"
    assert p3.json()["feature"] == "unlimited_plans"

    # 2. Free Employees limit (max 1) + audit-logs gated
    emp1 = await client.post(
        "/api/v1/owner/employees",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "full_name": "Staff One",
            "mobile_number": "9777990011",
            "username": "pg_staff_one",
            "password": "Password@1",
            "permissions": ["MANAGE_MEAL_PASSES"],
        },
    )
    assert emp1.status_code == 201
    emp2 = await client.post(
        "/api/v1/owner/employees",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "full_name": "Staff Two",
            "mobile_number": "9777990012",
            "username": "pg_staff_two",
            "password": "Password@1",
            "permissions": ["MANAGE_MENU"],
        },
    )
    assert emp2.status_code == 403
    assert emp2.json()["code"] == "UPGRADE_REQUIRED"
    assert emp2.json()["feature"] == "team_employees"

    emp_logs = await client.get("/api/v1/owner/employees/audit-logs", headers={"Authorization": f"Bearer {owner_tok}"})
    assert emp_logs.status_code == 403
    assert emp_logs.json()["feature"] == "team_employees"

    # 3. Daily menu: text+timings allowed on Free, photo upload blocked
    text_menu = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "menu_date": today_ist().isoformat(),
            "session_type": "MORNING",
            "dishes_text": "Poha & Chai",
            "opening_time": "08:00",
            "closing_time": "10:00",
        },
    )
    assert text_menu.status_code == 200

    photo_menu = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_tok}"},
        data={
            "menu_date": today_ist().isoformat(),
            "session_type": "AFTERNOON",
            "dishes_text": "Dal & Roti",
            "opening_time": "12:00",
            "closing_time": "14:00",
        },
        files={"photo": ("thali.png", _make_png_bytes(), "image/png")},
    )
    assert photo_menu.status_code == 403
    assert photo_menu.json()["feature"] == "daily_menu_photos"

    # 4. Kitchen Controls: is_open & is_sold_out_today allowed, holiday_mode & bookings_paused gated
    k_ok = await client.patch(
        "/api/v1/owner/operations/kitchen-status",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"is_sold_out_today": True},
    )
    assert k_ok.status_code == 200
    k_pro = await client.patch(
        "/api/v1/owner/operations/kitchen-status",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"holiday_mode": True},
    )
    assert k_pro.status_code == 403
    assert k_pro.json()["feature"] == "kitchen_pro_controls"

    # 5. Attendance today works, historical date blocked; CSV reports & Chapati analytics blocked; Bulk approve blocked
    att_today = await client.get("/api/v1/owner/attendance/summary", headers={"Authorization": f"Bearer {owner_tok}"})
    assert att_today.status_code == 200

    yesterday = (today_ist() - timedelta(days=1)).isoformat()
    att_hist = await client.get(
        f"/api/v1/owner/attendance/summary?meal_date={yesterday}",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert att_hist.status_code == 403
    assert att_hist.json()["feature"] == "attendance_history_export"

    csv_r = await client.get("/api/v1/owner/export/monthly-report", headers={"Authorization": f"Bearer {owner_tok}"})
    assert csv_r.status_code == 403
    assert csv_r.json()["feature"] == "csv_reports"

    chap_r = await client.get("/api/v1/owner/analytics/chapati", headers={"Authorization": f"Bearer {owner_tok}"})
    assert chap_r.status_code == 403
    assert chap_r.json()["feature"] == "pro_analytics"

    bulk_r = await client.post(
        "/api/v1/owner/payments/bulk-approve",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"payment_ids": [str(uuid.uuid4())]},
    )
    assert bulk_r.status_code == 403
    assert bulk_r.json()["feature"] == "bulk_payment_approval"

    # 6. Student capacity cap: 50 allowed, 51st rejected with 403 UPGRADE_REQUIRED
    for idx in range(50):
        s_add = await client.post(
            "/api/v1/owner/students",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={
                "full_name": f"Cap Student {idx}",
                "mobile_number": f"966600{idx:04d}",
            },
        )
        assert s_add.status_code == 201, s_add.text

    s_51 = await client.post(
        "/api/v1/owner/students",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"full_name": "Cap Student 51", "mobile_number": "9666009999"},
    )
    assert s_51.status_code == 403
    assert s_51.json()["code"] == "UPGRADE_REQUIRED"
    assert s_51.json()["feature"] == "unlimited_students"

    # 7. Non-admin cannot self-activate via /admin/messes/{id}/plan
    stu_tok = await register_student(client, "9777990088", "pro_stu@student.in")
    assert (
        await client.post(
            f"/api/v1/admin/messes/{mess_id}/plan",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={"plan_tier": "PRO", "billing_cycle": "YEARLY"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/admin/messes/{mess_id}/plan",
            headers={"Authorization": f"Bearer {stu_tok}"},
            json={"plan_tier": "PRO", "billing_cycle": "YEARLY"},
        )
    ).status_code == 403

    # 8. Owner submits Yearly upgrade request -> quoted_amount_inr strictly 4449 server-side
    up_req = await client.post(
        "/api/v1/owner/plan/request-upgrade",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"billing_cycle": "YEARLY", "payment_reference": "UTR-PRO-4449", "owner_note": "Yearly launch lock"},
    )
    assert up_req.status_code == 201
    req_id = up_req.json()["id"]
    assert up_req.json()["quoted_amount_inr"] == 4449

    req_list = await client.get("/api/v1/admin/plan-requests", headers={"Authorization": f"Bearer {admin_tok}"})
    assert req_list.status_code == 200
    assert any(r["id"] == req_id and r["status"] == "PENDING" for r in req_list.json())

    # Super Admin approves & activates PRO
    act_res = await client.post(
        f"/api/v1/admin/messes/{mess_id}/plan",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"plan_tier": "PRO", "billing_cycle": "YEARLY", "request_id": req_id, "request_action": "APPROVE"},
    )
    assert act_res.status_code == 200
    assert act_res.json()["plan_tier"] == "PRO"
    assert act_res.json()["is_pro_active"] is True

    # 9. Verify Pro unlocks previously gated features + marketplace is_pro badge
    assert (
        await client.post(
            "/api/v1/owner/plans",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={
                "name": "Third Pro Plan",
                "plan_type": "CALENDAR",
                "duration_days": 30,
                "included_slots": ["DINNER"],
                "price": 1500,
            },
        )
    ).status_code == 201
    assert (
        await client.post(
            "/api/v1/owner/employees",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={
                "full_name": "Staff Two",
                "mobile_number": "9777990012",
                "username": "pg_staff_two",
                "password": "Password@1",
                "permissions": ["MANAGE_MENU"],
            },
        )
    ).status_code == 201
    assert (
        await client.post(
            "/api/v1/owner/students",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={"full_name": "Cap Student 51", "mobile_number": "9666009999"},
        )
    ).status_code == 201
    assert (
        await client.patch(
            "/api/v1/owner/operations/kitchen-status",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={"holiday_mode": True},
        )
    ).status_code == 200
    assert (
        await client.get("/api/v1/owner/export/monthly-report", headers={"Authorization": f"Bearer {owner_tok}"})
    ).status_code == 200
    assert (
        await client.get("/api/v1/owner/analytics/chapati", headers={"Authorization": f"Bearer {owner_tok}"})
    ).status_code == 200

    mkt = await client.get("/api/v1/marketplace/messes?q=Pro%20Gate")
    assert mkt.status_code == 200
    assert any(m["id"] == mess_id and m["is_pro"] is True and m["plan_tier"] == "PRO" for m in mkt.json())

    # 10. Simulate Pro expiration -> automatically reverts to FREE and gates again
    mess_row = await db_session.scalar(select(Mess).where(Mess.id == uuid.UUID(mess_id)))
    assert mess_row is not None
    mess_row.plan_expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    await db_session.commit()

    expired_check = await client.get("/api/v1/owner/analytics/chapati", headers={"Authorization": f"Bearer {owner_tok}"})
    assert expired_check.status_code == 403
    assert expired_check.json()["code"] == "UPGRADE_REQUIRED"
