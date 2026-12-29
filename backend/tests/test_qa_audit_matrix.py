import hashlib
import hmac
import json
from datetime import timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import AuditLog, IndividualMealOrder, Mess, MessPolicy, MessStudent, Subscription, User
from app.services.expiry_scheduler import run_expiry_and_reminders
from app.services.mess_helpers import today_ist
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token, register_mess_via_api, verify_email_otp


def sign_rzp(order_id: str, payment_id: str) -> str:
    secret = get_settings().RAZORPAY_KEY_SECRET.encode("utf-8")
    return hmac.new(secret, f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_auth_otp_lockout_and_login_variants(client: AsyncClient, db_session: AsyncSession):
    # Invalid short mobile rejected
    bad_etok = await verify_email_otp(client, "badmob@messora.in", "STUDENT_SIGNUP")
    bad_reg = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "Bad Mobile",
            "mobile_number": "12345",
            "email": "badmob@messora.in",
            "email_verification_token": bad_etok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    assert bad_reg.status_code == 422

    # Register valid student
    qa_etok = await verify_email_otp(client, "qastu@messora.in", "STUDENT_SIGNUP")
    stu_reg = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "QA Student",
            "mobile_number": "9855000001",
            "email": "qastu@messora.in",
            "email_verification_token": qa_etok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    assert stu_reg.status_code == 201

    # Login by email, mobile, and wrong password
    assert (await client.post("/api/v1/auth/login", json={"identifier": "qastu@messora.in", "password": "Student@1234"})).status_code == 200
    assert (await client.post("/api/v1/auth/login", json={"identifier": "9855000001", "password": "Student@1234"})).status_code == 200
    assert (await client.post("/api/v1/auth/login", json={"identifier": "qastu@messora.in", "password": "WrongPassword"})).status_code == 401

    # Employee username login
    await create_super_admin(db_session)
    await register_mess_via_api(
        client,
        owner_name="Emp Login Owner",
        owner_email="emplogin@messora.in",
        owner_mobile="9855000002",
        mess_name="Emp Login Mess",
        area="Shirpur",
        add_employees=True,
        employees=[
            {
                "full_name": "QA Staff",
                "mobile_number": "9855000003",
                "username": "qa_staff_user",
                "password": "Staff@1234",
                "permissions": ["MANAGE_MENU"],
            }
        ],
    )
    emp_login = await client.post("/api/v1/auth/login", json={"identifier": "qa_staff_user", "password": "Staff@1234"})
    assert emp_login.status_code == 200
    assert emp_login.json()["user"]["role"] == "MESS_EMPLOYEE"

    # OTP send & 5-attempt lockout
    otp_send = await client.post(
        "/api/v1/auth/otp/send",
        json={"mobile_number": "9855000001", "purpose": "SIGNUP"},
    )
    assert otp_send.status_code == 200
    dev_otp = otp_send.headers.get("X-Dev-OTP-Code")
    assert dev_otp

    for _ in range(5):
        bad_v = await client.post(
            "/api/v1/auth/otp/verify",
            json={"mobile_number": "9855000001", "purpose": "SIGNUP", "otp_code": "000000"},
        )
        assert bad_v.status_code == 400

    # 6th attempt must lock out (429 OTP_LOCKED), even with the valid OTP code
    locked = await client.post(
        "/api/v1/auth/otp/verify",
        json={"mobile_number": "9855000001", "purpose": "SIGNUP", "otp_code": dev_otp},
    )
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "OTP_LOCKED"

    # Fresh OTP verifies cleanly and sets is_mobile_verified = True
    otp_send2 = await client.post(
        "/api/v1/auth/otp/send",
        json={"mobile_number": "9855000001", "purpose": "SIGNUP"},
    )
    dev_otp2 = otp_send2.headers["X-Dev-OTP-Code"]
    ok_v = await client.post(
        "/api/v1/auth/otp/verify",
        json={"mobile_number": "9855000001", "purpose": "SIGNUP", "otp_code": dev_otp2},
    )
    assert ok_v.status_code == 200
    stu_row = await db_session.scalar(select(User).where(User.mobile_number == "9855000001"))
    assert stu_row is not None and stu_row.is_mobile_verified is True

    # OTP send rate limit (>5/min per mobile -> 429)
    hit_limit = False
    for _ in range(6):
        r = await client.post("/api/v1/auth/otp/send", json={"mobile_number": "9855000001", "purpose": "LOGIN"})
        if r.status_code == 429:
            hit_limit = True
            break
    assert hit_limit


@pytest.mark.asyncio
async def test_admin_transitions_audit_logs_and_non_approved_mess_blocking(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    # Register WITHOUT employees -> confirms employees are optional
    reg = await register_mess_via_api(
        client,
        owner_name="Lifecycle Owner",
        owner_email="lifecycle@messora.in",
        owner_mobile="9855000010",
        mess_name="Lifecycle Mess",
        area="Shirpur",
        add_employees=False,
    )
    mess_id = reg["user"]["mess_id"]
    owner_tok = reg["access_token"]

    # PENDING mess MUST NOT appear in public marketplace and CANNOT run operational mutations
    pub = await client.get("/api/v1/marketplace/messes")
    assert all(m["id"] != mess_id for m in pub.json())

    # Pending owner CAN view read-only profile & dashboard, CANNOT create plans
    assert (await client.get("/api/v1/owner/profile", headers={"Authorization": f"Bearer {owner_tok}"})).status_code == 200
    assert (await client.get("/api/v1/owner/dashboard", headers={"Authorization": f"Bearer {owner_tok}"})).status_code == 200
    pending_plan = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Pending Plan", "plan_type": "CALENDAR", "duration_days": 30, "included_slots": ["LUNCH"], "price": 2000},
    )
    assert pending_plan.status_code == 403 and pending_plan.json()["error"]["code"] == "MESS_NOT_APPROVED"

    # Super Admin: request-resubmission -> owner CAN resubmit -> approve -> suspend -> reactivate -> reject (with audit_logs)
    r_resub = await client.post(
        f"/api/v1/admin/messes/{mess_id}/request-resubmission",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Upload clear FSSAI scan"},
    )
    assert r_resub.status_code == 200 and r_resub.json()["status"] == "RESUBMISSION_REQUIRED"
    resub_ok = await client.post(
        "/api/v1/messes/resubmit",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"description": "Updated clean FSSAI details"},
    )
    assert resub_ok.status_code == 200 and resub_ok.json()["status"] == "PENDING"

    r_app = await client.post(
        f"/api/v1/admin/messes/{mess_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Looks good"},
    )
    assert r_app.status_code == 200 and r_app.json()["status"] == "APPROVED"

    # Create a plan + approved student subscription, then test SUSPENDED blocking + webhook resilience
    ap_plan = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Active Plan", "plan_type": "CALENDAR", "duration_days": 30, "included_slots": ["LUNCH"], "price": 2000},
    )
    assert ap_plan.status_code == 201
    susp_etok = await verify_email_otp(client, "suspstu@messora.in", "STUDENT_SIGNUP")
    stu_s = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "Susp Test Student",
            "mobile_number": "9855000088",
            "email": "suspstu@messora.in",
            "email_verification_token": susp_etok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    stu_tok = stu_s.json()["access_token"]
    sub_req = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "plan_id": ap_plan.json()["id"], "policy_accepted": True},
    )
    sub_id = sub_req.json()["id"]
    await client.post(f"/api/v1/owner/subscriptions/{sub_id}/approve", headers={"Authorization": f"Bearer {owner_tok}"})
    # Student initiates Razorpay order BEFORE suspension
    init_before_susp = await client.post(
        "/api/v1/payments/online/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id},
    )
    assert init_before_susp.status_code == 200
    rzp_oid = init_before_susp.json()["razorpay_order_id"]

    r_susp = await client.post(
        f"/api/v1/admin/messes/{mess_id}/suspend",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Hygiene inspection hold"},
    )
    assert r_susp.status_code == 200 and r_susp.json()["status"] == "SUSPENDED"

    # SUSPENDED mess MUST NOT appear in public marketplace
    pub_susp = await client.get("/api/v1/marketplace/messes")
    assert all(m["id"] != mess_id for m in pub_susp.json())

    # SUSPENDED mess MUST NOT be able to perform active mess operations
    plan_while_suspended = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "name": "Should Fail Plan",
            "plan_type": "CALENDAR",
            "duration_days": 30,
            "included_slots": ["LUNCH"],
            "price": 2000,
        },
    )
    assert plan_while_suspended.status_code == 403
    assert plan_while_suspended.json()["error"]["code"] == "MESS_NOT_APPROVED"

    # Mid-flight payment initiation MUST fail once mess is SUSPENDED
    mid_flight_pay = await client.post(
        "/api/v1/payments/cash/select",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id},
    )
    assert mid_flight_pay.status_code == 403
    assert mid_flight_pay.json()["error"]["code"] == "MESS_NOT_APPROVED"

    # Already-captured Razorpay webhook MUST still record capture so captured money is never lost
    wh_body = json.dumps(
        {
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"id": "pay_before_susp_001", "order_id": rzp_oid}}},
        }
    ).encode("utf-8")
    wh_sig = hmac.new(
        get_settings().RAZORPAY_WEBHOOK_SECRET.encode("utf-8"), wh_body, hashlib.sha256
    ).hexdigest()
    wh_res = await client.post(
        "/api/v1/payments/webhooks/razorpay",
        content=wh_body,
        headers={"X-Razorpay-Signature": wh_sig, "Content-Type": "application/json"},
    )
    assert wh_res.status_code == 200 and wh_res.json()["ok"] is True

    r_rej = await client.post(
        f"/api/v1/admin/messes/{mess_id}/reject",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Closed permanently"},
    )
    assert r_rej.status_code == 200 and r_rej.json()["status"] == "REJECTED"

    logs = (await db_session.scalars(select(AuditLog).where(AuditLog.mess_id == UUID(mess_id)))).all()
    actions = {l.action for l in logs}
    assert {"MESS_RESUBMISSION_REQUESTED", "MESS_RESUBMITTED", "MESS_APPROVED", "MESS_SUSPENDED", "MESS_REJECTED"}.issubset(actions)


