import hashlib
import hmac
import json
import time
from datetime import timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import MealPass, Notification, Subscription
from app.services.expiry_scheduler import run_expiry_and_reminders
from app.services.mess_helpers import today_ist
from app.services.pass_engine import generate_qr_token
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token, register_mess_via_api, verify_email_otp


def sign_razorpay_payment(order_id: str, payment_id: str) -> str:
    secret = get_settings().RAZORPAY_KEY_SECRET.encode("utf-8")
    return hmac.new(secret, f"{order_id}|{payment_id}".encode("utf-8"), hashlib.sha256).hexdigest()


def sign_razorpay_webhook(body_bytes: bytes) -> str:
    secret = get_settings().RAZORPAY_WEBHOOK_SECRET.encode("utf-8")
    return hmac.new(secret, body_bytes, hashlib.sha256).hexdigest()


async def setup_approved_mess_with_plan(
    client: AsyncClient,
    db: AsyncSession,
    *,
    admin_tok: str,
    owner_email: str,
    owner_mobile: str,
    mess_name: str,
    plan_type: str = "CALENDAR",
    total_meals: int | None = None,
    included_slots: list[str] | None = None,
    employees: list[dict] | None = None,
) -> tuple[str, str, str]:
    reg = await register_mess_via_api(
        client,
        owner_name=f"Owner {mess_name}",
        owner_email=owner_email,
        owner_mobile=owner_mobile,
        mess_name=mess_name,
        area="SVKM Gate",
        add_employees=bool(employees),
        employees=employees or [],
    )
    owner_tok = reg["access_token"]
    mess_id = reg["user"]["mess_id"]

    app_r = await client.post(
        f"/api/v1/admin/messes/{mess_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Verified"},
    )
    assert app_r.status_code == 200

    plan_r = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "name": f"{mess_name} Plan",
            "plan_type": plan_type,
            "duration_days": 30,
            "total_meals": total_meals,
            "included_slots": included_slots or ["LUNCH", "DINNER"],
            "price": 2400,
        },
    )
    assert plan_r.status_code == 201
    return owner_tok, mess_id, plan_r.json()["id"]


async def register_student(client: AsyncClient, mobile: str, email: str) -> str:
    email_tok = await verify_email_otp(client, email, "STUDENT_SIGNUP")
    r = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "Student Tester",
            "mobile_number": mobile,
            "email": email,
            "email_verification_token": email_tok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    assert r.status_code == 201
    return r.json()["access_token"]


