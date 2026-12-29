from datetime import timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.models import User
from app.services.mess_helpers import now_ist, today_ist


async def create_super_admin(db: AsyncSession) -> User:
    admin = User(
        role="SUPER_ADMIN",
        full_name="Test Super Admin",
        email="superadmin@messora.in",
        mobile_number="9999990000",
        username="testsuperadmin",
        password_hash=hash_password("Admin@1234"),
        is_active=True,
        is_mobile_verified=True,
    )
    db.add(admin)
    await db.commit()
    await db.refresh(admin)
    return admin


async def verify_email_otp(client: AsyncClient, email: str, purpose: str) -> str:
    send_res = await client.post("/api/v1/auth/email-otp/send", json={"email": email, "purpose": purpose})
    assert send_res.status_code == 200, send_res.text
    otp = send_res.headers["X-Dev-Email-OTP"]
    ver_res = await client.post(
        "/api/v1/auth/email-otp/verify",
        json={"email": email, "otp": otp, "purpose": purpose},
    )
    assert ver_res.status_code == 200, ver_res.text
    return ver_res.json()["email_verification_token"]


async def register_mess_via_api(
    client: AsyncClient,
    *,
    owner_name: str,
    owner_email: str,
    owner_mobile: str,
    mess_name: str,
    area: str,
    add_employees: bool = False,
    employees: list[dict] | None = None,
) -> dict:
    email_tok = await verify_email_otp(client, owner_email, "OWNER_REGISTER")
    resp = await client.post(
        "/api/v1/messes/register",
        json={
            "owner_full_name": owner_name,
            "owner_mobile": owner_mobile,
            "owner_email": owner_email,
            "email_verification_token": email_tok,
            "owner_password": "Owner@1234",
            "mess_name": mess_name,
            "category": "PRIVATE_STUDENT",
            "registered_address": f"Plot 1, {area}, Shirpur, Maharashtra",
            "area": area,
            "city": "Shirpur",
            "pincode": "425405",
            "description": f"Authentic meals at {mess_name}",
            "contact_phone": owner_mobile,
            "available_slots": ["BREAKFAST", "LUNCH", "DINNER"],
            "ownership_info": {"legal_owner": owner_name},
            "add_employees": add_employees,
            "employees": employees or [],
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def login_token(client: AsyncClient, identifier: str, password: str) -> str:
    resp = await client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


@pytest.mark.asyncio
async def test_mess_registration_approval_and_public_visibility(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)

    # Register Mess A -> starts as PENDING
    reg = await register_mess_via_api(
        client,
        owner_name="Owner One",
        owner_email="owner1@messora.in",
        owner_mobile="9800000001",
        mess_name="Shirpur Spice Mess",
        area="SVKM Gate",
    )
    mess_id = reg["user"]["mess_id"]
    assert reg["user"]["mess_status"] == "PENDING"

    # Zero-login marketplace MUST NOT expose PENDING messes
    public_list = await client.get("/api/v1/marketplace/messes")
    assert public_list.status_code == 200
    assert all(m["id"] != mess_id for m in public_list.json())

    # Super Admin approves mess
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    approve_resp = await client.post(
        f"/api/v1/admin/messes/{mess_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Verified Shirpur location"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "APPROVED"

    # Now publicly visible without login
    public_list_after = await client.get("/api/v1/marketplace/messes")
    assert public_list_after.status_code == 200
    assert any(m["id"] == mess_id and m["name"] == "Shirpur Spice Mess" for m in public_list_after.json())


@pytest.mark.asyncio
async def test_multi_tenant_isolation_blocks_cross_mess_access(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)

    reg_a = await register_mess_via_api(
        client,
        owner_name="Owner A",
        owner_email="ownera@messora.in",
        owner_mobile="9800000011",
        mess_name="Mess Alpha",
        area="Karwand Naka",
    )
    reg_b = await register_mess_via_api(
        client,
        owner_name="Owner B",
        owner_email="ownerb@messora.in",
        owner_mobile="9800000012",
        mess_name="Mess Beta",
        area="Main Road",
    )
    tok_a = reg_a["access_token"]
    tok_b = reg_b["access_token"]

    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    for mid in (reg_a["user"]["mess_id"], reg_b["user"]["mess_id"]):
        ap = await client.post(
            f"/api/v1/admin/messes/{mid}/approve",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"note": "Approved for isolation test"},
        )
        assert ap.status_code == 200

    # Owner B creates a menu item, a subscription plan, and an offline student
    item_b = await client.post(
        "/api/v1/owner/menu/items",
        headers={"Authorization": f"Bearer {tok_b}"},
        json={"name": "Beta Special Thali", "price": 90, "slot": "LUNCH", "diet_type": "VEG"},
    )
    assert item_b.status_code == 201
    item_b_id = item_b.json()["id"]

    plan_b = await client.post(
        "/api/v1/owner/plans",
        headers={"Authorization": f"Bearer {tok_b}"},
        json={
            "name": "Beta Monthly",
            "plan_type": "CALENDAR",
            "duration_days": 30,
            "included_slots": ["LUNCH", "DINNER"],
            "price": 2500,
        },
    )
    assert plan_b.status_code == 201
    plan_b_id = plan_b.json()["id"]

    stu_b = await client.post(
        "/api/v1/owner/students",
        headers={"Authorization": f"Bearer {tok_b}"},
        json={"full_name": "Beta Student", "mobile_number": "9811112222"},
    )
    assert stu_b.status_code == 201
    stu_b_id = stu_b.json()["id"]

    # Owner A tries to mutate Mess B's menu item, plan, and student -> MUST get 403
    r1 = await client.patch(
        f"/api/v1/owner/menu/items/{item_b_id}",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"price": 10},
    )
    assert r1.status_code == 403

    r2 = await client.patch(
        f"/api/v1/owner/plans/{plan_b_id}",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"is_active": False},
    )
    assert r2.status_code == 403

    r3 = await client.patch(
        f"/api/v1/owner/students/{stu_b_id}",
        headers={"Authorization": f"Bearer {tok_a}"},
        json={"status": "INACTIVE"},
    )
    assert r3.status_code == 403

    # Owner A's student list must NOT contain Beta Student
    list_a = await client.get("/api/v1/owner/students", headers={"Authorization": f"Bearer {tok_a}"})
    assert list_a.status_code == 200
    assert list_a.json() == []


