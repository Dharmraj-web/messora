from datetime import timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.models import MealPass, MessEmployee, Subscription, User
from app.services.expiry_scheduler import run_expiry_and_reminders
from app.services.mess_helpers import today_ist
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token, register_mess_via_api
from tests.test_messora_phases_4_to_6 import register_student, setup_approved_mess_with_plan


@pytest.mark.asyncio
async def test_explore_near_me_compare_and_missing_honesty(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_a_tok, mess_a_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="near_a@messora.in",
        owner_mobile="9811100001",
        mess_name="Alpha Veg Mess",
    )
    owner_b_tok, mess_b_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="near_b@messora.in",
        owner_mobile="9811100002",
        mess_name="Beta NonVeg Mess",
    )
    # Create an unapproved PENDING mess that must NEVER show in public explore or compare
    pending_reg = await register_mess_via_api(
        client,
        owner_name="Pending Owner",
        owner_email="pending_c@messora.in",
        owner_mobile="9811100003",
        mess_name="Hidden Pending Mess",
        area="Karwand Naka",
    )
    pending_mess_id = pending_reg["user"]["mess_id"]

    # Configure GPS coords & diet summaries on approved messes
    r1 = await client.patch(
        "/api/v1/owner/profile",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        json={"latitude": 21.3518, "longitude": 74.8805, "diet_summary": "VEG"},
    )
    assert r1.status_code == 200
    r2 = await client.patch(
        "/api/v1/owner/profile",
        headers={"Authorization": f"Bearer {owner_b_tok}"},
        json={"latitude": 21.3650, "longitude": 74.8950, "diet_summary": "NON_VEG"},
    )
    assert r2.status_code == 200

    # Near Me distance sort from ~21.352, 74.881 -> Alpha Veg Mess is nearest
    exp = await client.get(
        "/api/v1/marketplace/messes?lat=21.3520&lng=74.8810&sort_by=distance"
    )
    assert exp.status_code == 200
    cards = exp.json()
    names = [c["name"] for c in cards]
    assert "Hidden Pending Mess" not in names
    assert names[0] == "Alpha Veg Mess"
    assert cards[0]["distance_km"] is not None
    assert cards[0]["distance_km"] < cards[1]["distance_km"]

    # Diet filter VEG excludes NON_VEG-only mess
    veg_exp = await client.get("/api/v1/marketplace/messes?diet_type=VEG")
    assert veg_exp.status_code == 200
    veg_names = [c["name"] for c in veg_exp.json()]
    assert "Alpha Veg Mess" in veg_names
    assert "Beta NonVeg Mess" not in veg_names

    # Compare endpoint returns real data + honest null/insufficient flags + excludes pending mess
    cmp_r = await client.get(f"/api/v1/marketplace/compare?ids={mess_a_id},{mess_b_id},{pending_mess_id}")
    assert cmp_r.status_code == 200
    cmp_items = cmp_r.json()
    assert len(cmp_items) == 2
    assert cmp_items[0]["rating_avg"] is None
    assert cmp_items[0]["trust_score"] is None
    assert cmp_items[0]["trust_status_label"] == "Not enough data"

    # Reject > 3 messes in compare
    too_many = await client.get(
        f"/api/v1/marketplace/compare?ids={mess_a_id},{mess_b_id},{mess_a_id},{mess_b_id}"
    )
    assert too_many.status_code == 400


@pytest.mark.asyncio
async def test_student_budget_privacy_and_alerts(client: AsyncClient, db_session: AsyncSession):
    stu_a_tok = await register_student(client, "9711100001", "budget_a@student.in")
    stu_b_tok = await register_student(client, "9711100002", "budget_b@student.in")
    month = today_ist().strftime("%Y-%m")

    # Configure budget ₹500 (warning at 80%)
    put_r = await client.put(
        "/api/v1/student/budget",
        headers={"Authorization": f"Bearer {stu_a_tok}"},
        json={
            "month_key": month,
            "budget_amount": 500,
            "alert_threshold_pct": 80,
        },
    )
    assert put_r.status_code == 200

    # Add ₹420 external expense -> 84% -> NEAR_LIMIT
    exp_r = await client.post(
        "/api/v1/student/budget/expenses",
        headers={"Authorization": f"Bearer {stu_a_tok}"},
        json={
            "expense_date": today_ist().isoformat(),
            "category": "SNACKS",
            "title": "Chai & Poha",
            "amount": 420,
        },
    )
    assert exp_r.status_code == 201
    exp_id = exp_r.json()["id"]

    summary_r = await client.get(f"/api/v1/student/budget?month={month}", headers={"Authorization": f"Bearer {stu_a_tok}"})
    assert summary_r.status_code == 200
    body = summary_r.json()
    assert body["manual_spent"] == 420.0
    assert body["warning_state"] == "NEAR_LIMIT"

    # Student B CANNOT see or delete Student A's manual expenses
    b_summary = await client.get(f"/api/v1/student/budget?month={month}", headers={"Authorization": f"Bearer {stu_b_tok}"})
    assert b_summary.status_code == 200
    assert len(b_summary.json()["manual_expenses"]) == 0

    b_del = await client.delete(
        f"/api/v1/student/budget/expenses/{exp_id}",
        headers={"Authorization": f"Bearer {stu_b_tok}"},
    )
    assert b_del.status_code == 403