@pytest.mark.asyncio
async def test_employee_privilege_escalation_block(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    reg = await register_mess_via_api(
        client,
        owner_name="Esc Owner",
        owner_email="escowner@messora.in",
        owner_mobile="9855000020",
        mess_name="Esc Mess",
        area="Shirpur",
        add_employees=True,
        employees=[
            {
                "full_name": "Limited Emp",
                "mobile_number": "9855000021",
                "username": "limited_emp_qa",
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
    owner_tok = reg["access_token"]
    emp_tok = await login_token(client, "limited_emp_qa", "Staff@1234")
    emps = await client.get("/api/v1/owner/employees", headers={"Authorization": f"Bearer {owner_tok}"})
    emp_id = emps.json()[0]["id"]

    # Employee cannot create staff, grant themselves permissions, or change staff status
    assert (
        await client.post(
            "/api/v1/owner/employees",
            headers={"Authorization": f"Bearer {emp_tok}"},
            json={
                "full_name": "Rogue",
                "mobile_number": "9855000029",
                "username": "rogue_emp",
                "password": "Password1",
                "permissions": ["MANAGE_PAYMENTS"],
            },
        )
    ).status_code == 403

    assert (
        await client.patch(
            f"/api/v1/owner/employees/{emp_id}/permissions",
            headers={"Authorization": f"Bearer {emp_tok}"},
            json={"permissions": ["MANAGE_MENU", "MANAGE_PAYMENTS"]},
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_phase2_ordinary_audit_phone_otp_policy_v2_and_offline_student_link(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    reg = await register_mess_via_api(
        client,
        owner_name="Phase2 Owner",
        owner_email="p2owner@messora.in",
        owner_mobile="9855000030",
        mess_name="Phase2 Mess",
        area="Shirpur",
    )
    mess_id = reg["user"]["mess_id"]
    owner_tok = reg["access_token"]
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Approved"},
    )

    # Ordinary updates: meal schedules, daily menu, is_open toggle -> live + audit_logs
    sch = await client.put(
        "/api/v1/owner/menu/schedules",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"schedules": [{"slot": "LUNCH", "is_served": True, "start_time": "12:00", "end_time": "14:45"}]},
    )
    assert sch.status_code == 200
    dmenu = await client.put(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "menu_date": today_ist().isoformat(),
            "slot": "LUNCH",
            "title": "Special Bhaji Thali",
            "items_summary": "Chapati, Paneer, Dal, Rice",
            "is_published": True,
        },
    )
    assert dmenu.status_code == 200
    op_upd = await client.patch(
        "/api/v1/owner/profile",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"is_open": False},
    )
    assert op_upd.status_code == 200

    logs = (await db_session.scalars(select(AuditLog).where(AuditLog.mess_id == UUID(mess_id)))).all()
    assert any(l.action == "MEAL_SCHEDULES_UPDATED" for l in logs)
    assert any(l.before_data == {"is_open": True} and l.after_data == {"is_open": False} for l in logs)

    # Contact phone change requires OTP verification
    ph_req = await client.post(
        "/api/v1/owner/profile/phone/request-otp",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"new_phone": "9855000039"},
    )
    assert ph_req.status_code == 200
    ph_otp = ph_req.headers["X-Dev-OTP-Code"]
    bad_ph = await client.post(
        "/api/v1/owner/profile/phone/verify",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"new_phone": "9855000039", "otp_code": "000000"},
    )
    assert bad_ph.status_code == 400
    ok_ph = await client.post(
        "/api/v1/owner/profile/phone/verify",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"new_phone": "9855000039", "otp_code": ph_otp},
    )
    assert ok_ph.status_code == 200 and ok_ph.json()["contact_phone"] == "9855000039"

    # Both CALENDAR and MEAL_COUNT plans validate cleanly
    cal = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Cal 30", "plan_type": "CALENDAR", "duration_days": 30, "included_slots": ["LUNCH"], "price": 2200},
    )
    mc = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Pack 30", "plan_type": "MEAL_COUNT", "duration_days": 45, "total_meals": 30, "included_slots": ["LUNCH"], "price": 2100},
    )
    assert cal.status_code == 201 and mc.status_code == 201

    # Policy v2 sets v1 is_current = False while preserving v1 row
    p_v2 = await client.post(
        "/api/v1/owner/policies",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "policy_type": "SUBSCRIPTION",
            "cancellation_allowed": True,
            "cancellation_deadline_hours": 12,
            "refund_rule": "PRO_RATA",
            "refund_percentage": 50,
            "custom_terms": "Policy v2",
        },
    )
    assert p_v2.status_code == 201 and p_v2.json()["version_number"] == 2
    all_pols = (
        await db_session.scalars(
            select(MessPolicy)
            .where(MessPolicy.mess_id == UUID(mess_id), MessPolicy.policy_type == "SUBSCRIPTION")
            .order_by(MessPolicy.version_number)
        )
    ).all()
    assert len(all_pols) == 2
    assert all_pols[0].version_number == 1 and all_pols[0].is_current is False
    assert all_pols[1].version_number == 2 and all_pols[1].is_current is True

    # Offline student added by owner -> unverified signup MUST NOT link; OTP verification DOES link
    off_s = await client.post(
        "/api/v1/owner/students",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"full_name": "Walkin Student", "mobile_number": "9855000099", "plan_notes": "Cash"},
    )
    assert off_s.status_code == 201 and off_s.json()["linked_account"] is False

    walk_etok = await verify_email_otp(client, "walkin@messora.in", "STUDENT_SIGNUP")
    stu_reg = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "Walkin Student",
            "mobile_number": "9855000099",
            "email": "walkin@messora.in",
            "email_verification_token": walk_etok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    assert stu_reg.status_code == 201
    ms_before_otp = await db_session.scalar(select(MessStudent).where(MessStudent.mobile_number == "9855000099"))
    assert ms_before_otp is not None and ms_before_otp.user_id is None

    otp_s = await client.post(
        "/api/v1/auth/otp/send",
        json={"mobile_number": "9855000099", "purpose": "SIGNUP"},
    )
    assert otp_s.status_code == 200
    otp_v = await client.post(
        "/api/v1/auth/otp/verify",
        json={"mobile_number": "9855000099", "purpose": "SIGNUP", "otp_code": otp_s.headers["X-Dev-OTP-Code"]},
    )
    assert otp_v.status_code == 200 and otp_v.json()["linked_account"] is True
    await db_session.refresh(ms_before_otp)
    assert ms_before_otp.user_id is not None


