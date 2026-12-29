from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MealPass, Payment, Subscription
from app.services.mess_helpers import today_ist
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token
from tests.test_messora_phases_4_to_6 import register_student, setup_approved_mess_with_plan


@pytest.mark.asyncio
async def test_cash_initiate_deny_and_approve_activates_pass(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner_tok, mess_id, plan_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="cashflow_owner@messora.in",
        owner_mobile="9777000001",
        mess_name="Cash Flow Mess",
    )
    stu_tok = await register_student(client, "9777000002", "cashflow_student@messora.in")

    # Request + approve subscription (payment still UNPAID / subscription INACTIVE)
    req_r = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "plan_id": plan_id, "policy_accepted": True},
    )
    assert req_r.status_code == 201
    sub_id = req_r.json()["id"]

    app_r = await client.post(
        f"/api/v1/owner/subscriptions/{sub_id}/approve",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert app_r.status_code == 200

    # Student initiates CASH payment -> PENDING_OWNER_APPROVAL, subscription stays INACTIVE
    cash_init = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id, "payment_method": "CASH"},
    )
    assert cash_init.status_code == 200, cash_init.text
    pay_data = cash_init.json()
    assert pay_data["status"] == "PENDING_OWNER_APPROVAL"
    assert pay_data["payment_method"] == "CASH"
    assert pay_data["amount_paise"] == 240000
    assert pay_data["messora_txn_ref"].startswith("MSR-")
    payment_id = pay_data["payment_id"]

    sub_row = await db_session.scalar(select(Subscription).where(Subscription.id == sub_id))
    assert sub_row is not None and sub_row.subscription_status == "INACTIVE"

    # Owner sees it in /owner/payments/pending
    pending_r = await client.get(
        "/api/v1/owner/payments/pending",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert pending_r.status_code == 200
    assert any(p["id"] == payment_id and p["method"] == "CASH" for p in pending_r.json())

    # Owner denies first -> payment REJECTED, subscription stays INACTIVE
    deny_r = await client.post(
        f"/api/v1/owner/payments/{payment_id}/deny",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"reason": "Counter closed, pay tomorrow"},
    )
    assert deny_r.status_code == 200
    assert deny_r.json()["payment"]["status"] == "REJECTED"
    await db_session.refresh(sub_row)
    assert sub_row.subscription_status == "INACTIVE"
    assert sub_row.payment_status == "PAYMENT_PENDING"

    # Student initiates fresh CASH payment and owner approves -> activates subscription atomically
    cash_init_2 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id, "payment_method": "CASH"},
    )
    assert cash_init_2.status_code == 200
    payment_id_2 = cash_init_2.json()["payment_id"]

    approve_r = await client.post(
        f"/api/v1/owner/payments/{payment_id_2}/approve",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert approve_r.status_code == 200, approve_r.text
    assert approve_r.json()["approved"] is True
    assert approve_r.json()["payment"]["status"] == "APPROVED"
    assert approve_r.json()["receipt_number"].startswith("MSR-")

    await db_session.refresh(sub_row)
    assert sub_row.payment_status == "PAID"
    assert sub_row.subscription_status == "ACTIVE"

    # Re-approving returns 409 conflict
    dup_app = await client.post(
        f"/api/v1/owner/payments/{payment_id_2}/approve",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert dup_app.status_code == 409


@pytest.mark.asyncio
async def test_upi_direct_utr_duplicate_guard_and_cross_mess_idor(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner_a_tok, mess_a_id, plan_a_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="upi_a@messora.in",
        owner_mobile="9777100001",
        mess_name="Alpha UPI Mess",
    )
    owner_b_tok, _mess_b_id, _plan_b_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="upi_b@messora.in",
        owner_mobile="9777100002",
        mess_name="Beta Mess",
    )
    stu_tok = await register_student(client, "9777100003", "upi_student@messora.in")

    # Configure individual meal slot on Mess A
    cfg_r = await client.put(
        "/api/v1/owner/menu/individual-configs",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        json={"configs": [{"slot": "LUNCH", "is_enabled": True, "price": 80, "daily_limit": 20}]},
    )
    assert cfg_r.status_code == 200

    meal_day = (today_ist() + timedelta(days=1)).isoformat()

    # Order 2 lunches = ₹160
    ord_1 = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "mess_id": mess_a_id,
            "meal_date": meal_day,
            "slot": "LUNCH",
            "quantity": 2,
            "policy_accepted": True,
        },
    )
    assert ord_1.status_code == 201
    order_1_id = ord_1.json()["id"]

    ord_2 = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "mess_id": mess_a_id,
            "meal_date": meal_day,
            "slot": "LUNCH",
            "quantity": 1,
            "policy_accepted": True,
        },
    )
    assert ord_2.status_code == 201
    order_2_id = ord_2.json()["id"]

    # Without mess upi_id configured, UPI_DIRECT returns 400 MESS_UPI_NOT_CONFIGURED
    no_upi = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": order_1_id, "payment_method": "UPI_DIRECT"},
    )
    assert no_upi.status_code == 400
    assert no_upi.json()["error"]["code"] == "MESS_UPI_NOT_CONFIGURED"

    # Owner configures UPI ID cleanly via settings
    set_upi = await client.patch(
        "/api/v1/owner/profile",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        json={"upi_id": "alphamess@okicici", "upi_display_name": "Alpha Mess Shirpur"},
    )
    assert set_upi.status_code == 200

    # Student initiates UPI_DIRECT (even sending bogus client amount -> ignored in favor of DB ₹160.00)
    upi_init = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "target_type": "INDIVIDUAL_MEAL",
            "target_id": order_1_id,
            "payment_method": "UPI_DIRECT",
            "amount": 1,
        },
    )
    assert upi_init.status_code == 200, upi_init.text
    u_body = upi_init.json()
    assert u_body["status"] == "PENDING_UPI_SUBMISSION"
    assert u_body["amount_paise"] == 16000
    assert "pa=alphamess@okicici" in u_body["upi_uri"]
    assert "am=160.00" in u_body["upi_uri"]
    assert f"tr={u_body['messora_txn_ref']}" in u_body["upi_uri"]
    pay_1_id = u_body["payment_id"]

    # Short/empty Transaction ID (<6 chars) rejected with 400 TRANSACTION_ID_REQUIRED
    bad_utr = await client.post(
        f"/api/v1/payments/{pay_1_id}/submit-utr",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"utr_number": "12345"},
    )
    assert bad_utr.status_code == 400
    assert bad_utr.json()["error"]["code"] == "TRANSACTION_ID_REQUIRED"

    # Valid 12-char UTR moves status to PENDING_OWNER_APPROVAL
    good_utr = await client.post(
        f"/api/v1/payments/{pay_1_id}/submit-utr",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"utr_number": "4361 9283 7465"},
    )
    assert good_utr.status_code == 200, good_utr.text
    assert good_utr.json()["utr_number"] == "436192837465"
    assert good_utr.json()["status"] == "PENDING_OWNER_APPROVAL"

    # Reusing same UTR on second order returns 409 DUPLICATE_UTR
    upi_init_2 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": order_2_id, "payment_method": "UPI_DIRECT"},
    )
    assert upi_init_2.status_code == 200
    pay_2_id = upi_init_2.json()["payment_id"]
    dup_utr = await client.post(
        f"/api/v1/payments/{pay_2_id}/submit-utr",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"utr_number": "436192837465"},
    )
    assert dup_utr.status_code == 409
    assert dup_utr.json()["error"]["code"] == "DUPLICATE_UTR"

    # Cross-mess IDOR check: Mess Owner B cannot list, approve, or deny Mess Owner A's pending payment
    b_pending = await client.get(
        "/api/v1/owner/payments/pending",
        headers={"Authorization": f"Bearer {owner_b_tok}"},
    )
    assert b_pending.status_code == 200
    assert len(b_pending.json()) == 0

    b_approve = await client.post(
        f"/api/v1/owner/payments/{pay_1_id}/approve",
        headers={"Authorization": f"Bearer {owner_b_tok}"},
    )
    assert b_approve.status_code == 403

    b_deny = await client.post(
        f"/api/v1/owner/payments/{pay_1_id}/deny",
        headers={"Authorization": f"Bearer {owner_b_tok}"},
        json={"reason": "IDOR attempt"},
    )
    assert b_deny.status_code == 403

    # Legitimate Owner A approves -> activates individual meal passes automatically!
    a_approve = await client.post(
        f"/api/v1/owner/payments/{pay_1_id}/approve",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
    )
    assert a_approve.status_code == 200, a_approve.text
    assert len(a_approve.json()["generated_pass_ids"]) == 2

    passes = (await db_session.scalars(select(MealPass).where(MealPass.individual_order_id == order_1_id))).all()
    assert len(passes) == 2
    assert all(p.status == "RESERVED" for p in passes)

    # Receipt endpoint works for APPROVED payments too
    rec_r = await client.get(
        f"/api/v1/payments/{pay_1_id}/receipt",
        headers={"Authorization": f"Bearer {stu_tok}"},
    )
    assert rec_r.status_code == 200
    assert rec_r.json()["utr_number"] == "436192837465"
