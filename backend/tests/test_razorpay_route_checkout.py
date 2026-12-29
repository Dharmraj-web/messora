import hashlib
import hmac
import json
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import MealPass, Mess, Payment, Subscription
from app.services.mess_helpers import today_ist
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token
from tests.test_messora_phases_4_to_6 import (
    register_student,
    setup_approved_mess_with_plan,
    sign_razorpay_payment,
    sign_razorpay_webhook,
)


@pytest.mark.asyncio
async def test_razorpay_upi_price_lock_hmac_verify_and_webhook_idempotency(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner_tok, mess_id, plan_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="rzp_sub@messora.in",
        owner_mobile="9755000001",
        mess_name="Razorpay Subscription Mess",
    )
    stu_tok = await register_student(client, "9755000002", "rzp_student@messora.in")

    # Request + approve subscription (₹2,400 = 240,000 paise)
    sub_r = await client.post(
        "/api/v1/student/subscriptions/request",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_id, "plan_id": plan_id, "policy_accepted": True},
    )
    assert sub_r.status_code == 201
    sub_id = sub_r.json()["id"]
    assert (
        await client.post(
            f"/api/v1/owner/subscriptions/{sub_id}/approve",
            headers={"Authorization": f"Bearer {owner_tok}"},
        )
    ).status_code == 200

    # 1. Server-side price lock ignores bogus client amount=1
    init_r = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "target_type": "SUBSCRIPTION",
            "target_id": sub_id,
            "payment_method": "RAZORPAY_UPI",
            "amount": 1,
        },
    )
    assert init_r.status_code == 200, init_r.text
    body = init_r.json()
    assert body["amount_paise"] == 240000
    assert body["platform_fee_paise"] == 4800  # 2%
    assert body["mess_share_paise"] == 235200
    assert body["status"] == "PENDING_ORDER"
    rzp_order_id = body["razorpay_order_id"]

    # 2. Tampered HMAC signature on /razorpay/verify -> 400 and FAILED
    bad_ver = await client.post(
        "/api/v1/payments/razorpay/verify",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "razorpay_order_id": rzp_order_id,
            "razorpay_payment_id": "pay_bad_001",
            "razorpay_signature": "f" * 64,
        },
    )
    assert bad_ver.status_code == 400
    assert bad_ver.json()["error"]["code"] == "INVALID_PAYMENT_SIGNATURE"

    # Re-initiate a clean order for individual meal to test payment.failed & idempotent webhook capture
    assert (
        await client.put(
            "/api/v1/owner/menu/individual-configs",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={"configs": [{"slot": "LUNCH", "is_enabled": True, "price": 80, "daily_limit": 25}]},
        )
    ).status_code == 200
    meal_day = (today_ist() + timedelta(days=1)).isoformat()
    ord_r = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "mess_id": mess_id,
            "meal_date": meal_day,
            "slot": "LUNCH",
            "quantity": 1,
            "policy_accepted": True,
        },
    )
    assert ord_r.status_code == 201
    order_id = ord_r.json()["id"]

    ord_init = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": order_id, "payment_method": "RAZORPAY_UPI"},
    )
    assert ord_init.status_code == 200
    ord_rzp_id = ord_init.json()["razorpay_order_id"]

    # Invalid webhook signature -> 400
    bad_wh = await client.post(
        "/api/v1/payments/razorpay/webhook",
        headers={"X-Razorpay-Signature": "0" * 64, "Content-Type": "application/json"},
        content=b'{"event":"payment.captured"}',
    )
    assert bad_wh.status_code == 400

    # Valid payment.failed webhook marks FAILED without activating pass
    fail_bytes = json.dumps(
        {
            "event": "payment.failed",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_fail_01",
                        "order_id": ord_rzp_id,
                        "error_description": "UPI PIN declined",
                    }
                }
            },
        }
    ).encode("utf-8")
    fail_wh = await client.post(
        "/api/v1/payments/razorpay/webhook",
        headers={"X-Razorpay-Signature": sign_razorpay_webhook(fail_bytes), "Content-Type": "application/json"},
        content=fail_bytes,
    )
    assert fail_wh.status_code == 200
    assert (await db_session.scalars(select(MealPass).where(MealPass.individual_order_id == order_id))).all() == []

    # Valid payment.captured webhook activates pass; duplicate webhook stays idempotent
    cap_bytes = json.dumps(
        {
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"id": "pay_cap_01", "order_id": ord_rzp_id}}},
        }
    ).encode("utf-8")
    cap_sig = sign_razorpay_webhook(cap_bytes)
    wh1 = await client.post(
        "/api/v1/payments/razorpay/webhook",
        headers={"X-Razorpay-Signature": cap_sig, "Content-Type": "application/json"},
        content=cap_bytes,
    )
    assert wh1.status_code == 200
    assert wh1.json()["status"] == "APPROVED"

    wh2 = await client.post(
        "/api/v1/payments/razorpay/webhook",
        headers={"X-Razorpay-Signature": cap_sig, "Content-Type": "application/json"},
        content=cap_bytes,
    )
    assert wh2.status_code == 200
    assert wh2.json()["idempotent"] is True

    passes = (await db_session.scalars(select(MealPass).where(MealPass.individual_order_id == order_id))).all()
    assert len(passes) == 1

    # Also verify client /razorpay/verify returns 200 idempotently if webhook captured first
    after_wh_verify = await client.post(
        "/api/v1/payments/razorpay/verify",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "razorpay_order_id": ord_rzp_id,
            "razorpay_payment_id": "pay_cap_01",
            "razorpay_signature": sign_razorpay_payment(ord_rzp_id, "pay_cap_01"),
        },
    )
    assert after_wh_verify.status_code == 200
    assert after_wh_verify.json()["already_verified"] is True

    # Fresh subscription verify activates cleanly via HMAC signature
    sub_init_2 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "SUBSCRIPTION", "target_id": sub_id, "payment_method": "RAZORPAY_UPI"},
    )
    rzp_order_2 = sub_init_2.json()["razorpay_order_id"]
    ver_ok = await client.post(
        "/api/v1/payments/razorpay/verify",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "razorpay_order_id": rzp_order_2,
            "razorpay_payment_id": "pay_sub_ok_01",
            "razorpay_signature": sign_razorpay_payment(rzp_order_2, "pay_sub_ok_01"),
        },
    )
    assert ver_ok.status_code == 200, ver_ok.text
    assert ver_ok.json()["status"] == "APPROVED"

    sub_row = await db_session.scalar(select(Subscription).where(Subscription.id == sub_id))
    assert sub_row is not None and sub_row.subscription_status == "ACTIVE"