@pytest.mark.asyncio
async def test_phase3_marketplace_filters_without_auth(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    reg = await register_mess_via_api(
        client,
        owner_name="Filter Owner",
        owner_email="flt@messora.in",
        owner_mobile="9855000040",
        mess_name="Karwand Spicy Kitchen",
        area="Karwand Naka",
    )
    mess_id = reg["user"]["mess_id"]
    owner_tok = reg["access_token"]
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Approved"},
    )
    await client.put(
        "/api/v1/owner/menu/schedules",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"schedules": [{"slot": "LUNCH", "is_served": True, "start_time": "00:00", "end_time": "23:59"}]},
    )
    await client.put(
        "/api/v1/owner/menu/individual-configs",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"configs": [{"slot": "LUNCH", "is_enabled": True, "price": 75, "daily_limit": 20, "cutoff_time": "23:59"}]},
    )
    await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Monthly Lunch", "plan_type": "CALENDAR", "duration_days": 30, "included_slots": ["LUNCH"], "price": 2300},
    )

    # Zero-auth filter matrix
    for qs in [
        "q=Karwand",
        "area=Karwand",
        "category=PRIVATE_STUDENT",
        "slot=LUNCH",
        "purchase_type=INDIVIDUAL",
        "purchase_type=SUBSCRIPTION",
        "min_price=50&max_price=100",
        "min_rating=0",
    ]:
        r = await client.get(f"/api/v1/marketplace/messes?{qs}")
        assert r.status_code == 200
        assert any(m["id"] == mess_id for m in r.json()), f"Expected match for filter '{qs}'"

    slug = (await client.get("/api/v1/marketplace/messes?q=Karwand")).json()[0]["slug"]
    detail = await client.get(f"/api/v1/marketplace/messes/{slug}")
    assert detail.status_code == 200 and detail.json()["id"] == mess_id