@pytest.mark.asyncio
async def test_subscription_decoupling_multiple_messes_and_non_retroactive_policy(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner1_tok, mess1_id, plan1_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="m1@messora.in",
        owner_mobile="9811000001",
        mess_name="Sai Breakfast Mess",
        included_slots=["BREAKFAST"],
    )
    owner2_tok, mess2_id, plan2_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="m2@messora.in",
        owner_mobile="9811000002",
        mess_name="Krishna Lunch Mess",
        included_slots=["LUNCH", "DINNER"],
    )
    stu_tok = await register_student(client, "9822000001", "multi@messora.in")

    # Request subscriptions at TWO different messes simultaneously
    r1 = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess1_id, "plan_id": plan1_id, "policy_accepted": True},
    )
    r2 = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess2_id, "plan_id": plan2_id, "policy_accepted": True},
    )
    assert r1.status_code == 201 and r2.status_code == 201
    sub1_id, sub2_id = r1.json()["id"], r2.json()["id"]
    assert r1.json()["request_status"] == "PENDING_APPROVAL"
    assert r1.json()["subscription_status"] == "INACTIVE"

    # Owner1 approves -> STILL INACTIVE & PAYMENT_PENDING!
    app1 = await client.post(
        f"/api/v1/owner/subscriptions/{sub1_id}/approve",
        headers={"Authorization": f"Bearer {owner1_tok}"},
    )
    assert app1.status_code == 200
    assert app1.json()["request_status"] == "APPROVED"
    assert app1.json()["payment_status"] == "PAYMENT_PENDING"
    assert app1.json()["subscription_status"] == "INACTIVE"

    # Pay Online for Sub1
    init1 = await client.post(
        "/api/v1/payments/online/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub1_id},
    )
    assert init1.status_code == 200
    order_id1 = init1.json()["razorpay_order_id"]
    pay_id1 = "pay_mock_001"
    ver1 = await client.post(
        "/api/v1/payments/online/verify",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "razorpay_order_id": order_id1,
            "razorpay_payment_id": pay_id1,
            "razorpay_signature": sign_razorpay_payment(order_id1, pay_id1),
        },
    )
    assert ver1.status_code == 200
    assert ver1.json()["verified"] is True

    # Owner2 approves Sub2 + student selects Cash + Owner2 confirms Cash
    await client.post(
        f"/api/v1/owner/subscriptions/{sub2_id}/approve",
        headers={"Authorization": f"Bearer {owner2_tok}"},
    )
    cash_sel = await client.post(
        "/api/v1/payments/cash/select",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub2_id},
    )
    assert cash_sel.status_code == 201
    cash_pay_id = cash_sel.json()["payment"]["id"]

    cash_conf = await client.post(
        f"/api/v1/owner/payments/{cash_pay_id}/confirm-cash",
        headers={"Authorization": f"Bearer {owner2_tok}"},
    )
    assert cash_conf.status_code == 200

    # Student now holds 2 simultaneous ACTIVE subscriptions across different messes
    my_subs = await client.get("/api/v1/student/subscriptions", headers={"Authorization": f"Bearer {stu_tok}"})
    assert my_subs.status_code == 200
    active_subs = [s for s in my_subs.json() if s["subscription_status"] == "ACTIVE"]
    assert len(active_subs) == 2

    # Non-retroactive policy check: Owner1 publishes v2 with cancellation_allowed=False & NO_REFUND
    v2 = await client.post(
        "/api/v1/owner/policies",
        headers={"Authorization": f"Bearer {owner1_tok}"},
        json={
            "policy_type": "SUBSCRIPTION",
            "cancellation_allowed": False,
            "cancellation_deadline_hours": 0,
            "refund_rule": "NO_REFUND",
            "refund_percentage": 0,
            "custom_terms": "No refunds v2",
        },
    )
    assert v2.status_code == 201

    # Student cancelling Sub1 is STILL evaluated under v1 (cancellation_allowed=True, PRO_RATA 80%)
    cancel1 = await client.post(
        f"/api/v1/student/subscriptions/{sub1_id}/cancel",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"reason": "Moving hostel"},
    )
    assert cancel1.status_code == 200
    assert cancel1.json()["subscription_status"] == "CANCELLED"
    assert cancel1.json()["policy_version"] == 1
    assert cancel1.json()["refund_amount_paise"] > 0


@pytest.mark.asyncio
async def test_payment_security_hmac_cash_rbac_and_idempotent_webhook(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_tok, mess_id, plan_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="paysec@messora.in",
        owner_mobile="9811000010",
        mess_name="PaySec Mess",
        employees=[
            {
                "full_name": "Menu Only Staff",
                "mobile_number": "9811000011",
                "username": "menu_only_staff",
                "password": "Staff@1234",
                "permissions": ["MANAGE_MENU"],
            }
        ],
    )
    emp_tok = await login_token(client, "menu_only_staff", "Staff@1234")
    stu_tok = await register_student(client, "9822000010", "paystu@messora.in")

    sub_r = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "plan_id": plan_id, "policy_accepted": True},
    )
    sub_id = sub_r.json()["id"]
    await client.post(f"/api/v1/owner/subscriptions/{sub_id}/approve", headers={"Authorization": f"Bearer {owner_tok}"})

    # Tampered Razorpay HMAC signature -> 400
    init_r = await client.post(
        "/api/v1/payments/online/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id},
    )
    rzp_order_id = init_r.json()["razorpay_order_id"]
    bad_ver = await client.post(
        "/api/v1/payments/online/verify",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "razorpay_order_id": rzp_order_id,
            "razorpay_payment_id": "pay_tampered",
            "razorpay_signature": "0" * 64,
        },
    )
    assert bad_ver.status_code == 400

    # Student selects CASH -> student calling confirm-cash gets 403; staff without MANAGE_PAYMENTS gets 403
    cash_r = await client.post(
        "/api/v1/payments/cash/select",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id},
    )
    cash_pay_id = cash_r.json()["payment"]["id"]

    stu_confirm = await client.post(
        f"/api/v1/owner/payments/{cash_pay_id}/confirm-cash",
        headers={"Authorization": f"Bearer {stu_tok}"},
    )
    assert stu_confirm.status_code == 403

    emp_confirm = await client.post(
        f"/api/v1/owner/payments/{cash_pay_id}/confirm-cash",
        headers={"Authorization": f"Bearer {emp_tok}"},
    )
    assert emp_confirm.status_code == 403

    # Duplicate Razorpay webhook is idempotent
    wh_body = json.dumps(
        {
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"id": "pay_wh_001", "order_id": rzp_order_id}}},
        }
    ).encode("utf-8")
    wh_sig = sign_razorpay_webhook(wh_body)

    w1 = await client.post(
        "/api/v1/payments/webhooks/razorpay",
        content=wh_body,
        headers={"X-Razorpay-Signature": wh_sig, "Content-Type": "application/json"},
    )
    assert w1.status_code == 200
    assert w1.json()["ok"] is True

    w2 = await client.post(
        "/api/v1/payments/webhooks/razorpay",
        content=wh_body,
        headers={"X-Razorpay-Signature": wh_sig, "Content-Type": "application/json"},
    )
    assert w2.status_code == 200
    assert w2.json()["idempotent"] is True