@pytest.mark.asyncio
async def test_razorpay_route_transfers_attached_only_when_enabled_and_verified(
    client: AsyncClient, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    owner_tok, mess_id, _plan_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="route_owner@messora.in",
        owner_mobile="9755100001",
        mess_name="Route Split Mess",
    )
    stu_tok = await register_student(client, "9755100002", "route_stu@messora.in")

    assert (
        await client.put(
            "/api/v1/owner/menu/individual-configs",
            headers={"Authorization": f"Bearer {owner_tok}"},
            json={"configs": [{"slot": "LUNCH", "is_enabled": True, "price": 80, "daily_limit": 25}]},
        )
    ).status_code == 200
    meal_day = (today_ist() + timedelta(days=1)).isoformat()
    ord_r = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "mess_id": mess_id,
            "meal_date": meal_day,
            "slot": "LUNCH",
            "quantity": 2,
            "policy_accepted": True,
        },
    )
    assert ord_r.status_code == 201
    order_id = ord_r.json()["id"]  # ₹160 = 16,000 paise -> 2% fee = 320, mess_share = 15,680

    captured_payloads: list[dict] = []

    class FakeOrderApi:
        def create(self, data=None, **kwargs):
            payload = data if data is not None else kwargs
            captured_payloads.append(payload)
            idx = len(captured_payloads)
            resp = {"id": f"order_sdk_{idx}", **payload}
            if "transfers" in payload:
                resp["transfers"] = [{"id": f"trf_sdk_{idx}"}]
            return resp

    class FakeRazorpayClient:
        def __init__(self, auth=None):
            self.order = FakeOrderApi()

    import razorpay

    monkeypatch.setattr(razorpay, "Client", FakeRazorpayClient)
    monkeypatch.setattr(get_settings(), "PAYMENT_PROVIDER", "razorpay")
    monkeypatch.setattr(get_settings(), "PLATFORM_COMMISSION_PERCENT", 2.0)

    # 1. RAZORPAY_ROUTE_ENABLED=False -> NO transfers attached
    monkeypatch.setattr(get_settings(), "RAZORPAY_ROUTE_ENABLED", False)
    r1 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": order_id, "payment_method": "RAZORPAY_UPI"},
    )
    assert r1.status_code == 200
    assert r1.json()["route_transfer_attached"] is False
    assert "transfers" not in captured_payloads[-1]

    # 2. RAZORPAY_ROUTE_ENABLED=True, but mess still LEDGER_MANUAL/PENDING_SETUP -> NO transfers attached
    monkeypatch.setattr(get_settings(), "RAZORPAY_ROUTE_ENABLED", True)
    r2 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": order_id, "payment_method": "RAZORPAY_UPI"},
    )
    assert r2.status_code == 200
    assert r2.json()["route_transfer_attached"] is False
    assert "transfers" not in captured_payloads[-1]

    # 3. Super Admin configures ROUTE_LINKED + VERIFIED + acc_TestRoute001
    payout_up = await client.patch(
        f"/api/v1/admin/messes/{mess_id}/payout",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "payout_mode": "ROUTE_LINKED",
            "payout_status": "VERIFIED",
            "razorpay_account_id": "acc_TestRoute001",
            "settlement_bank_ref": "HDFC •••• 4321",
        },
    )
    assert payout_up.status_code == 200, payout_up.text
    assert payout_up.json()["payout_mode"] == "ROUTE_LINKED"
    assert payout_up.json()["razorpay_account_id"] == "acc_TestRoute001"

    # Owner settings exposes read-only payout fields cleanly
    own_prof = await client.get("/api/v1/owner/profile", headers={"Authorization": f"Bearer {owner_tok}"})
    assert own_prof.status_code == 200
    assert own_prof.json()["mess"]["payout_mode"] == "ROUTE_LINKED"
    assert own_prof.json()["mess"]["settlement_bank_ref"] == "HDFC •••• 4321"

    # Now initiate attaches exact split transfer (16000 - 320 = 15680 paise)
    r3 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": order_id, "payment_method": "RAZORPAY_UPI"},
    )
    assert r3.status_code == 200, r3.text
    b3 = r3.json()
    assert b3["route_transfer_attached"] is True
    assert captured_payloads[-1]["transfers"] == [
        {"account": "acc_TestRoute001", "amount": 15680, "currency": "INR", "on_hold": 0}
    ]
    pay_row = await db_session.scalar(select(Payment).where(Payment.id == b3["payment_id"]))
    assert pay_row is not None
    assert pay_row.razorpay_transfer_id == "trf_sdk_3"
    assert pay_row.platform_fee_paise == 320
    assert pay_row.mess_share_paise == 15680
