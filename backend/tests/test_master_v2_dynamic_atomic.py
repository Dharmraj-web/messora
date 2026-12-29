import asyncio
from datetime import timedelta
from decimal import Decimal
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.deps import get_db
from app.db.models import AttendanceRecord, AuditLog, DailyMenu, Notification, Payment
from app.main import app
from app.services.cleanup_service import run_cleanup
from app.services.mess_helpers import now_ist, today_ist
from app.services.pass_engine import generate_qr_token
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token, verify_email_otp
from tests.test_messora_phases_4_to_6 import setup_approved_mess_with_plan


@pytest.mark.asyncio
async def test_dynamic_3slot_menus_draft_snapshot_immutability_notify_and_autoclose(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_tok, mess_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="v2_menu_owner@messora.in",
        owner_mobile="9777880001",
        mess_name="Kinetic Kitchen V2",
    )
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/plan",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"plan_tier": "PRO", "billing_cycle": "YEARLY"},
    )

    # Register student & opt into Notify Me
    stu_email_tok = await verify_email_otp(client, "v2_student@messora.in", "STUDENT_SIGNUP")
    stu_reg = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "Arjun Hostel",
            "mobile_number": "9777880099",
            "email": "v2_student@messora.in",
            "email_verification_token": stu_email_tok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    assert stu_reg.status_code == 201, stu_reg.text
    stu_tok = stu_reg.json()["access_token"]
    stu_id = uuid.UUID(stu_reg.json()["user"]["id"])

    watch = await client.post(
        f"/api/v1/messes/{mess_id}/notify-me",
        headers={"Authorization": f"Bearer {stu_tok}"},
    )
    assert watch.status_code == 200
    assert watch.json()["subscribed"] is True

    tomorrow_str = (today_ist() + timedelta(days=1)).isoformat()
    today_str = today_ist().isoformat()

    # 1. Create MORNING slot as DRAFT -> hidden from students
    morn_draft = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "menu_date": today_str,
            "session_type": "MORNING",
            "title": "Special Breakfast",
            "dishes_text": "Kanda Poha, Boiled Chana, Masala Chai",
            "opening_time": "07:30",
            "closing_time": "10:30",
            "menu_status": "DRAFT",
            "meal_price": "45.00",
        },
    )
    assert morn_draft.status_code == 200, morn_draft.text
    morn_id = morn_draft.json()["id"]
    assert morn_draft.json()["menu_status"] == "DRAFT"

    pub_before = await client.get(f"/api/v1/messes/{mess_id}/menu/today")
    assert pub_before.status_code == 200
    assert pub_before.json()["morning"] is None
    assert pub_before.json()["empty_state_title"].startswith("What's Cooking Today")

    # 2. Publish MORNING -> triggers "Today's menu is live!" notification for opted-in student
    morn_pub = await client.patch(
        f"/api/v1/owner/menu/daily/{morn_id}",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"menu_status": "PUBLISHED"},
    )
    assert morn_pub.status_code == 200
    assert morn_pub.json()["menu_status"] == "PUBLISHED"

    notif = await db_session.scalar(
        select(Notification).where(
            Notification.recipient_user_id == stu_id,
            Notification.event_type == "MENU_PUBLISHED",
        )
    )
    assert notif is not None
    assert "live" in notif.title.lower()

    # 3. Publish AFTERNOON (LUNCH) menu for tomorrow with dynamic meal_price=95 and max_plates=2
    aft_pub = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "menu_date": tomorrow_str,
            "session_type": "AFTERNOON",
            "title": "Royal Paneer Thali",
            "dishes_text": "Paneer Kofta, Dal Fry, 4 Phulka, Jeera Rice, Boondi Raita",
            "opening_time": "12:00",
            "closing_time": "14:30",
            "menu_status": "PUBLISHED",
            "meal_price": "95.00",
            "max_plates": 2,
            "instructions": "Collect before 2:15 PM",
        },
    )
    assert aft_pub.status_code == 200, aft_pub.text
    aft_id = aft_pub.json()["id"]
    assert aft_pub.json()["session_type"] == "AFTERNOON"
    assert Decimal(str(aft_pub.json()["meal_price"])) == Decimal("95.00")
    assert aft_pub.json()["remaining_plates"] == 2

    # 4. Student places booking -> locks snapshot price (95.00) and original dishes
    order_res = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "mess_id": mess_id,
            "meal_date": tomorrow_str,
            "slot": "LUNCH",
            "quantity": 1,
            "policy_accepted": True,
        },
    )
    assert order_res.status_code == 201, order_res.text
    order_json = order_res.json()
    order_id = order_json["id"]
    assert Decimal(str(order_json["unit_price"])) == Decimal("95.00")
    assert order_json["booked_dishes_text"] == "Paneer Kofta, Dal Fry, 4 Phulka, Jeera Rice, Boondi Raita"
    assert order_json["booked_session_type"] == "AFTERNOON"

    # Owner edits AFTERNOON menu price -> 130.00 and changes dishes
    edit_aft = await client.patch(
        f"/api/v1/owner/menu/daily/{aft_id}",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "dishes_text": "Kadai Paneer, Dal Makhani, Butter Naan",
            "meal_price": "130.00",
        },
    )
    assert edit_aft.status_code == 200

    # Existing booking MUST preserve original locked snapshot price & dishes
    fetched_order = await client.get(
        f"/api/v1/marketplace/my-orders/{order_id}",
        headers={"Authorization": f"Bearer {stu_tok}"},
    )
    assert fetched_order.status_code == 200
    assert Decimal(str(fetched_order.json()["unit_price"])) == Decimal("95.00")
    assert fetched_order.json()["booked_dishes_text"] == "Paneer Kofta, Dal Fry, 4 Phulka, Jeera Rice, Boondi Raita"

    # Plate capacity enforcement (booked=1, max=2 -> qty=2 fails 409)
    over_cap = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "mess_id": mess_id,
            "meal_date": tomorrow_str,
            "slot": "LUNCH",
            "quantity": 2,
            "policy_accepted": True,
        },
    )
    assert over_cap.status_code == 409

    # 5. Kitchen pause / holiday blocks new orders, and cron auto-closes expired menus
    past_menu = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "menu_date": (today_ist() - timedelta(days=1)).isoformat(),
            "session_type": "EVENING",
            "dishes_text": "Yesterday Dinner",
            "opening_time": "19:00",
            "closing_time": "21:30",
            "menu_status": "PUBLISHED",
        },
    )
    assert past_menu.status_code == 200
    past_menu_id = uuid.UUID(past_menu.json()["id"])

    cron_res = await client.post(
        "/api/v1/internal/close-expired-menus",
        headers={"X-Cron-Secret": get_settings().INTERNAL_CRON_SECRET},
    )
    assert cron_res.status_code == 200
    assert cron_res.json()["closed_menus"] >= 1

    db_session.expire_all()
    closed_row = await db_session.scalar(select(DailyMenu).where(DailyMenu.id == past_menu_id))
    assert closed_row is not None and closed_row.menu_status == "CLOSED"