@pytest.mark.asyncio
async def test_receipt_isolation_and_7d_expiry_preferences(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner1_tok, mess1_id, plan1_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="rcpt_o1@messora.in",
        owner_mobile="9811200001",
        mess_name="Receipt Mess One",
    )
    owner2_tok, _, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="rcpt_o2@messora.in",
        owner_mobile="9811200002",
        mess_name="Receipt Mess Two",
    )
    stu1_tok = await register_student(client, "9711200001", "rcpt_s1@student.in")
    stu2_tok = await register_student(client, "9711200002", "rcpt_s2@student.in")

    # Request + approve + pay Cash
    sub_r = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu1_tok}"},
        json={"mess_id": mess1_id, "plan_id": plan1_id, "policy_accepted": True},
    )
    sub_id = sub_r.json()["id"]
    await client.post(f"/api/v1/owner/subscriptions/{sub_id}/approve", headers={"Authorization": f"Bearer {owner1_tok}"})
    cash_r = await client.post(
        "/api/v1/payments/cash/select",
        headers={"Authorization": f"Bearer {stu1_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id},
    )
    pay_id = cash_r.json()["payment"]["id"]
    await client.post(f"/api/v1/owner/payments/{pay_id}/confirm-cash", headers={"Authorization": f"Bearer {owner1_tok}"})

    # Authorized receipts work (HTML + JSON), cross-student and cross-owner return 403
    assert (await client.get(f"/api/v1/payments/{pay_id}/receipt?format=html", headers={"Authorization": f"Bearer {stu1_tok}"})).status_code == 200
    assert (await client.get(f"/api/v1/payments/{pay_id}/receipt?format=json", headers={"Authorization": f"Bearer {owner1_tok}"})).status_code == 200
    assert (await client.get(f"/api/v1/payments/{pay_id}/receipt", headers={"Authorization": f"Bearer {stu2_tok}"})).status_code == 403
    assert (await client.get(f"/api/v1/payments/{pay_id}/receipt", headers={"Authorization": f"Bearer {owner2_tok}"})).status_code == 403

    # Opt out of email while keeping in-app enabled, then verify 7D expiry deduplication
    pref_r = await client.put(
        "/api/v1/notifications/preferences",
        headers={"Authorization": f"Bearer {stu1_tok}"},
        json={
            "in_app_enabled": True,
            "push_enabled": False,
            "email_enabled": False,
            "expiry_reminders_enabled": True,
        },
    )
    assert pref_r.status_code == 200
    sub_row = await db_session.scalar(select(Subscription).where(Subscription.id == UUID(sub_id)))
    assert sub_row is not None
    today = today_ist()
    sub_row.end_date = today + timedelta(days=7)
    await db_session.commit()

    first_run = await run_expiry_and_reminders(db_session, reference_date=today)
    second_run = await run_expiry_and_reminders(db_session, reference_date=today)
    assert first_run["reminders_sent"] == 1
    assert first_run["emails_sent"] == 0
    assert second_run["reminders_sent"] == 0


@pytest.mark.asyncio
async def test_employee_dashboard_masking_attendance_and_pause_policy(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner_tok, mess_id, plan_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="rbac_o@messora.in",
        owner_mobile="9811300001",
        mess_name="RBAC Mess",
        employees=[
            {
                "full_name": "Mess Staff Member",
                "mobile_number": "9811300099",
                "username": "rbac_staff",
                "password": "Staff@1234",
                "permissions": ["MANAGE_MEAL_PASSES", "VIEW_REPORTS", "MANAGE_STUDENTS"],
            }
        ],
    )
    staff_tok = await login_token(client, "rbac_staff", "Staff@1234")

    # Owner sees financials; Employee gets financials_visible=False and None on all revenue fields
    owner_dash = await client.get("/api/v1/owner/dashboard?range=30d", headers={"Authorization": f"Bearer {owner_tok}"})
    assert owner_dash.status_code == 200
    assert owner_dash.json()["financials_visible"] is True
    assert owner_dash.json()["kpis"]["revenue_today"] is not None
    assert owner_dash.json()["kpis"]["monthly_revenue"] is not None
    assert owner_dash.json()["kpis"]["estimated_active_sub_revenue"] is not None

    emp_dash = await client.get("/api/v1/owner/dashboard?range=30d", headers={"Authorization": f"Bearer {staff_tok}"})
    assert emp_dash.status_code == 200
    emp_data = emp_dash.json()
    assert emp_data["financials_visible"] is False
    assert emp_data["kpis"]["revenue_today"] is None
    assert emp_data["kpis"]["monthly_revenue"] is None
    assert emp_data["kpis"]["estimated_active_sub_revenue"] is None
    assert all(pt["revenue"] is None for pt in emp_data["sales_overview"])

    # Attendance endpoint works for staff with MANAGE_MEAL_PASSES / VIEW_REPORTS
    att_r = await client.get("/api/v1/owner/attendance", headers={"Authorization": f"Bearer {staff_tok}"})
    assert att_r.status_code == 200
    assert "summary" in att_r.json()

    # Publish strict non-pause subscription policy v2 before student requests subscription
    pol_r = await client.post(
        "/api/v1/owner/policies",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "policy_type": "SUBSCRIPTION",
            "cancellation_allowed": True,
            "cancellation_deadline_hours": 24,
            "refund_rule": "PRO_RATA",
            "refund_percentage": 50,
            "carry_forward_allowed": False,
            "pause_allowed": False,
            "extension_allowed": False,
        },
    )
    assert pol_r.status_code == 201

    # Policy check on student subscription PAUSE: student accepts pause_allowed=False policy
    stu_tok = await register_student(client, "9711300001", "rbac_stu@student.in")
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
    # Student was auto-added/linked to MessStudent on cash confirmation -> fetch ID from roster
    ms_list_r = await client.get(
        "/api/v1/owner/students",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert ms_list_r.status_code == 200
    assert len(ms_list_r.json()) >= 1
    ms_id = ms_list_r.json()[0]["id"]

    pause_r = await client.post(
        f"/api/v1/owner/students/{ms_id}/subscription-action",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"action": "PAUSE"},
    )
    assert pause_r.status_code == 400
    assert pause_r.json()["error"]["code"] == "PAUSE_NOT_ALLOWED_BY_POLICY"