@pytest.mark.asyncio
async def test_employee_rbac_and_immediate_revocation(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    reg = await register_mess_via_api(
        client,
        owner_name="Owner RBAC",
        owner_email="rbac@messora.in",
        owner_mobile="9800000021",
        mess_name="RBAC Kitchen",
        area="SVKM Gate",
        add_employees=True,
        employees=[
            {
                "full_name": "Ramesh Staff",
                "mobile_number": "9800000022",
                "username": "ramesh_staff",
                "password": "Staff@1234",
                "permissions": ["MANAGE_MENU"],
            }
        ],
    )
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    await client.post(
        f"/api/v1/admin/messes/{reg['user']['mess_id']}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"note": "Approved for RBAC test"},
    )
    owner_tok = reg["access_token"]
    emp_tok = await login_token(client, "ramesh_staff", "Staff@1234")

    # Employee with MANAGE_MENU CAN access menu, CANNOT access students or employees management
    ok_menu = await client.get("/api/v1/owner/menu", headers={"Authorization": f"Bearer {emp_tok}"})
    assert ok_menu.status_code == 200

    denied_students = await client.get("/api/v1/owner/students", headers={"Authorization": f"Bearer {emp_tok}"})
    assert denied_students.status_code == 403

    denied_emp = await client.get("/api/v1/owner/employees", headers={"Authorization": f"Bearer {emp_tok}"})
    assert denied_emp.status_code == 403

    # Owner fetches employee ID and removes MANAGE_MENU permission
    emps = await client.get("/api/v1/owner/employees", headers={"Authorization": f"Bearer {owner_tok}"})
    emp_id = emps.json()[0]["id"]

    rev_perm = await client.patch(
        f"/api/v1/owner/employees/{emp_id}/permissions",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"permissions": []},
    )
    assert rev_perm.status_code == 200

    # VERY NEXT API CALL with the SAME existing JWT is immediately blocked (live PostgreSQL check)
    blocked_menu = await client.get("/api/v1/owner/menu", headers={"Authorization": f"Bearer {emp_tok}"})
    assert blocked_menu.status_code == 403

    # Restore permission, then deactivate employee -> token_version++ immediately invalidates token (401)
    await client.patch(
        f"/api/v1/owner/employees/{emp_id}/permissions",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"permissions": ["MANAGE_MENU"]},
    )
    deact = await client.patch(
        f"/api/v1/owner/employees/{emp_id}/status",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"is_active": False},
    )
    assert deact.status_code == 200

    revoked_call = await client.get("/api/v1/owner/menu", headers={"Authorization": f"Bearer {emp_tok}"})
    assert revoked_call.status_code == 401