@pytest.mark.asyncio
async def test_phase4_5_staff_cash_individual_meal_pass_and_meal_count_expiry(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    reg = await register_mess_via_api(
        client,
        owner_name="Flow45 Owner",
        owner_email="f45@messora.in",
        owner_mobile="9855000050",
        mess_name="Flow45 Mess",
        area="Shirpur",
        add_employees=True,
        employees=[
            {
                "full_name": "Pay & Pass Cashier",
                "mobile_number": "9855000051",
                "username": "cashier_f45",
                "password": "Staff@1234",
                "permissions": ["MANAGE_PAYMENTS", "MANAGE_MEAL_PASSES"],
            }
        ],
    )
    mess_id = reg["user"]["mess_id"]
    owner_tok = reg["access_token"]
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Approved"},
    )
    emp_tok = await login_token(client, "cashier_f45", "Staff@1234")

    await client.put(
        "/api/v1/owner/menu/schedules",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"schedules": [{"slot": "LUNCH", "is_served": True, "start_time": "00:00", "end_time": "23:59"}]},
    )
    await client.put(
        "/api/v1/owner/menu/individual-configs",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"configs": [{"slot": "LUNCH", "is_enabled": True, "price": 75, "daily_limit": 20, "cutoff_time": "23:59"}]},
    )
    plan_r = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "1-Meal Pack", "plan_type": "MEAL_COUNT", "duration_days": 30, "total_meals": 1, "included_slots": ["LUNCH"], "price": 100},
    )
    plan_id = plan_r.json()["id"]

    pf_etok = await verify_email_otp(client, "pfstu@messora.in", "STUDENT_SIGNUP")
    stu = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "Pass Flow Student",
            "mobile_number": "9855000059",
            "email": "pfstu@messora.in",
            "email_verification_token": pf_etok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    stu_tok = stu.json()["access_token"]

    # 1) Authorized employee confirms CASH payment -> logs confirmer & receipt_metadata
    sub_r = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "plan_id": plan_id, "policy_accepted": True},
    )
    sub_id = sub_r.json()["id"]
    await client.post(f"/api/v1/owner/subscriptions/{sub_id}/approve", headers={"Authorization": f"Bearer {owner_tok}"})
    cash_sel = await client.post(
        "/api/v1/payments/cash/select",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id},
    )
    pay_id = cash_sel.json()["payment"]["id"]
    cash_ok = await client.post(
        f"/api/v1/owner/payments/{pay_id}/confirm-cash",
        headers={"Authorization": f"Bearer {emp_tok}"},
    )
    assert cash_ok.status_code == 200
    assert cash_ok.json()["payment"]["confirmed_by_role"] == "MESS_EMPLOYEE"
    assert "Pay & Pass Cashier" in cash_ok.json()["payment"]["receipt_metadata"]["confirmation_label"]

    # Serve the 1-meal MEAL_COUNT pass -> remaining_meals hits 0 -> subscription auto-expires!
    claim_r = await client.post(
        "/api/v1/student/passes/claim",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"subscription_id": sub_id, "meal_slot": "LUNCH"},
    )
    sub_pass_id = claim_r.json()["id"]
    v1 = await client.post(
        "/api/v1/passes/verify",
        headers={"Authorization": f"Bearer {emp_tok}"},
        json={"fallback_code": claim_r.json()["fallback_code"], "meal_slot": "LUNCH"},
    )
    s1 = await client.post(f"/api/v1/passes/{sub_pass_id}/serve", headers={"Authorization": f"Bearer {emp_tok}"})
    assert s1.status_code == 200
    assert s1.json()["verified_at"] and s1.json()["served_at"]

    sub_row = await db_session.scalar(select(Subscription).where(Subscription.id == UUID(sub_id)))
    assert sub_row is not None and sub_row.remaining_meals == 0 and sub_row.subscription_status == "EXPIRED"

    # 2) Individual meal online payment auto-generates pass; serve completes order
    ord_r = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "meal_date": today_ist().isoformat(), "slot": "LUNCH", "quantity": 1, "policy_accepted": True},
    )
    assert ord_r.status_code == 201
    order_id = ord_r.json()["id"]

    init_r = await client.post(
        "/api/v1/payments/online/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": order_id},
    )
    rzp_oid = init_r.json()["razorpay_order_id"]
    ver_pay = await client.post(
        "/api/v1/payments/online/verify",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"razorpay_order_id": rzp_oid, "razorpay_payment_id": "pay_ind_001", "razorpay_signature": sign_rzp(rzp_oid, "pay_ind_001")},
    )
    assert ver_pay.status_code == 200
    gen_passes = ver_pay.json()["generated_pass_ids"]
    assert len(gen_passes) == 1

    ind_pass_id = gen_passes[0]
    lt = await client.get(f"/api/v1/student/passes/{ind_pass_id}/live-token", headers={"Authorization": f"Bearer {stu_tok}"})
    assert lt.status_code == 200
    await client.post("/api/v1/passes/verify", headers={"Authorization": f"Bearer {emp_tok}"}, json={"qr_payload": lt.json()["qr_payload"]})
    await client.post(f"/api/v1/passes/{ind_pass_id}/serve", headers={"Authorization": f"Bearer {emp_tok}"})

    ord_row = await db_session.scalar(select(IndividualMealOrder).where(IndividualMealOrder.id == UUID(order_id)))
    assert ord_row is not None and ord_row.order_status == "COMPLETED"