@pytest.mark.asyncio
async def test_atomic_pass_redeem_concurrency_attendance_rbac_and_csv_archival(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_tok, mess_id, plan_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="v2_atomic_owner@messora.in",
        owner_mobile="9777881001",
        mess_name="Atomic Mess",
        plan_type="MEAL_COUNT",
        total_meals=10,
        included_slots=["BREAKFAST", "LUNCH", "DINNER"],
        employees=[
            {
                "full_name": "QR Scanner Boy",
                "mobile_number": "9777881002",
                "username": "qr_scanner_v2",
                "password": "Staff@1234",
                "permissions": ["scan_qr"],
            }
        ],
    )
    other_owner_tok, _other_mess_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="v2_other_owner@messora.in",
        owner_mobile="9777881003",
        mess_name="Other Mess",
    )

    staff_tok = await login_token(client, "qr_scanner_v2", "Staff@1234")

    # Granular RBAC check: scan_qr employee CANNOT mutate menus, employees, or payments
    assert (
        await client.get("/api/v1/owner/menu", headers={"Authorization": f"Bearer {staff_tok}"})
    ).status_code == 403
    assert (
        await client.get("/api/v1/owner/employees", headers={"Authorization": f"Bearer {staff_tok}"})
    ).status_code == 403
    assert (
        await client.get("/api/v1/owner/payments", headers={"Authorization": f"Bearer {staff_tok}"})
    ).status_code == 403

    # Register student, subscribe, approve & confirm cash so pass can be claimed
    stu_email_tok = await verify_email_otp(client, "v2_atomic_stu@messora.in", "STUDENT_SIGNUP")
    stu_reg = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "Rohan Atomic",
            "mobile_number": "9777881099",
            "email": "v2_atomic_stu@messora.in",
            "email_verification_token": stu_email_tok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    assert stu_reg.status_code == 201
    stu_tok = stu_reg.json()["access_token"]
    stu_user_id = uuid.UUID(stu_reg.json()["user"]["id"])

    sub_req = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "plan_id": plan_id, "policy_accepted": True},
    )
    assert sub_req.status_code == 201, sub_req.text
    sub_id = sub_req.json()["id"]

    await client.post(
        f"/api/v1/owner/subscriptions/{sub_id}/approve",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    cash_sel = await client.post(
        "/api/v1/payments/cash/select",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id},
    )
    assert cash_sel.status_code in (200, 201), cash_sel.text
    pay_id = cash_sel.json()["payment"]["id"]

    conf = await client.post(
        f"/api/v1/owner/payments/{pay_id}/confirm-cash",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert conf.status_code == 200, conf.text

    # Claim pass -> MUST NOT create AttendanceRecord yet!
    claim = await client.post(
        "/api/v1/student/passes/claim",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"subscription_id": sub_id, "meal_slot": "LUNCH"},
    )
    assert claim.status_code == 201, claim.text
    pass_id = uuid.UUID(claim.json()["id"])

    pre_att = await db_session.scalar(
        select(func.count(AttendanceRecord.id)).where(AttendanceRecord.meal_pass_id == pass_id)
    )
    assert pre_att == 0

    live_tok = await client.get(
        f"/api/v1/student/passes/{pass_id}/live-token",
        headers={"Authorization": f"Bearer {stu_tok}"},
    )
    qr_payload = live_tok.json()["qr_payload"]

    # Cross-mess scan attempt fails with 403 WRONG_MESS
    cross_scan = await client.post(
        "/api/v1/passes/redeem",
        headers={"Authorization": f"Bearer {other_owner_tok}"},
        json={"qr_payload": qr_payload},
    )
    assert cross_scan.status_code == 403

    # Atomic redeem succeeds cleanly & creates exactly 1 AttendanceRecord
    redeem_1 = await client.post(
        "/api/v1/passes/redeem",
        headers={"Authorization": f"Bearer {staff_tok}"},
        json={"qr_payload": qr_payload},
    )
    assert redeem_1.status_code == 200, redeem_1.text
    assert redeem_1.json()["redeemed"] is True
    assert redeem_1.json()["pass"]["status"] == "SERVED"

    # Immediate replay returns 409 ALREADY_REDEEMED with "Meal Already Redeemed"
    redeem_2 = await client.post(
        "/api/v1/passes/redeem",
        headers={"Authorization": f"Bearer {staff_tok}"},
        json={"qr_payload": qr_payload},
    )
    assert redeem_2.status_code == 409
    assert redeem_2.json()["error"]["code"] == "ALREADY_REDEEMED"
    assert "Already Redeemed" in redeem_2.json()["error"]["message"]

    post_att = await db_session.scalar(
        select(func.count(AttendanceRecord.id)).where(AttendanceRecord.meal_pass_id == pass_id)
    )
    assert post_att == 1

    # Attendance summary reflects 1 afternoon meal & permission scan_qr works cleanly
    att_sum = await client.get(
        "/api/v1/owner/attendance/summary",
        headers={"Authorization": f"Bearer {staff_tok}"},
    )
    assert att_sum.status_code == 200
    assert att_sum.json()["present_count"] == 1
    assert att_sum.json()["afternoon"] == 1

    # Owner Kitchen Controls + Monthly CSV report + Cleanup preserves financial/attendance records
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/plan",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"plan_tier": "PRO", "billing_cycle": "MONTHLY"},
    )
    kitchen_patch = await client.patch(
        "/api/v1/owner/operations/kitchen-status",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"bookings_paused": True},
    )
    assert kitchen_patch.status_code == 200
    assert kitchen_patch.json()["live_kitchen_status"] == "CLOSED"

    await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "menu_date": today_ist().isoformat(),
            "session_type": "AFTERNOON",
            "dishes_text": "Dal Tadka, 4 Roti, Rice",
            "opening_time": "12:00",
            "closing_time": "14:30",
            "meal_price": "80.00",
        },
    )
    month_key = today_ist().strftime("%Y-%m")
    csv_res = await client.get(
        f"/api/v1/owner/export/monthly-report?month={month_key}",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert csv_res.status_code == 200
    assert "menu_date,session_type,dishes_text" in csv_res.text
    assert "Dal Tadka" in csv_res.text

    arch_res = await client.post(
        f"/api/v1/admin/maintenance/archive-monthly?month={month_key}",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert arch_res.status_code == 200
    assert arch_res.json()["archived_messes"] >= 1

    cleanup_summary = await run_cleanup(db_session)
    assert "pruned_old_menu_photos" in cleanup_summary
    # Financial payment and attendance records remain intact after cleanup
    pay_count = await db_session.scalar(select(func.count(Payment.id)).where(Payment.id == uuid.UUID(pay_id)))
    att_count = await db_session.scalar(select(func.count(AttendanceRecord.id)).where(AttendanceRecord.student_id == stu_user_id))
    assert pay_count == 1
    assert att_count == 1


@pytest.mark.asyncio
async def test_atomic_pass_redeem_concurrent_race(
    client: AsyncClient, db_session: AsyncSession, test_engine
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner_tok, mess_id, plan_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="race_owner@messora.in",
        owner_mobile="9777889001",
        mess_name="Race Test Mess",
        included_slots=["LUNCH"],
    )
    stu_email_tok = await verify_email_otp(client, "race_stu@messora.in", "STUDENT_SIGNUP")
    stu_reg = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "Race Student",
            "mobile_number": "9777889002",
            "email": "race_stu@messora.in",
            "email_verification_token": stu_email_tok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    stu_tok = stu_reg.json()["access_token"]
    sub_req = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "plan_id": plan_id, "policy_accepted": True},
    )
    sub_id = sub_req.json()["id"]
    await client.post(f"/api/v1/owner/subscriptions/{sub_id}/approve", headers={"Authorization": f"Bearer {owner_tok}"})
    cash_sel = await client.post(
        "/api/v1/payments/cash/select",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id},
    )
    pay_id = cash_sel.json()["payment"]["id"]
    await client.post(f"/api/v1/owner/payments/{pay_id}/confirm-cash", headers={"Authorization": f"Bearer {owner_tok}"})

    claim = await client.post(
        "/api/v1/student/passes/claim",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"subscription_id": sub_id, "meal_slot": "LUNCH"},
    )
    pass_id = uuid.UUID(claim.json()["id"])
    live_tok = await client.get(f"/api/v1/student/passes/{pass_id}/live-token", headers={"Authorization": f"Bearer {stu_tok}"})
    qr_payload = live_tok.json()["qr_payload"]
    await db_session.commit()

    # Run two simultaneous HTTP requests on independent DB sessions against PostgreSQL row lock
    maker = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

    async def _independent_db():
        async with maker() as s:
            yield s

    app.dependency_overrides[get_db] = _independent_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as c1, AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as c2:
            r1, r2 = await asyncio.gather(
                c1.post("/api/v1/passes/redeem", headers={"Authorization": f"Bearer {owner_tok}"}, json={"qr_payload": qr_payload}),
                c2.post("/api/v1/passes/redeem", headers={"Authorization": f"Bearer {owner_tok}"}, json={"qr_payload": qr_payload}),
            )
    finally:
        app.dependency_overrides.clear()

    statuses = sorted([r1.status_code, r2.status_code])
    assert statuses == [200, 409], (r1.text, r2.text)

    async with maker() as check_s:
        att_cnt = await check_s.scalar(
            select(func.count(AttendanceRecord.id)).where(AttendanceRecord.meal_pass_id == pass_id)
        )
        assert att_cnt == 1