@pytest.mark.asyncio
async def test_trust_score_insufficient_data_anti_self_review_and_disputes(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner_tok, mess_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="trust_o@messora.in",
        owner_mobile="9811400001",
        mess_name="Trust Mess",
    )

    # New mess has insufficient signals -> Not enough data
    trust_r = await client.get(f"/api/v1/messes/{mess_id}/trust")
    assert trust_r.status_code == 200
    assert trust_r.json()["score"] is None
    assert trust_r.json()["tier"] == "INSUFFICIENT_DATA"
    assert trust_r.json()["status"] == "INSUFFICIENT_DATA"
    assert trust_r.json()["label"] == "Not enough data"

    # Even if a student row is linked as a MessEmployee on this mess, self-review is blocked with 403 SELF_REVIEW_FORBIDDEN
    stu_tok = await register_student(client, "9711400001", "staff_reviewer@student.in")
    stu_user = await db_session.scalar(select(User).where(User.email == "staff_reviewer@student.in"))
    assert stu_user is not None
    db_session.add(
        MessEmployee(
            mess_id=UUID(mess_id),
            user_id=stu_user.id,
            is_active=True,
        )
    )
    await db_session.commit()

    self_rev = await client.post(
        f"/api/v1/student/messes/{mess_id}/reviews",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "overall_rating": 5,
            "food_quality": 5,
            "cleanliness": 5,
            "service": 5,
            "value_for_money": 5,
            "comment": "Trying to self review my employer mess.",
        },
    )
    assert self_rev.status_code == 403
    assert self_rev.json()["error"]["code"] == "SELF_REVIEW_FORBIDDEN"

    # Upgrade to Pro then owner submits trust dispute -> Super Admin resolves and triggers recalculation
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/plan",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"plan_tier": "PRO", "billing_cycle": "MONTHLY"},
    )
    disp_r = await client.post(
        "/api/v1/owner/trust/dispute",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"reason": "We served 10 verified meals and resolved every student complaint cleanly."},
    )
    assert disp_r.status_code == 201
    disp_id = disp_r.json()["id"]

    admin_list = await client.get("/api/v1/admin/trust/disputes", headers={"Authorization": f"Bearer {admin_tok}"})
    assert admin_list.status_code == 200
    assert any(d["id"] == disp_id for d in admin_list.json())

    res_r = await client.post(
        f"/api/v1/admin/trust/disputes/{disp_id}/resolve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"status": "RESOLVED", "admin_note": "Recalculated metrics deterministically from database records."},
    )
    assert res_r.status_code == 200
    assert res_r.json()["status"] == "RESOLVED"
