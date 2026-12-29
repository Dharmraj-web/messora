import io
from datetime import timedelta

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.mess_helpers import today_ist
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token
from tests.test_messora_phases_4_to_6 import register_student, setup_approved_mess_with_plan


def _make_valid_png_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=(15, 61, 46))
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_owner_qr_upload_bank_isolation_and_mandatory_txn_id_with_note(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_a_tok, mess_a_id, plan_a_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="qr_owner_a@messora.in",
        owner_mobile="9744000001",
        mess_name="Sai QR Mess A",
    )
    owner_b_tok, mess_b_id, _plan_b_id = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="qr_owner_b@messora.in",
        owner_mobile="9744000002",
        mess_name="Krishna QR Mess B",
    )
    stu_tok = await register_student(client, "9744000003", "qr_student@messora.in")

    # Reject invalid non-image QR file
    bad_qr = await client.post(
        "/api/v1/owner/payment-qr",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        files={"file": ("not_image.txt", b"hello", "text/plain")},
    )
    assert bad_qr.status_code == 400

    # Owner A uploads valid PNG UPI QR + saves private bank details
    png_bytes = _make_valid_png_bytes()
    qr_a_res = await client.post(
        "/api/v1/owner/payment-qr",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        files={"file": ("sai_qr.png", png_bytes, "image/png")},
    )
    assert qr_a_res.status_code == 200, qr_a_res.text
    qr_a_url = qr_a_res.json()["upi_qr_url"]
    assert qr_a_url.startswith("/uploads/")
    assert "?v=" in qr_a_url

    # Replacing QR produces a different cache-busted ?v= URL
    qr_a_replace = await client.post(
        "/api/v1/owner/payment-qr",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        files={"file": ("sai_qr_2.png", png_bytes, "image/png")},
    )
    assert qr_a_replace.status_code == 200
    assert qr_a_replace.json()["upi_qr_url"] != qr_a_url
    assert "?v=" in qr_a_replace.json()["upi_qr_url"]
    qr_a_url = qr_a_replace.json()["upi_qr_url"]

    bank_a_res = await client.patch(
        "/api/v1/owner/payment-details",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        json={
            "upi_id": "saiqr@okicici",
            "bank_account_holder": "Rajeshwar Mahajan",
            "bank_name": "State Bank of India",
            "bank_account_number": "12345678901234",
            "bank_ifsc": "sbin0001234",
        },
    )
    assert bank_a_res.status_code == 200, bank_a_res.text
    assert bank_a_res.json()["bank_ifsc"] == "SBIN0001234"

    # Owner B uploads a DIFFERENT QR (or no QR) and has own individual config
    qr_b_res = await client.post(
        "/api/v1/owner/payment-qr",
        headers={"Authorization": f"Bearer {owner_b_tok}"},
        files={"file": ("krishna_qr.png", png_bytes, "image/png")},
    )
    assert qr_b_res.status_code == 200
    qr_b_url = qr_b_res.json()["upi_qr_url"]
    assert qr_b_url != qr_a_url

    # Configure lunch items on Mess A & Mess B
    for tok in (owner_a_tok, owner_b_tok):
        assert (
            await client.put(
                "/api/v1/owner/menu/individual-configs",
                headers={"Authorization": f"Bearer {tok}"},
                json={"configs": [{"slot": "LUNCH", "is_enabled": True, "price": 80, "daily_limit": 20}]},
            )
        ).status_code == 200

    meal_day = (today_ist() + timedelta(days=1)).isoformat()

    # Order 1 on Mess A (₹160), Order 2 on Mess A (₹80), Order 3 on Mess B (₹80)
    o_a1 = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_a_id, "meal_date": meal_day, "slot": "LUNCH", "quantity": 2, "policy_accepted": True},
    )
    o_a2 = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_a_id, "meal_date": meal_day, "slot": "LUNCH", "quantity": 1, "policy_accepted": True},
    )
    o_b1 = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"mess_id": mess_b_id, "meal_date": meal_day, "slot": "LUNCH", "quantity": 1, "policy_accepted": True},
    )
    assert o_a1.status_code == 201 and o_a2.status_code == 201 and o_b1.status_code == 201

    # Public marketplace listing & checkout responses NEVER leak Mess A's raw bank_account_number
    pub_res = await client.get("/api/v1/marketplace/messes?city=Shirpur")
    assert pub_res.status_code == 200
    assert "12345678901234" not in pub_res.text

    # Initiate UPI_DIRECT on Mess A and Mess B -> each receives strictly its OWN QR URL
    init_a1 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": o_a1.json()["id"], "payment_method": "UPI_DIRECT"},
    )
    assert init_a1.status_code == 200, init_a1.text
    assert init_a1.json()["upi_qr_url"] == qr_a_url
    assert init_a1.json()["upi_id"] == "saiqr@okicici"
    assert "12345678901234" not in init_a1.text
    pay_a1_id = init_a1.json()["payment_id"]

    init_b1 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": o_b1.json()["id"], "payment_method": "UPI_DIRECT"},
    )
    assert init_b1.status_code == 200
    assert init_b1.json()["upi_qr_url"] == qr_b_url
    assert init_b1.json()["upi_qr_url"] != qr_a_url

    # Empty / whitespace / short Transaction ID rejected with 400 TRANSACTION_ID_REQUIRED
    for bad_txn in ("", "   ", "12345"):
        r_bad = await client.post(
            f"/api/v1/payments/{pay_a1_id}/submit-utr",
            headers={"Authorization": f"Bearer {stu_tok}"},
            json={"utr_number": bad_txn, "note": "Should fail"},
        )
        assert r_bad.status_code == 400
        assert r_bad.json()["error"]["code"] == "TRANSACTION_ID_REQUIRED"

    # Valid Transaction ID + Optional Note accepted & generates exact owner_message
    sub_a1 = await client.post(
        f"/api/v1/payments/{pay_a1_id}/submit-utr",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"utr_number": "t2412 2900 1122", "note": "Room 204, Hostel B"},
    )
    assert sub_a1.status_code == 200, sub_a1.text
    assert sub_a1.json()["utr_number"] == "T241229001122"
    assert sub_a1.json()["student_note"] == "Room 204, Hostel B"
    assert sub_a1.json()["owner_message"] == "Student Tester has done the payment of ₹160"

    # Valid Transaction ID + empty/null Note ALSO accepted cleanly
    init_a2 = await client.post(
        "/api/v1/payments/initiate",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"target_type": "INDIVIDUAL_MEAL", "target_id": o_a2.json()["id"], "payment_method": "UPI_DIRECT"},
    )
    pay_a2_id = init_a2.json()["payment_id"]
    sub_a2 = await client.post(
        f"/api/v1/payments/{pay_a2_id}/submit-utr",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"utr_number": "436199887766", "note": None},
    )
    assert sub_a2.status_code == 200
    assert sub_a2.json()["student_note"] is None
    assert sub_a2.json()["owner_message"] == "Student Tester has done the payment of ₹80"

    # Duplicate Transaction ID on Mess B returns 409 DUPLICATE_UTR
    dup_b1 = await client.post(
        f"/api/v1/payments/{init_b1.json()['payment_id']}/submit-utr",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={"utr_number": "T241229001122"},
    )
    assert dup_b1.status_code == 409
    assert dup_b1.json()["error"]["code"] == "DUPLICATE_UTR"

    # Owner A pending queue shows exact owner_message, Transaction ID, and student_note
    q_a = await client.get("/api/v1/owner/payments/pending", headers={"Authorization": f"Bearer {owner_a_tok}"})
    assert q_a.status_code == 200
    items = {item["id"]: item for item in q_a.json()}
    assert items[pay_a1_id]["owner_message"] == "Student Tester has done the payment of ₹160"
    assert items[pay_a1_id]["student_note"] == "Room 204, Hostel B"
    assert items[pay_a1_id]["utr_number"] == "T241229001122"
    assert items[pay_a2_id]["student_note"] is None

    # Cross-mess Owner B cannot approve Mess A's payment (403)
    cross_approve = await client.post(
        f"/api/v1/owner/payments/{pay_a1_id}/approve",
        headers={"Authorization": f"Bearer {owner_b_tok}"},
    )
    assert cross_approve.status_code == 403
