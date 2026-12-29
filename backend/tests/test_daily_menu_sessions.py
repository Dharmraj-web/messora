from datetime import timedelta
import io
from pathlib import Path
import uuid

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import AuditLog, DailyMenu
from app.services.cache_service import get_cached_public_messes, set_cached_public_messes
from app.services.mess_helpers import today_ist
from tests.test_messora_phases_0_to_3 import create_super_admin, login_token
from tests.test_messora_phases_4_to_6 import setup_approved_mess_with_plan


def _make_jpeg_bytes(width: int = 1600, height: int = 1200, color: tuple[int, int, int] = (21, 128, 61)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=color)
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _resolve_local_upload_path(asset_url: str) -> Path:
    clean_rel = asset_url.split("?", 1)[0][len("/uploads/") :].lstrip("/")
    return Path(get_settings().UPLOAD_DIR).resolve() / clean_rel


@pytest.mark.asyncio
async def test_daily_menu_morning_evening_upsert_validation_and_photo(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_a_tok, mess_a_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="menu_owner_a@messora.in",
        owner_mobile="9777000001",
        mess_name="Menu Mess A",
    )
    await client.post(
        f"/api/v1/admin/messes/{mess_a_id}/plan",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"plan_tier": "PRO", "billing_cycle": "MONTHLY"},
    )
    owner_b_tok, _mess_b_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="menu_owner_b@messora.in",
        owner_mobile="9777000002",
        mess_name="Menu Mess B",
    )

    today_str = today_ist().isoformat()

    # 1. Invalid timing (closing <= opening) rejected cleanly
    bad_time = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        data={
            "menu_date": today_str,
            "session_type": "MORNING",
            "dishes_text": "Dal Tadka, 4 Chapati, Rice",
            "opening_time": "14:30",
            "closing_time": "12:00",
        },
    )
    assert bad_time.status_code == 400
    assert bad_time.json()["error"]["code"] == "INVALID_TIMING"

    # 2. Non-image upload rejected
    bad_file = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        data={
            "menu_date": today_str,
            "session_type": "MORNING",
            "dishes_text": "Dal Tadka, 4 Chapati, Rice",
            "opening_time": "12:00",
            "closing_time": "14:30",
        },
        files={"photo": ("menu.txt", b"not an image", "text/plain")},
    )
    assert bad_file.status_code == 400
    assert bad_file.json()["error"]["code"] == "INVALID_FILE_TYPE"

    # 3. Oversized (> 5 MB) upload rejected
    oversized = b"\xff\xd8\xff" + (b"0" * (5 * 1024 * 1024 + 1024))
    big_file = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        data={
            "menu_date": today_str,
            "session_type": "MORNING",
            "dishes_text": "Dal Tadka, 4 Chapati, Rice",
            "opening_time": "12:00",
            "closing_time": "14:30",
        },
        files={"photo": ("huge.jpg", oversized, "image/jpeg")},
    )
    assert big_file.status_code == 413
    assert big_file.json()["error"]["code"] == "FILE_TOO_LARGE"

    # 4. Publish MORNING menu WITH high-res JPEG -> compressed to <= 1080px WebP + short URL stored
    morn_1 = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        data={
            "menu_date": today_str,
            "session_type": "MORNING",
            "dishes_text": "Dal Tadka, Paneer Masala, 4 Chapati, Jeera Rice",
            "opening_time": "12:00",
            "closing_time": "14:30",
        },
        files={"photo": ("lunch.jpg", _make_jpeg_bytes(1600, 1200), "image/jpeg")},
    )
    assert morn_1.status_code == 200, morn_1.text
    morn_1_json = morn_1.json()
    assert morn_1_json["session_type"] == "MORNING"
    assert morn_1_json["dishes_text"] == "Dal Tadka, Paneer Masala, 4 Chapati, Jeera Rice"
    assert morn_1_json["opening_time"] == "12:00"
    assert morn_1_json["closing_time"] == "14:30"
    assert morn_1_json["photo_url"].startswith("/uploads/")
    assert morn_1_json["photo_url"].split("?")[0].endswith(".webp")
    assert "data:image" not in morn_1_json["photo_url"]
    morning_id = morn_1_json["id"]

    # 5. Update MORNING menu again (JSON, no photo) -> updates cleanly in place, ZERO duplicates
    morn_2 = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        json={
            "menu_date": today_str,
            "session_type": "MORNING",
            "dishes_text": "Dal Fry, Bhindi Masala, 4 Chapati, Jeera Rice, Chaas",
            "opening_time": "11:45",
            "closing_time": "14:45",
        },
    )
    assert morn_2.status_code == 200, morn_2.text
    assert morn_2.json()["id"] == morning_id
    assert morn_2.json()["dishes_text"] == "Dal Fry, Bhindi Masala, 4 Chapati, Jeera Rice, Chaas"
    assert morn_2.json()["photo_url"] == morn_1_json["photo_url"]

    # 6. Publish EVENING menu WITHOUT photo -> photo_url is null
    eve_res = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        json={
            "menu_date": today_str,
            "session_type": "EVENING",
            "dishes_text": "Aloo Gobi, Dal Tadka, 4 Bhakri, Khichdi",
            "opening_time": "19:30",
            "closing_time": "22:00",
        },
    )
    assert eve_res.status_code == 200, eve_res.text
    assert eve_res.json()["session_type"] == "EVENING"
    assert eve_res.json()["photo_url"] is None

    # Confirm strictly 2 rows for (mess_a_id, today) in DB (no duplicates on upsert)
    row_count = await db_session.scalar(
        select(func.count(DailyMenu.id)).where(
            DailyMenu.mess_id == uuid.UUID(mess_a_id),
            DailyMenu.menu_date == today_ist(),
        )
    )
    assert row_count == 2

    # 7. Public endpoint GET /api/v1/messes/{mess_id}/menu/today returns updated MORNING & EVENING without login
    pub_today = await client.get(f"/api/v1/messes/{mess_a_id}/menu/today")
    assert pub_today.status_code == 200, pub_today.text
    pub_data = pub_today.json()
    assert pub_data["morning"]["dishes_text"] == "Dal Fry, Bhindi Masala, 4 Chapati, Jeera Rice, Chaas"
    assert pub_data["morning"]["opening_time"] == "11:45"
    assert pub_data["morning"]["closing_time"] == "14:45"
    assert pub_data["morning"]["photo_url"] == morn_1_json["photo_url"]
    assert pub_data["evening"]["dishes_text"] == "Aloo Gobi, Dal Tadka, 4 Bhakri, Khichdi"
    assert pub_data["evening"]["photo_url"] is None

    # Optional menu_date query param works cleanly (e.g., tomorrow returns empty)
    tomorrow = (today_ist() + timedelta(days=1)).isoformat()
    pub_tmrw = await client.get(f"/api/v1/messes/{mess_a_id}/menu/today?menu_date={tomorrow}")
    assert pub_tmrw.status_code == 200
    assert pub_tmrw.json()["morning"] is None
    assert pub_tmrw.json()["evening"] is None

    # 8. Cross-mess isolation: Mess Owner B cannot delete Mess A's photo
    cross_del = await client.delete(
        f"/api/v1/owner/menu/daily/{morning_id}/photo",
        headers={"Authorization": f"Bearer {owner_b_tok}"},
    )
    assert cross_del.status_code == 403

    # Owner A removes MORNING photo -> cleared in DB & public API returns photo_url: null
    own_del = await client.delete(
        f"/api/v1/owner/menu/daily/{morning_id}/photo",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
    )
    assert own_del.status_code == 200
    assert own_del.json()["photo_url"] is None

    pub_after_del = await client.get(f"/api/v1/messes/{mess_a_id}/menu/today")
    assert pub_after_del.status_code == 200
    assert pub_after_del.json()["morning"]["photo_url"] is None