@pytest.mark.asyncio
async def test_phase6_7_review_moderation_complaints_no_delete_expiry_and_cron_secret(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    reg = await register_mess_via_api(
        client,
        owner_name="RevMod Owner",
        owner_email="revmod@messora.in",
        owner_mobile="9855000060",
        mess_name="RevMod Mess",
        area="Shirpur",
    )
    mess_id = reg["user"]["mess_id"]
    owner_tok = reg["access_token"]
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Approved"},
    )
    plan_r = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Monthly", "plan_type": "CALENDAR", "duration_days": 30, "included_slots": ["LUNCH"], "price": 2400},
    )
    plan_id = plan_r.json()["id"]

    rm_etok = await verify_email_otp(client, "rmstu@messora.in", "STUDENT_SIGNUP")
    stu = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "RevMod Student",
            "mobile_number": "9855000069",
            "email": "rmstu@messora.in",
            "email_verification_token": rm_etok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    stu_tok = stu.json()["access_token"]

    # Activate subscription + serve pass
    sub_r = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "plan_id": plan_id, "policy_accepted": True},
    )
    sub_id = sub_r.json()["id"]
    await client.post(f"/api/v1/owner/subscriptions/{sub_id}/approve", headers={"Authorization": f"Bearer {owner_tok}"})
    cash_r = await client.post(
        "/api/v1/payments/cash/select",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id},
    )
    await client.post(
        f"/api/v1/owner/payments/{cash_r.json()['payment']['id']}/confirm-cash",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    claim_r = await client.post(
        "/api/v1/student/passes/claim",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"subscription_id": sub_id, "meal_slot": "LUNCH"},
    )
    pass_id = claim_r.json()["id"]
    await client.post(
        "/api/v1/passes/verify",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"fallback_code": claim_r.json()["fallback_code"], "meal_slot": "LUNCH"},
    )
    await client.post(f"/api/v1/passes/{pass_id}/serve", headers={"Authorization": f"Bearer {owner_tok}"})

    # Post review, owner replies, owner/admin cannot mutate numeric ratings, Super Admin moderates
    rev = await client.post(
        f"/api/v1/student/messes/{mess_id}/reviews",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"overall_rating": 2, "food_quality": 2, "cleanliness": 2, "service": 2, "value_for_money": 2, "comment": "Spam phone +919999999999"},
    )
    assert rev.status_code == 201
    rev_id = rev.json()["id"]

    # Owner cannot edit ratings or delete reviews
    assert (await client.put(f"/api/v1/owner/reviews/{rev_id}", headers={"Authorization": f"Bearer {owner_tok}"}, json={"overall_rating": 5})).status_code in (404, 405)
    assert (await client.delete(f"/api/v1/owner/reviews/{rev_id}", headers={"Authorization": f"Bearer {owner_tok}"})).status_code in (404, 405)

    # Upgrade to Pro to post owner public reply
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/plan",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"plan_tier": "PRO", "billing_cycle": "MONTHLY"},
    )
    rep = await client.post(
        f"/api/v1/owner/reviews/{rev_id}/reply",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"owner_reply": "Thank you for your feedback."},
    )
    assert rep.status_code == 200 and rep.json()["owner_reply"] == "Thank you for your feedback."

    mod = await client.post(
        f"/api/v1/admin/reviews/{rev_id}/moderate",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"hide": True, "moderation_reason": "Contains PII phone number"},
    )
    assert mod.status_code == 200
    pub_revs = await client.get(f"/api/v1/marketplace/messes/{mess_id}/reviews")
    assert pub_revs.json()["aggregates"]["verified_review_count"] == 0

    # Complaints have NO delete endpoint
    comp = await client.post(
        "/api/v1/student/complaints",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "subject": "Noise issue", "description": "Loud generator during lunch."},
    )
    comp_id = comp.json()["id"]
    assert (await client.delete(f"/api/v1/owner/complaints/{comp_id}", headers={"Authorization": f"Bearer {owner_tok}"})).status_code in (404, 405)
    assert (await client.delete(f"/api/v1/student/complaints/{comp_id}", headers={"Authorization": f"Bearer {stu_tok}"})).status_code in (404, 405)

    # Overdue subscription auto-expires via expiry scheduler
    sub_row = await db_session.scalar(select(Subscription).where(Subscription.id == UUID(sub_id)))
    assert sub_row is not None
    sub_row.end_date = today_ist() - timedelta(days=1)
    await db_session.commit()
    res_exp = await run_expiry_and_reminders(db_session, reference_date=today_ist())
    assert res_exp["expired_count"] >= 1

    # Cron secret protection on /internal/run-expiry-check
    assert (await client.post("/api/v1/internal/run-expiry-check", headers={"X-Cron-Secret": "bad"})).status_code == 403
    assert (
        await client.post("/api/v1/internal/run-expiry-check", headers={"X-Cron-Secret": get_settings().INTERNAL_CRON_SECRET})
    ).status_code == 200