@pytest.mark.asyncio
async def test_digital_meal_pass_antifraud_and_meal_count_decrement(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_tok, mess_id, plan_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="passowner@messora.in",
        owner_mobile="9811000020",
        mess_name="Pass Kitchen",
        plan_type="MEAL_COUNT",
        total_meals=30,
        included_slots=["LUNCH", "DINNER"],
    )
    _, other_mess_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="otherpass@messora.in",
        owner_mobile="9811000021",
        mess_name="Other Mess",
        employees=[
            {
                "full_name": "Other Scanner",
                "mobile_number": "9811000022",
                "username": "other_scanner",
                "password": "Staff@1234",
                "permissions": ["MANAGE_MEAL_PASSES"],
            }
        ],
    )
    other_emp_tok = await login_token(client, "other_scanner", "Staff@1234")
    stu_tok = await register_student(client, "9822000020", "passstu@messora.in")

    # Explicitly disable individual meal sales for LUNCH -> subscription student MUST still claim Lunch pass!
    await client.put(
        "/api/v1/owner/menu/individual-configs",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"configs": [{"slot": "LUNCH", "is_enabled": False, "price": 80}]},
    )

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

    # Claim LUNCH pass even though individual meal toggle is False
    claim_r = await client.post(
        "/api/v1/student/passes/claim",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"subscription_id": sub_id, "meal_slot": "LUNCH"},
    )
    assert claim_r.status_code == 201, claim_r.text
    pass_id = claim_r.json()["id"]
    assert "pass_secret" not in claim_r.json()

    # Duplicate pass claim for same subscription + date + slot MUST fail
    dup_r = await client.post(
        "/api/v1/student/passes/claim",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"subscription_id": sub_id, "meal_slot": "LUNCH"},
    )
    assert dup_r.status_code == 409

    # Fetch live token (must NEVER return pass_secret)
    tok_r = await client.get(
        f"/api/v1/student/passes/{pass_id}/live-token",
        headers={"Authorization": f"Bearer {stu_tok}"},
    )
    assert tok_r.status_code == 200
    assert "pass_secret" not in tok_r.json()
    live_qr = tok_r.json()["qr_payload"]

    # Expired QR (>90s old) fails with 400 QR_EXPIRED
    mp_row = await db_session.scalar(select(MealPass).where(MealPass.id == UUID(pass_id)))
    assert mp_row is not None
    stale_qr, _ = generate_qr_token(mp_row, at_timestamp=time.time() - 120)
    stale_res = await client.post(
        "/api/v1/passes/verify",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"qr_payload": stale_qr},
    )
    assert stale_res.status_code == 400
    assert stale_res.json()["error"]["code"] == "QR_EXPIRED"

    # Wrong mess employee scanning pass returns 403 WRONG_MESS
    wrong_res = await client.post(
        "/api/v1/passes/verify",
        headers={"Authorization": f"Bearer {other_emp_tok}"},
        json={"qr_payload": live_qr},
    )
    assert wrong_res.status_code == 403
    assert wrong_res.json()["error"]["code"] == "WRONG_MESS"

    # Valid RESERVED -> VERIFIED -> SERVED
    ver_res = await client.post(
        "/api/v1/passes/verify",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"qr_payload": live_qr},
    )
    assert ver_res.status_code == 200
    assert ver_res.json()["status"] == "VERIFIED"

    serve_res = await client.post(
        f"/api/v1/passes/{pass_id}/serve",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert serve_res.status_code == 200
    assert serve_res.json()["status"] == "SERVED"

    # Second scan returns 409 ALREADY_SERVED
    second_scan = await client.post(
        "/api/v1/passes/verify",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"qr_payload": live_qr},
    )
    assert second_scan.status_code == 409
    assert second_scan.json()["error"]["code"] == "ALREADY_SERVED"

    # MEAL_COUNT plan decremented remaining_meals 30 -> 29
    sub_row = await db_session.scalar(select(Subscription).where(Subscription.id == UUID(sub_id)))
    assert sub_row is not None and sub_row.remaining_meals == 29