@pytest.mark.asyncio
async def test_hybrid_profile_updates_and_super_admin_change_request(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    reg = await register_mess_via_api(
        client,
        owner_name="Hybrid Owner",
        owner_email="hybrid@messora.in",
        owner_mobile="9800000031",
        mess_name="Original Mess Name",
        area="Nimzari Naka",
    )
    owner_tok = reg["access_token"]
    mess_id = reg["user"]["mess_id"]
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    await client.post(f"/api/v1/admin/messes/{mess_id}/approve", headers={"Authorization": f"Bearer {admin_tok}"})

    # Ordinary update applies immediately
    ord_resp = await client.patch(
        "/api/v1/owner/profile",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"description": "Freshly updated daily menu description!"},
    )
    assert ord_resp.status_code == 200

    # Attempting sensitive field on ordinary PATCH fails cleanly
    bad_ord = await client.patch(
        "/api/v1/owner/profile",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Bypassed Name"},
    )
    assert bad_ord.status_code == 400

    # Submit sensitive change request -> existing verified name stays live until Super Admin approves
    cr_resp = await client.post(
        "/api/v1/owner/profile/change-request",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"name": "Updated Verified Mess Name", "reason": "Rebranding"},
    )
    assert cr_resp.status_code == 201
    cr_id = cr_resp.json()["id"]

    public_before = await client.get("/api/v1/marketplace/messes")
    assert any(m["name"] == "Original Mess Name" for m in public_before.json())

    # Super Admin approves change request
    cr_app = await client.post(
        f"/api/v1/admin/change-requests/{cr_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"review_note": "Approved rebrand"},
    )
    assert cr_app.status_code == 200

    public_after = await client.get("/api/v1/marketplace/messes")
    assert any(m["name"] == "Updated Verified Mess Name" for m in public_after.json())


