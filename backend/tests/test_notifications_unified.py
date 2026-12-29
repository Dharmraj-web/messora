from datetime import timedelta
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Notification, User
from app.services.mess_helpers import today_ist
from app.services.notifications import send_notification
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token
from tests.test_messora_phases_4_to_6 import register_student, setup_approved_mess_with_plan


@pytest.mark.asyncio
async def test_notification_cross_user_cross_mess_isolation_and_read_idempotency(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_a_tok, mess_a_id, plan_a_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="notif_owner_a@messora.in",
        owner_mobile="9755000001",
        mess_name="Notif Mess A",
    )
    owner_b_tok, mess_b_id, _plan_b_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="notif_owner_b@messora.in",
        owner_mobile="9755000002",
        mess_name="Notif Mess B",
    )

    stu_a_tok = await register_student(client, "9755000003", "notif_stu_a@messora.in")
    stu_b_tok = await register_student(client, "9755000004", "notif_stu_b@messora.in")

    # Configure Mess A UPI & Bank + Employee with MANAGE_PAYMENTS
    await client.patch(
        "/api/v1/owner/payment-details",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        json={"upi_id": "notifa@okicici"},
    )
    emp_res = await client.post(
        "/api/v1/owner/employees",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        json={
            "full_name": "Ramesh Counter Staff",
            "username": "ramesh_notif_staff",
            "mobile_number": "9755000009",
            "password": "StaffPassword@1",
            "permissions": ["MANAGE_PAYMENTS", "MANAGE_MEAL_PASSES"],
        },
    )
    assert emp_res.status_code == 201, emp_res.text
    emp_id = emp_res.json()["id"]
    emp_tok = await login_token(client, "ramesh_notif_staff", "StaffPassword@1")

    # Admin updates payout config for Mess A -> should notify Owner A & Super Admin, NEVER Employee
    payout_res = await client.patch(
        f"/api/v1/admin/messes/{mess_a_id}/payout",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "payout_mode": "ROUTE_LINKED",
            "payout_status": "VERIFIED",
            "razorpay_account_id": "acc_notif_test_123",
            "settlement_bank_ref": "HDFC •••• 9999",
        },
    )
    assert payout_res.status_code == 200, payout_res.text

    # Student A requests & gets approved subscription, then initiates CASH (twice -> idempotent)
    sub_res = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_a_tok}"},
        json={
            "mess_id": mess_a_id,
            "plan_id": plan_a_id,
            "policy_accepted": True,
            "preferred_start_date": (today_ist() + timedelta(days=1)).isoformat(),
        },
    )
    assert sub_res.status_code == 201, sub_res.text
    sub_id = sub_res.json()["id"]

    appr_res = await client.post(
        f"/api/v1/owner/subscriptions/{sub_id}/approve",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
    )
    assert appr_res.status_code == 200, appr_res.text

    pay_1 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_a_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id, "payment_method": "CASH"},
    )
    assert pay_1.status_code == 200, pay_1.text
    pay_2 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_a_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id, "payment_method": "CASH"},
    )
    assert pay_2.status_code == 200, pay_2.text
    payment_id = pay_1.json()["payment_id"]

    # Check Owner A notifications: has CASH_PAYMENT_PENDING with exact owner_message & zero duplicates
    owner_a_notifs = (
        await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {owner_a_tok}"})
    ).json()
    cash_pending_owner = [
        n for n in owner_a_notifs["notifications"] if n["event_type"] == "CASH_PAYMENT_PENDING"
    ]
    assert len(cash_pending_owner) == 1
    assert "has done the payment of ₹" in cash_pending_owner[0]["body"]
    assert cash_pending_owner[0]["metadata"]["payment_method"] == "CASH"
    assert any(n["event_type"] == "MESS_PAYOUT_UPDATED" for n in owner_a_notifs["notifications"])

    # Owner B sees ZERO notifications from Mess A
    owner_b_notifs = (
        await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {owner_b_tok}"})
    ).json()
    assert not any(
        n.get("mess_id") == mess_a_id or n["event_type"] == "CASH_PAYMENT_PENDING"
        for n in owner_b_notifs["notifications"]
    )

    # Employee sees CASH_PAYMENT_PENDING (since holds MANAGE_PAYMENTS) and NEVER payout/bank alerts
    emp_notifs = (
        await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {emp_tok}"})
    ).json()
    assert any(n["event_type"] == "CASH_PAYMENT_PENDING" for n in emp_notifs["notifications"])
    assert not any(n["event_type"] == "MESS_PAYOUT_UPDATED" for n in emp_notifs["notifications"])

    # Revoke MANAGE_PAYMENTS from Employee -> employee immediately loses payment pending notifications
    revoke_res = await client.patch(
        f"/api/v1/owner/employees/{emp_id}/permissions",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        json={"permissions": ["MANAGE_MEAL_PASSES"]},
    )
    assert revoke_res.status_code == 200, revoke_res.text
    emp_after_notifs = (
        await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {emp_tok}"})
    ).json()
    assert not any(n["event_type"] == "CASH_PAYMENT_PENDING" for n in emp_after_notifs["notifications"])

    # Owner A approves payment -> student receives idempotent PAYMENT_CONFIRMED + SUBSCRIPTION_ACTIVATED
    approve_pay_res = await client.post(
        f"/api/v1/owner/payments/{payment_id}/approve",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
    )
    assert approve_pay_res.status_code == 200, approve_pay_res.text

    stu_a_notifs = (
        await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {stu_a_tok}"})
    ).json()
    assert stu_a_notifs["unread_count"] >= 3
    first_notif_id = stu_a_notifs["notifications"][0]["id"]

    # Student B has zero notifications and CANNOT read/mark-read Student A's notification
    stu_b_notifs = (
        await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {stu_b_tok}"})
    ).json()
    assert stu_b_notifs["unread_count"] == 0
    cross_read = await client.patch(
        f"/api/v1/notifications/{first_notif_id}/read",
        headers={"Authorization": f"Bearer {stu_b_tok}"},
    )
    assert cross_read.status_code == 404

    # Idempotent single mark-read
    read_1 = await client.patch(
        f"/api/v1/notifications/{first_notif_id}/read",
        headers={"Authorization": f"Bearer {stu_a_tok}"},
    )
    assert read_1.status_code == 200
    assert read_1.json()["already_read"] is False
    ts_1 = read_1.json()["read_at"]

    read_2 = await client.patch(
        f"/api/v1/notifications/{first_notif_id}/read",
        headers={"Authorization": f"Bearer {stu_a_tok}"},
    )
    assert read_2.status_code == 200
    assert read_2.json()["already_read"] is True
    assert read_2.json()["read_at"] == ts_1

    # Clear read deletes ONLY the read notification for Student A and keeps unread items intact
    clear_res = await client.delete(
        "/api/v1/notifications/clear-read",
        headers={"Authorization": f"Bearer {stu_a_tok}"},
    )
    assert clear_res.status_code == 200
    assert clear_res.json()["deleted_count"] == 1

    stu_a_after_clear = (
        await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {stu_a_tok}"})
    ).json()
    assert stu_a_after_clear["unread_count"] >= 2
    assert len(stu_a_after_clear["notifications"]) == stu_a_after_clear["unread_count"]

    # POST /notifications/read-all marks remaining Student A items read and is idempotent
    read_all_1 = await client.post(
        "/api/v1/notifications/read-all",
        headers={"Authorization": f"Bearer {stu_a_tok}"},
    )
    assert read_all_1.status_code == 200
    assert read_all_1.json()["updated_count"] >= 2

    read_all_2 = await client.post(
        "/api/v1/notifications/read-all",
        headers={"Authorization": f"Bearer {stu_a_tok}"},
    )
    assert read_all_2.status_code == 200
    assert read_all_2.json()["updated_count"] == 0

    # Super Admin has approval/payout alerts and Owner A still has unread notifications untouched
    admin_notifs = (
        await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {admin_tok}"})
    ).json()
    assert any(n["event_type"] == "MESS_APPROVAL_REQUESTED" for n in admin_notifs["notifications"])
    assert any(n["event_type"] == "PAYOUT_CONFIG_UPDATED" for n in admin_notifs["notifications"])
    owner_a_check = (
        await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {owner_a_tok}"})
    ).json()
    assert owner_a_check["unread_count"] >= 1