@pytest.mark.asyncio
async def test_verified_reviews_complaints_and_deduplicated_expiry_reminders(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_tok, mess_id, plan_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="revowner@messora.in",
        owner_mobile="9811000030",
        mess_name="Review Mess",
    )
    stu_tok = await register_student(client, "9822000030", "revstu@messora.in")

    # Student WITHOUT a SERVED pass gets 403 trying to review
    no_pass_rev = await client.post(
        f"/api/v1/student/messes/{mess_id}/reviews",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "overall_rating": 5,
            "food_quality": 5,
            "cleanliness": 5,
            "service": 5,
            "value_for_money": 5,
            "comment": "Trying to review without eating!",
        },
    )
    assert no_pass_rev.status_code == 403

    # Activate subscription, claim & serve 1 pass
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

    # Submit valid review
    rev1 = await client.post(
        f"/api/v1/student/messes/{mess_id}/reviews",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "overall_rating": 3,
            "food_quality": 3,
            "cleanliness": 3,
            "service": 3,
            "value_for_money": 3,
            "comment": "Decent food on day one.",
        },
    )
    assert rev1.status_code == 201

    # Update review with short explanation (<15 chars) -> 422
    bad_upd = await client.put(
        f"/api/v1/student/messes/{mess_id}/reviews",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "overall_rating": 5,
            "food_quality": 5,
            "cleanliness": 5,
            "service": 5,
            "value_for_money": 5,
            "comment": "Much better now!",
            "update_explanation": "too short",
        },
    )
    assert bad_upd.status_code == 422

    # Valid update appends history and recalculates aggregate without incrementing count
    good_upd = await client.put(
        f"/api/v1/student/messes/{mess_id}/reviews",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "overall_rating": 5,
            "food_quality": 5,
            "cleanliness": 5,
            "service": 5,
            "value_for_money": 5,
            "comment": "Really improved hygiene and taste!",
            "update_explanation": "Mess upgraded kitchen cleanliness and served hot fresh rotis all week.",
        },
    )
    assert good_upd.status_code == 200
    assert len(good_upd.json()["rating_history"]) == 1

    pub_revs = await client.get(f"/api/v1/marketplace/messes/{mess_id}/reviews")
    assert pub_revs.status_code == 200
    assert pub_revs.json()["aggregates"]["overall"] == 5.0
    assert pub_revs.json()["aggregates"]["verified_review_count"] == 1

    # Two-party complaints: Student -> Pro Owner responds -> Notification sent
    await client.post(
        f"/api/v1/admin/messes/{mess_id}/plan",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"plan_tier": "PRO", "billing_cycle": "MONTHLY"},
    )
    comp = await client.post(
        "/api/v1/student/complaints",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "subject": "Cold dal at 2 PM", "description": "Dal was lukewarm near closing time."},
    )
    assert comp.status_code == 201
    comp_id = comp.json()["id"]

    resp_comp = await client.patch(
        f"/api/v1/owner/complaints/{comp_id}/respond",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"status": "RESOLVED", "owner_response": "Added induction warmer for late lunch diners!"},
    )
    assert resp_comp.status_code == 200
    assert resp_comp.json()["status"] == "RESOLVED"

    # Super Admin has NO complaint escalation endpoint
    no_admin_comp = await client.get("/api/v1/admin/complaints", headers={"Authorization": f"Bearer {admin_tok}"})
    assert no_admin_comp.status_code == 404

    # Expiry reminder deduplication across 5D, 3D, 2D, 1D, 6H
    sub_row = await db_session.scalar(select(Subscription).where(Subscription.id == UUID(sub_id)))
    assert sub_row is not None
    today = today_ist()
    for offset in [5, 3, 2, 1, 0]:
        sub_row.end_date = today + timedelta(days=offset)
        await db_session.commit()
        r_first = await run_expiry_and_reminders(db_session, reference_date=today)
        r_second = await run_expiry_and_reminders(db_session, reference_date=today)
        assert r_first["reminders_sent"] == 1
        assert r_second["reminders_sent"] == 0

    notifs = await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {stu_tok}"})
    assert notifs.status_code == 200
    exp_notifs = [n for n in notifs.json()["notifications"] if n["event_type"] == "SUBSCRIPTION_EXPIRY_REMINDER"]
    assert len(exp_notifs) == 5