@pytest.mark.asyncio
async def test_policy_immutability_cap_and_cutoff_on_individual_orders(client: AsyncClient, db_session: AsyncSession):
    await create_super_admin(db_session)
    reg = await register_mess_via_api(
        client,
        owner_name="Policy Owner",
        owner_email="policy@messora.in",
        owner_mobile="9800000041",
        mess_name="Policy Mess",
        area="Near SVKM Gate",
    )
    owner_tok = reg["access_token"]
    mess_id = reg["user"]["mess_id"]
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")
    await client.post(f"/api/v1/admin/messes/{mess_id}/approve", headers={"Authorization": f"Bearer {admin_tok}"})

    tomorrow = today_ist() + timedelta(days=1)
    # Configure Lunch enabled (cap=2, price=80) and Breakfast cutoff already passed today (00:01)
    cfg_resp = await client.put(
        "/api/v1/owner/menu/individual-configs",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "configs": [
                {"slot": "BREAKFAST", "is_enabled": True, "price": 50, "daily_limit": 10, "cutoff_time": "00:01"},
                {"slot": "LUNCH", "is_enabled": True, "price": 80, "daily_limit": 2, "cutoff_time": "23:59"},
                {"slot": "DINNER", "is_enabled": False, "price": 70},
            ]
        },
    )
    assert cfg_resp.status_code == 200

    # Student registers
    karan_tok = await verify_email_otp(client, "karan@messora.in", "STUDENT_SIGNUP")
    stu_reg = await client.post(
        "/api/v1/auth/student/register",
        json={
            "full_name": "Karan Student",
            "mobile_number": "9800000099",
            "email": "karan@messora.in",
            "email_verification_token": karan_tok,
            "password": "Student@1234",
            "city": "Shirpur",
        },
    )
    assert stu_reg.status_code == 201
    stu_tok = stu_reg.json()["access_token"]

    # Ordering today's breakfast fails cutoff check (unless current IST time is literally 00:00)
    if now_ist().hour > 0 or now_ist().minute > 1:
        cutoff_fail = await client.post(
            "/api/v1/marketplace/individual-orders",
            headers={"Authorization": f"Bearer {stu_tok}"},
            json={
                "mess_id": mess_id,
                "meal_date": today_ist().isoformat(),
                "slot": "BREAKFAST",
                "quantity": 1,
                "policy_accepted": True,
            },
        )
        assert cutoff_fail.status_code == 400
        assert cutoff_fail.json()["error"]["code"] == "CUTOFF_PASSED"

    # Must accept policy
    no_pol = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "mess_id": mess_id,
            "meal_date": tomorrow.isoformat(),
            "slot": "LUNCH",
            "quantity": 1,
            "policy_accepted": False,
        },
    )
    assert no_pol.status_code == 400

    # Place valid order for quantity=2 (reaches cap=2), snapshots Policy v1
    order_ok = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "mess_id": mess_id,
            "meal_date": tomorrow.isoformat(),
            "slot": "LUNCH",
            "quantity": 2,
            "policy_accepted": True,
        },
    )
    assert order_ok.status_code == 201, order_ok.text
    order_data = order_ok.json()
    assert order_data["payment_status"] == "UNPAID"
    assert order_data["order_status"] == "PENDING_PAYMENT"
    assert Decimal(str(order_data["total_amount"])) == Decimal("160.00")
    assert order_data["policy_acceptance"]["policy_version"] == 1
    assert order_data["policy_acceptance"]["policy_snapshot"]["refund_rule"] == "FULL_REFUND"

    # Exceeding daily limit (2+1 > 2) fails cleanly with 409
    cap_fail = await client.post(
        "/api/v1/marketplace/individual-orders",
        headers={"Authorization": f"Bearer {stu_tok}"},
        json={
            "mess_id": mess_id,
            "meal_date": tomorrow.isoformat(),
            "slot": "LUNCH",
            "quantity": 1,
            "policy_accepted": True,
        },
    )
    assert cap_fail.status_code == 409

    # Owner publishes Policy v2 with NO_REFUND
    v2_resp = await client.post(
        "/api/v1/owner/policies",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "policy_type": "INDIVIDUAL_MEAL",
            "cancellation_allowed": False,
            "cancellation_deadline_hours": 0,
            "refund_rule": "NO_REFUND",
            "refund_percentage": 0,
            "custom_terms": "Strict no refund policy v2",
        },
    )
    assert v2_resp.status_code == 201
    assert v2_resp.json()["version_number"] == 2

    # Student's historical order MUST still reflect frozen v1 FULL_REFUND snapshot!
    my_order = await client.get(
        f"/api/v1/marketplace/my-orders/{order_data['id']}",
        headers={"Authorization": f"Bearer {stu_tok}"},
    )
    assert my_order.status_code == 200
    snap = my_order.json()["policy_acceptance"]
    assert snap["policy_version"] == 1
    assert snap["policy_snapshot"]["refund_rule"] == "FULL_REFUND"
    assert snap["policy_snapshot"]["cancellation_allowed"] is True