@pytest.mark.asyncio
async def test_upi_rejection_and_send_notification_idempotency(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_tok, mess_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="notif_upi_owner@messora.in",
        owner_mobile="9755111111",
        mess_name="Notif UPI Mess",
    )
    stu_tok = await register_student(client, "9755111112", "notif_upi_stu@messora.in")

    await client.patch(
        "/api/v1/owner/payment-details",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"upi_id": "notifupi@okicici"},
    )

    assert (
        await client.put(
            "/api/v1/owner/menu/individual-configs",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={"configs": [{"slot": "LUNCH", "is_enabled": True, "price": 80, "daily_limit": 20}]},
        )
    ).status_code == 200

    order_res = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "mess_id": mess_id,
            "meal_date": (today_ist() + timedelta(days=1)).isoformat(),
            "slot": "LUNCH",
            "quantity": 1,
            "policy_accepted": True,
        },
    )
    assert order_res.status_code == 201, order_res.text
    order_id = order_res.json()["id"]

    init_res = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": order_id, "payment_method": "UPI_DIRECT"},
    )
    assert init_res.status_code == 200, init_res.text
    payment_id = init_res.json()["payment_id"]

    utr_res = await client.post(
        f"/api/v1/payments/{payment_id}/submit-utr",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"utr_number": "UTRNOTIF987654", "note": "Paid from PhonePe"},
    )
    assert utr_res.status_code == 200, utr_res.text

    owner_feed = (
        await client.get("/api/v1/notifications", headers={"Authorization": f"Bearer {owner_tok}"})
    ).json()
    upi_notifs = [n for n in owner_feed["notifications"] if n["event_type"] == "UPI_UTR_SUBMITTED"]
    assert len(upi_notifs) == 1
    assert upi_notifs[0]["metadata"]["utr_number"] == "UTRNOTIF987654"
    assert upi_notifs[0]["metadata"]["student_note"] == "Paid from PhonePe"

    deny_res = await client.post(
        f"/api/v1/owner/payments/{payment_id}/deny",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"reason": "Transaction ID not found in bank statement"},
    )
    assert deny_res.status_code == 200

    # Calling send_notification directly twice with the same idempotency_key produces 1 row
    stu_user = await db_session.scalar(select(User).where(User.email == "notif_upi_stu@messora.in"))
    assert stu_user is not None
    key = f"custom_idemp_{uuid.uuid4().hex}"
    await send_notification(
        db_session,
        recipient_user_id=stu_user.id,
        event_type="PAYMENT_REJECTED",
        title="Idempotent Reject",
        body="Body 1",
        idempotency_key=key,
    )
    await send_notification(
        db_session,
        recipient_user_id=stu_user.id,
        event_type="PAYMENT_REJECTED",
        title="Idempotent Reject",
        body="Body 1",
        idempotency_key=key,
    )
    await db_session.commit()

    count = await db_session.scalar(
        select(func.count(Notification.id)).where(
            Notification.recipient_user_id == stu_user.id,
            Notification.event_type == "PAYMENT_REJECTED",
        )
    )
    # 1 from deny_owner_payment + 1 from the deduplicated send_notification pair
    assert count == 2