@pytest.mark.asyncio
async def test_daily_menu_patch_photo_replace_delete_cache_audit_and_rbac(
    client: AsyncClient, db_session: AsyncSession
):
    await create_super_admin(db_session)
    admin_tok = await login_token(client, "superadmin@messora.in", "Admin@1234")

    owner_a_tok, mess_a_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="menu_crud_a@messora.in",
        owner_mobile="9777000101",
        mess_name="Menu CRUD Mess A",
        employees=[
            {
                "full_name": "Menu Chef Staff",
                "mobile_number": "9777000102",
                "username": "menu_chef_a",
                "password": "Staff@1234",
                "permissions": ["MANAGE_MENU"],
            },
            {
                "full_name": "Cashier Only Staff",
                "mobile_number": "9777000103",
                "username": "cashier_only_a",
                "password": "Staff@1234",
                "permissions": ["MANAGE_PAYMENTS"],
            },
        ],
    )
    await client.post(
        f"/api/v1/admin/messes/{mess_a_id}/plan",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"plan_tier": "PRO", "billing_cycle": "MONTHLY"},
    )
    owner_b_tok, _mess_b_id, _ = await setup_approved_mess_with_plan(
        client,
        db_session,
        admin_tok=admin_tok,
        owner_email="menu_crud_b@messora.in",
        owner_mobile="9777000201",
        mess_name="Menu CRUD Mess B",
    )

    chef_tok = await login_token(client, "menu_chef_a", "Staff@1234")
    cashier_tok = await login_token(client, "cashier_only_a", "Staff@1234")

    today_str = today_ist().isoformat()
    created = await client.post(
        "/api/v1/owner/menu/daily",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        data={
            "menu_date": today_str,
            "session_type": "MORNING",
            "dishes_text": "Poha, Aloo Paratha, Curd, Pickle",
            "opening_time": "11:30",
            "closing_time": "14:00",
        },
        files={"photo": ("plate1.jpg", _make_jpeg_bytes(1200, 900, (21, 128, 61)), "image/jpeg")},
    )
    assert created.status_code == 200, created.text
    menu_id = created.json()["id"]
    photo_1 = created.json()["photo_url"]
    assert photo_1 and "?v=" in photo_1
    photo_1_path = _resolve_local_upload_path(photo_1)
    assert photo_1_path.is_file()

    # Cross-mess owner CANNOT PATCH, PUT, or DELETE Mess A's daily menu
    for method in ("patch", "put", "delete"):
        kwargs = {"json": {"dishes_text": "Hacked Menu"}} if method != "delete" else {}
        resp = await getattr(client, method)(
            f"/api/v1/owner/menu/daily/{menu_id}",
            headers={"Authorization": f"Bearer {owner_b_tok}"},
            **kwargs,
        )
        assert resp.status_code == 403

    # Employee WITHOUT MANAGE_MENU gets 403 on PATCH and DELETE
    no_perm_patch = await client.patch(
        f"/api/v1/owner/menu/daily/{menu_id}",
        headers={"Authorization": f"Bearer {cashier_tok}"},
        json={"dishes_text": "Unauthorized Dish"},
    )
    assert no_perm_patch.status_code == 403

    no_perm_del = await client.delete(
        f"/api/v1/owner/menu/daily/{menu_id}",
        headers={"Authorization": f"Bearer {cashier_tok}"},
    )
    assert no_perm_del.status_code == 403

    # Invalid timing update rejected cleanly
    bad_timing = await client.patch(
        f"/api/v1/owner/menu/daily/{menu_id}",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        json={"opening_time": "15:00", "closing_time": "14:00"},
    )
    assert bad_timing.status_code == 400
    assert bad_timing.json()["error"]["code"] == "INVALID_TIMING"

    # Seed TTL cache sentinel to confirm mutation invalidates it
    set_cached_public_messes(("sentinel", mess_a_id), [{"id": mess_a_id}])
    assert get_cached_public_messes(("sentinel", mess_a_id)) is not None

    # Permitted Employee (MANAGE_MENU) updates dishes + timings + replaces photo
    patched = await client.patch(
        f"/api/v1/owner/menu/daily/{menu_id}",
        headers={"Authorization": f"Bearer {chef_tok}"},
        data={
            "dishes_text": "Paneer Butter Masala, 4 Butter Roti, Jeera Rice, Gulab Jamun",
            "opening_time": "12:00",
            "closing_time": "15:00",
        },
        files={"photo": ("plate2.jpg", _make_jpeg_bytes(1000, 800, (245, 158, 11)), "image/jpeg")},
    )
    assert patched.status_code == 200, patched.text
    patched_json = patched.json()
    assert patched_json["dishes_text"] == "Paneer Butter Masala, 4 Butter Roti, Jeera Rice, Gulab Jamun"
    assert patched_json["opening_time"] == "12:00"
    assert patched_json["closing_time"] == "15:00"
    photo_2 = patched_json["photo_url"]
    assert photo_2 and photo_2 != photo_1 and "?v=" in photo_2
    assert photo_1.split("?v=")[1] != photo_2.split("?v=")[1]
    assert not photo_1_path.exists()
    photo_2_path = _resolve_local_upload_path(photo_2)
    assert photo_2_path.is_file()
    assert get_cached_public_messes(("sentinel", mess_a_id)) is None

    # Remove ONLY photo via DELETE .../photo while preserving dishes and timings
    photo_removed = await client.delete(
        f"/api/v1/owner/menu/daily/{menu_id}/photo",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
    )
    assert photo_removed.status_code == 200, photo_removed.text
    assert photo_removed.json()["photo_url"] is None
    assert photo_removed.json()["dishes_text"] == "Paneer Butter Masala, 4 Butter Roti, Jeera Rice, Gulab Jamun"
    assert photo_removed.json()["opening_time"] == "12:00"
    assert photo_removed.json()["closing_time"] == "15:00"
    assert not photo_2_path.exists()

    # Upload a fresh photo via PUT, then delete entire daily menu entry -> removes file, row & invalidates cache
    put_with_photo = await client.put(
        f"/api/v1/owner/menu/daily/{menu_id}",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
        data={"dishes_text": "Special Thali Night"},
        files={"photo": ("plate3.jpg", _make_jpeg_bytes(900, 900, (15, 61, 46)), "image/jpeg")},
    )
    assert put_with_photo.status_code == 200, put_with_photo.text
    photo_3 = put_with_photo.json()["photo_url"]
    photo_3_path = _resolve_local_upload_path(photo_3)
    assert photo_3_path.is_file()

    set_cached_public_messes(("sentinel_del", mess_a_id), [{"id": mess_a_id}])
    deleted = await client.delete(
        f"/api/v1/owner/menu/daily/{menu_id}",
        headers={"Authorization": f"Bearer {chef_tok}"},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] is True
    assert not photo_3_path.exists()
    assert get_cached_public_messes(("sentinel_del", mess_a_id)) is None

    # Public endpoint GET /messes/{mess_id}/menu/today no longer returns the deleted menu
    pub_after = await client.get(f"/api/v1/messes/{mess_a_id}/menu/today")
    assert pub_after.status_code == 200
    assert pub_after.json()["morning"] is None

    # Nonexistent ID returns 404
    missing = await client.delete(
        f"/api/v1/owner/menu/daily/{uuid.uuid4()}",
        headers={"Authorization": f"Bearer {owner_a_tok}"},
    )
    assert missing.status_code == 404

    # Audit logs recorded update and delete with actor role, mess_id & menu metadata
    audit_actions = (
        await db_session.scalars(
            select(AuditLog).where(
                AuditLog.mess_id == uuid.UUID(mess_a_id),
                AuditLog.entity_type == "DAILY_MENU",
                AuditLog.entity_id == str(menu_id),
            )
        )
    ).all()
    action_names = {a.action for a in audit_actions}
    assert "DAILY_MENU_UPDATED" in action_names
    assert "DAILY_MENU_PHOTO_REMOVED" in action_names
    assert "DAILY_MENU_DELETED" in action_names
    del_log = next(a for a in audit_actions if a.action == "DAILY_MENU_DELETED")
    assert del_log.actor_role == "MESS_EMPLOYEE"
    assert del_log.before_data["menu_id"] == str(menu_id)
    assert del_log.before_data["session_type"] == "MORNING"
    assert del_log.before_data["menu_date"] == today_str
