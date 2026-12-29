from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_db, require_mess_permission
from app.core.errors import AppError
from app.db.models import DailyMenu, IndividualMealConfig, MealSchedule, MenuItem, MenuWatchSubscription
from app.schemas.operations import (
    DailyMenuOut,
    DailyMenuUpsertRequest,
    IndividualMealConfigsUpdateRequest,
    MealSchedulesUpdateRequest,
    MenuItemCreateRequest,
    MenuItemOut,
    MenuItemUpdateRequest,
)
from app.services.audit import record_audit_log
from app.services.cache_service import invalidate_public_mess_cache
from app.services.mess_helpers import now_ist, today_ist
from app.services.notifications import send_notification
from app.services.plan_service import is_pro_active, require_pro
from app.services.storage_service import (
    delete_stored_asset_if_applicable,
    save_daily_menu_photo,
)

router = APIRouter(prefix="/owner/menu", tags=["Owner Menu & Pricing"])

_TIME_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_SESSION_TO_SLOT = {"MORNING": "BREAKFAST", "AFTERNOON": "LUNCH", "EVENING": "DINNER"}
_SLOT_TO_SESSION = {"BREAKFAST": "MORNING", "LUNCH": "AFTERNOON", "DINNER": "EVENING"}
_VALID_MENU_STATUSES = {"DRAFT", "PUBLISHED", "CLOSED"}


def _serialize_daily_menu(d: DailyMenu) -> DailyMenuOut:
    rem: Optional[int] = None
    if d.max_plates is not None:
        rem = max(0, int(d.max_plates) - int(getattr(d, "booked_plates", 0) or 0))
    return DailyMenuOut(
        id=d.id,
        mess_id=d.mess_id,
        menu_date=d.menu_date,
        slot=d.slot,
        session_type=d.session_type or _SLOT_TO_SESSION.get(d.slot),
        title=d.title,
        items_summary=d.items_summary,
        dishes_text=d.dishes_text or d.items_summary,
        opening_time=d.opening_time,
        closing_time=d.closing_time,
        photo_url=d.photo_url,
        menu_status=getattr(d, "menu_status", "PUBLISHED") or "PUBLISHED",
        meal_price=getattr(d, "meal_price", None),
        max_plates=getattr(d, "max_plates", None),
        booked_plates=int(getattr(d, "booked_plates", 0) or 0),
        remaining_plates=rem,
        instructions=getattr(d, "instructions", None),
        item_ids=[str(x) for x in (d.item_ids or [])],
        is_published=d.is_published,
        is_active=d.is_active,
        updated_at=d.updated_at,
    )


def _validate_session_timings(opening_time: str, closing_time: str) -> tuple[str, str]:
    o_clean = opening_time.strip()
    c_clean = closing_time.strip()
    if not _TIME_HHMM_RE.match(o_clean) or not _TIME_HHMM_RE.match(c_clean):
        raise AppError(
            "INVALID_TIMING",
            "Opening and closing times must use HH:MM 24-hour format (e.g., 12:00 and 14:30)",
            status.HTTP_400_BAD_REQUEST,
        )
    if c_clean <= o_clean:
        raise AppError(
            "INVALID_TIMING",
            "Closing time must be strictly after opening time",
            status.HTTP_400_BAD_REQUEST,
        )
    return o_clean, c_clean


def _normalize_upload_mime(raw_photo: object) -> str:
    mime_type = (getattr(raw_photo, "content_type", None) or "").lower().strip()
    if mime_type == "image/jpg":
        mime_type = "image/jpeg"
    if not mime_type or mime_type == "application/octet-stream":
        fname = (getattr(raw_photo, "filename", None) or "").lower()
        if fname.endswith(".png"):
            mime_type = "image/png"
        elif fname.endswith((".jpg", ".jpeg")):
            mime_type = "image/jpeg"
        elif fname.endswith(".webp"):
            mime_type = "image/webp"
    return mime_type


async def _extract_daily_menu_payload(request: Request) -> tuple[dict, object | None]:
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        data: dict = {}
        for key in (
            "session_type",
            "title",
            "dishes_text",
            "opening_time",
            "closing_time",
            "menu_date",
            "is_active",
            "remove_photo",
            "menu_status",
            "meal_price",
            "max_plates",
            "instructions",
        ):
            if key in form:
                data[key] = form.get(key)
        maybe_file = form.get("photo")
        raw_photo = (
            maybe_file
            if (maybe_file is not None and hasattr(maybe_file, "read") and getattr(maybe_file, "filename", ""))
            else None
        )
        return data, raw_photo

    try:
        body = await request.json()
    except Exception as exc:
        raise AppError("INVALID_REQUEST", "Expected JSON or multipart form payload", status.HTTP_400_BAD_REQUEST) from exc
    if not isinstance(body, dict):
        raise AppError("INVALID_REQUEST", "Invalid JSON payload", status.HTTP_400_BAD_REQUEST)
    return body, None


def _parse_bool_flag(val: object, default: bool = False) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in {"1", "true", "yes", "on"}


def _parse_optional_price(val: object) -> Optional[Decimal]:
    if val is None or str(val).strip() == "":
        return None
    try:
        dec = Decimal(str(val).strip())
    except InvalidOperation as exc:
        raise AppError("INVALID_PRICE", "meal_price must be a valid number", status.HTTP_400_BAD_REQUEST) from exc
    if dec < 0 or dec > Decimal("10000"):
        raise AppError("INVALID_PRICE", "meal_price must be between 0 and 10000", status.HTTP_400_BAD_REQUEST)
    return dec.quantize(Decimal("0.01"))


def _parse_optional_max_plates(val: object) -> Optional[int]:
    if val is None or str(val).strip() == "":
        return None
    try:
        num = int(str(val).strip())
    except ValueError as exc:
        raise AppError("INVALID_MAX_PLATES", "max_plates must be a whole number", status.HTTP_400_BAD_REQUEST) from exc
    if num < 1 or num > 5000:
        raise AppError("INVALID_MAX_PLATES", "max_plates must be between 1 and 5000", status.HTTP_400_BAD_REQUEST)
    return num


async def _notify_menu_watchers(db: AsyncSession, *, auth: AuthContext, daily: DailyMenu) -> None:
    if not auth.mess or not is_pro_active(auth.mess):
        return
    watchers = (
        await db.scalars(
            select(MenuWatchSubscription.user_id).where(
                MenuWatchSubscription.mess_id == auth.mess_id,
                MenuWatchSubscription.is_active.is_(True),
            )
        )
    ).all()
    if not watchers:
        return
    sess_label = (daily.session_type or "Daily").title()
    dishes_preview = (daily.dishes_text or daily.items_summary or "")[:110]
    for uid in watchers:
        await send_notification(
            db,
            recipient_user_id=uid,
            mess_id=auth.mess_id,
            event_type="MENU_PUBLISHED",
            title="Today's menu is live!",
            body=f"{auth.mess.name} published {sess_label} menu ({daily.menu_date.isoformat()}): {dishes_preview}",
            action_url=f"/mess/{auth.mess.slug}",
            metadata={"menu_id": str(daily.id), "menu_date": daily.menu_date.isoformat()},
        )


def _daily_menu_snapshot(d: DailyMenu) -> dict:
    return {
        "mess_id": str(d.mess_id),
        "menu_id": str(d.id),
        "session_type": d.session_type or _SLOT_TO_SESSION.get(d.slot),
        "menu_date": d.menu_date.isoformat(),
        "dishes_text": d.dishes_text or d.items_summary,
        "opening_time": d.opening_time,
        "closing_time": d.closing_time,
        "menu_status": getattr(d, "menu_status", "PUBLISHED"),
        "meal_price": str(d.meal_price) if d.meal_price is not None else None,
        "max_plates": d.max_plates,
        "is_active": d.is_active,
        "photo_url": d.photo_url,
    }


@router.get("")
async def get_menu_workspace(
    menu_date: Optional[date] = None,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    target_date = menu_date or today_ist()
    mess_id = auth.mess_id

    schedules = (await db.scalars(select(MealSchedule).where(MealSchedule.mess_id == mess_id))).all()
    items = (
        await db.scalars(select(MenuItem).where(MenuItem.mess_id == mess_id).order_by(desc(MenuItem.updated_at)))
    ).all()
    daily = (
        await db.scalars(
            select(DailyMenu).where(DailyMenu.mess_id == mess_id, DailyMenu.menu_date == target_date)
        )
    ).all()
    ind_configs = (
        await db.scalars(select(IndividualMealConfig).where(IndividualMealConfig.mess_id == mess_id))
    ).all()

    return {
        "menu_date": target_date.isoformat(),
        "schedules": [
            {"id": str(s.id), "slot": s.slot, "is_served": s.is_served, "start_time": s.start_time, "end_time": s.end_time}
            for s in schedules
        ],
        "menu_items": [
            MenuItemOut(
                id=i.id,
                mess_id=i.mess_id,
                name=i.name,
                description=i.description,
                price=i.price,
                slot=i.slot,
                diet_type=i.diet_type,
                image_url=i.image_url,
                is_available=i.is_available,
                updated_at=i.updated_at,
            ).model_dump()
            for i in items
        ],
        "daily_menus": [_serialize_daily_menu(d).model_dump() for d in daily],
        "individual_configs": [
            {
                "id": str(c.id),
                "slot": c.slot,
                "is_enabled": c.is_enabled,
                "price": float(c.price),
                "daily_limit": c.daily_limit,
                "cutoff_time": c.cutoff_time,
            }
            for c in ind_configs
        ],
    }


@router.put("/schedules")
async def update_meal_schedules(
    payload: MealSchedulesUpdateRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess_id = auth.mess_id
    existing = {
        s.slot: s
        for s in (await db.scalars(select(MealSchedule).where(MealSchedule.mess_id == mess_id))).all()
    }
    for item in payload.schedules:
        row = existing.get(item.slot)
        if row:
            row.is_served = item.is_served
            row.start_time = item.start_time
            row.end_time = item.end_time
        else:
            db.add(
                MealSchedule(
                    mess_id=mess_id,
                    slot=item.slot,
                    is_served=item.is_served,
                    start_time=item.start_time,
                    end_time=item.end_time,
                )
            )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess_id,
        action="MEAL_SCHEDULES_UPDATED",
        entity_type="MEAL_SCHEDULE",
        summary="Updated meal timings & served slots",
        after_data={"schedules": [s.model_dump() for s in payload.schedules]},
    )
    await db.commit()
    return {"message": "Meal timings updated."}


@router.post("/items", response_model=MenuItemOut, status_code=status.HTTP_201_CREATED)
async def create_menu_item(
    payload: MenuItemCreateRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> MenuItemOut:
    item = MenuItem(
        mess_id=auth.mess_id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        price=payload.price,
        slot=payload.slot,
        diet_type=payload.diet_type,
        image_url=payload.image_url,
        is_available=payload.is_available,
    )
    db.add(item)
    await db.flush()
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="MENU_ITEM_CREATED",
        entity_type="MENU_ITEM",
        entity_id=str(item.id),
        summary=f"Added menu item '{item.name}' (₹{item.price})",
    )
    await db.commit()
    await db.refresh(item)
    return MenuItemOut(
        id=item.id,
        mess_id=item.mess_id,
        name=item.name,
        description=item.description,
        price=item.price,
        slot=item.slot,
        diet_type=item.diet_type,
        image_url=item.image_url,
        is_available=item.is_available,
        updated_at=item.updated_at,
    )


@router.patch("/items/{item_id}", response_model=MenuItemOut)
async def update_menu_item(
    item_id: UUID,
    payload: MenuItemUpdateRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> MenuItemOut:
    item = await db.scalar(select(MenuItem).where(MenuItem.id == item_id))
    if not item:
        raise AppError("MENU_ITEM_NOT_FOUND", "Menu item not found", status.HTTP_404_NOT_FOUND)
    if item.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's menu item", status.HTTP_403_FORBIDDEN)

    if payload.name is not None:
        item.name = payload.name.strip()
    if payload.description is not None:
        item.description = payload.description.strip()
    if payload.price is not None:
        item.price = payload.price
    if payload.slot is not None:
        item.slot = payload.slot
    if payload.diet_type is not None:
        item.diet_type = payload.diet_type
    if payload.image_url is not None:
        item.image_url = payload.image_url
    if payload.is_available is not None:
        item.is_available = payload.is_available

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="MENU_ITEM_UPDATED",
        entity_type="MENU_ITEM",
        entity_id=str(item.id),
        summary=f"Updated menu item '{item.name}' (available={item.is_available}, ₹{item.price})",
    )
    await db.commit()
    await db.refresh(item)
    return MenuItemOut(
        id=item.id,
        mess_id=item.mess_id,
        name=item.name,
        description=item.description,
        price=item.price,
        slot=item.slot,
        diet_type=item.diet_type,
        image_url=item.image_url,
        is_available=item.is_available,
        updated_at=item.updated_at,
    )


@router.delete("/items/{item_id}")
async def delete_menu_item(
    item_id: UUID,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    item = await db.scalar(select(MenuItem).where(MenuItem.id == item_id))
    if not item:
        raise AppError("MENU_ITEM_NOT_FOUND", "Menu item not found", status.HTTP_404_NOT_FOUND)
    if item.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's menu item", status.HTTP_403_FORBIDDEN)

    name = item.name
    await db.delete(item)
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="MENU_ITEM_DELETED",
        entity_type="MENU_ITEM",
        entity_id=str(item_id),
        summary=f"Deleted menu item '{name}'",
    )
    await db.commit()
    return {"message": "Menu item deleted."}


@router.put("/daily", response_model=DailyMenuOut)
async def upsert_daily_menu(
    payload: DailyMenuUpsertRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> DailyMenuOut:
    existing = await db.scalar(
        select(DailyMenu).where(
            DailyMenu.mess_id == auth.mess_id,
            DailyMenu.menu_date == payload.menu_date,
            DailyMenu.slot == payload.slot,
        )
    )
    item_ids_str = [str(x) for x in payload.item_ids]
    sess_type = _SLOT_TO_SESSION.get(payload.slot)
    default_open, default_close = (
        ("12:00", "14:30") if payload.slot == "LUNCH" else ("19:30", "22:00") if payload.slot == "DINNER" else ("08:00", "10:00")
    )
    if existing:
        existing.title = payload.title.strip()
        existing.items_summary = payload.items_summary.strip()
        existing.dishes_text = payload.items_summary.strip()[:500]
        if sess_type and not existing.session_type:
            existing.session_type = sess_type
        if not existing.opening_time:
            existing.opening_time = default_open
        if not existing.closing_time:
            existing.closing_time = default_close
        existing.item_ids = item_ids_str
        existing.is_published = payload.is_published
        existing.is_active = payload.is_published
        existing.updated_by_id = auth.user.id
        daily = existing
    else:
        daily = DailyMenu(
            mess_id=auth.mess_id,
            menu_date=payload.menu_date,
            slot=payload.slot,
            session_type=sess_type,
            title=payload.title.strip(),
            items_summary=payload.items_summary.strip(),
            dishes_text=payload.items_summary.strip()[:500],
            opening_time=default_open,
            closing_time=default_close,
            item_ids=item_ids_str,
            is_published=payload.is_published,
            is_active=payload.is_published,
            updated_by_id=auth.user.id,
        )
        db.add(daily)
        await db.flush()

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="DAILY_MENU_SAVED",
        entity_type="DAILY_MENU",
        entity_id=str(daily.id),
        summary=f"Saved {payload.slot} daily menu for {payload.menu_date.isoformat()}: {payload.title}",
    )
    await db.commit()
    invalidate_public_mess_cache()
    await db.refresh(daily)
    return _serialize_daily_menu(daily)


@router.post("/daily", response_model=DailyMenuOut)
async def publish_daily_session_menu(
    request: Request,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> DailyMenuOut:
    """Create or update MORNING / AFTERNOON / EVENING daily menu with timings, capacity, price, draft/publish & photo."""
    body, raw_photo = await _extract_daily_menu_payload(request)
    raw_session = str(body.get("session_type") or "").strip().upper()
    raw_dishes = str(body.get("dishes_text") or "").strip()
    raw_opening = str(body.get("opening_time") or "").strip()
    raw_closing = str(body.get("closing_time") or "").strip()
    raw_date = str(body.get("menu_date") or "").strip()
    is_active = _parse_bool_flag(body.get("is_active"), default=True)
    remove_photo = _parse_bool_flag(body.get("remove_photo"), default=False)
    raw_status = str(body.get("menu_status") or ("PUBLISHED" if is_active else "DRAFT")).strip().upper()
    raw_title = str(body.get("title") or "").strip()
    raw_instructions = str(body.get("instructions") or "").strip() or None
    if raw_instructions and len(raw_instructions) > 300:
        raise AppError("INVALID_INSTRUCTIONS", "Instructions must be 300 characters or fewer", status.HTTP_400_BAD_REQUEST)

    if raw_session not in _SESSION_TO_SLOT:
        raise AppError("INVALID_SESSION_TYPE", "session_type must be MORNING, AFTERNOON, or EVENING", status.HTTP_400_BAD_REQUEST)
    if raw_status not in _VALID_MENU_STATUSES:
        raise AppError("INVALID_MENU_STATUS", "menu_status must be DRAFT, PUBLISHED, or CLOSED", status.HTTP_400_BAD_REQUEST)
    if len(raw_dishes) < 2 or len(raw_dishes) > 500:
        raise AppError(
            "INVALID_DISHES_TEXT",
            "Dishes description must be between 2 and 500 characters",
            status.HTTP_400_BAD_REQUEST,
        )
    open_t, close_t = _validate_session_timings(raw_opening, raw_closing)
    meal_price = _parse_optional_price(body.get("meal_price"))
    max_plates = _parse_optional_max_plates(body.get("max_plates"))

    if raw_date:
        try:
            target_date = date.fromisoformat(raw_date)
        except ValueError as exc:
            raise AppError("INVALID_DATE", "menu_date must be YYYY-MM-DD", status.HTTP_400_BAD_REQUEST) from exc
    else:
        target_date = today_ist()

    mapped_slot = _SESSION_TO_SLOT[raw_session]
    default_titles = {
        "MORNING": "Morning / Breakfast Menu",
        "AFTERNOON": "Afternoon / Lunch Menu",
        "EVENING": "Evening / Dinner Menu",
    }
    session_title = raw_title[:140] if raw_title else default_titles[raw_session]
    effective_active = raw_status == "PUBLISHED" and is_active

    new_photo_url: Optional[str] = None
    if raw_photo is not None:
        require_pro(auth.mess, "daily_menu_photos")
        mime_type = _normalize_upload_mime(raw_photo)
        photo_bytes = await raw_photo.read()
        new_photo_url = await run_in_threadpool(
            save_daily_menu_photo,
            mess_id=auth.mess_id,
            content=photo_bytes,
            mime_type=mime_type,
        )

    existing = await db.scalar(
        select(DailyMenu).where(
            DailyMenu.mess_id == auth.mess_id,
            DailyMenu.menu_date == target_date,
            or_(DailyMenu.session_type == raw_session, DailyMenu.slot == mapped_slot),
        )
    )

    was_published = bool(existing and getattr(existing, "menu_status", "PUBLISHED") == "PUBLISHED" and existing.is_published)

    if existing:
        old_photo = existing.photo_url
        before_snap = _daily_menu_snapshot(existing)
        existing.slot = mapped_slot
        existing.session_type = raw_session
        existing.title = session_title
        existing.items_summary = raw_dishes
        existing.dishes_text = raw_dishes
        existing.opening_time = open_t
        existing.closing_time = close_t
        existing.menu_status = raw_status
        existing.closed_at = now_ist() if raw_status == "CLOSED" else None
        if "meal_price" in body:
            existing.meal_price = meal_price
        if "max_plates" in body:
            existing.max_plates = max_plates
        if "instructions" in body:
            existing.instructions = raw_instructions
        existing.is_active = effective_active
        existing.is_published = effective_active
        existing.updated_by_id = auth.user.id
        if new_photo_url:
            existing.photo_url = new_photo_url
            if old_photo and old_photo != new_photo_url:
                delete_stored_asset_if_applicable(old_photo)
        elif remove_photo and old_photo:
            existing.photo_url = None
            delete_stored_asset_if_applicable(old_photo)
        daily = existing
    else:
        before_snap = None
        daily = DailyMenu(
            mess_id=auth.mess_id,
            menu_date=target_date,
            slot=mapped_slot,
            session_type=raw_session,
            title=session_title,
            items_summary=raw_dishes,
            dishes_text=raw_dishes,
            opening_time=open_t,
            closing_time=close_t,
            photo_url=new_photo_url,
            menu_status=raw_status,
            meal_price=meal_price,
            max_plates=max_plates,
            booked_plates=0,
            instructions=raw_instructions,
            closed_at=now_ist() if raw_status == "CLOSED" else None,
            item_ids=[],
            is_published=effective_active,
            is_active=effective_active,
            updated_by_id=auth.user.id,
        )
        db.add(daily)
        await db.flush()

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="DAILY_MENU_SAVED",
        entity_type="DAILY_MENU",
        entity_id=str(daily.id),
        summary=f"Saved {raw_session} menu ({raw_status}) for {target_date.isoformat()} ({open_t}-{close_t})",
        before_data=before_snap,
        after_data=_daily_menu_snapshot(daily),
    )
    if raw_status == "PUBLISHED" and effective_active and not was_published:
        await _notify_menu_watchers(db, auth=auth, daily=daily)
    await db.commit()
    invalidate_public_mess_cache(auth.mess_id)
    await db.refresh(daily)
    return _serialize_daily_menu(daily)


async def _update_daily_menu_entry(
    menu_id: UUID,
    request: Request,
    auth: AuthContext,
    db: AsyncSession,
) -> DailyMenuOut:
    daily = await db.scalar(select(DailyMenu).where(DailyMenu.id == menu_id))
    if not daily:
        raise AppError("DAILY_MENU_NOT_FOUND", "Daily menu not found", status.HTTP_404_NOT_FOUND)
    if daily.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's daily menu", status.HTTP_403_FORBIDDEN)

    body, raw_photo = await _extract_daily_menu_payload(request)
    before_snap = _daily_menu_snapshot(daily)
    was_published = getattr(daily, "menu_status", "PUBLISHED") == "PUBLISHED" and daily.is_published

    if "title" in body and body.get("title") is not None:
        raw_t = str(body.get("title") or "").strip()
        if raw_t:
            daily.title = raw_t[:140]

    if "dishes_text" in body and body.get("dishes_text") is not None:
        raw_dishes = str(body.get("dishes_text") or "").strip()
        if len(raw_dishes) < 2 or len(raw_dishes) > 500:
            raise AppError(
                "INVALID_DISHES_TEXT",
                "Dishes description must be between 2 and 500 characters",
                status.HTTP_400_BAD_REQUEST,
            )
        daily.dishes_text = raw_dishes
        daily.items_summary = raw_dishes

    has_open = "opening_time" in body and body.get("opening_time") is not None
    has_close = "closing_time" in body and body.get("closing_time") is not None
    if has_open or has_close:
        sess_cur = daily.session_type or "MORNING"
        default_open = "08:00" if sess_cur == "MORNING" else ("12:00" if sess_cur == "AFTERNOON" else "19:30")
        default_close = "10:30" if sess_cur == "MORNING" else ("14:30" if sess_cur == "AFTERNOON" else "22:00")
        cand_open = str(body.get("opening_time") if has_open else (daily.opening_time or default_open)).strip()
        cand_close = str(body.get("closing_time") if has_close else (daily.closing_time or default_close)).strip()
        open_t, close_t = _validate_session_timings(cand_open, cand_close)
        daily.opening_time = open_t
        daily.closing_time = close_t

    if "meal_price" in body:
        daily.meal_price = _parse_optional_price(body.get("meal_price"))
    if "max_plates" in body:
        daily.max_plates = _parse_optional_max_plates(body.get("max_plates"))
    if "instructions" in body:
        inst = str(body.get("instructions") or "").strip() or None
        if inst and len(inst) > 300:
            raise AppError("INVALID_INSTRUCTIONS", "Instructions must be 300 characters or fewer", status.HTTP_400_BAD_REQUEST)
        daily.instructions = inst

    if "menu_status" in body and body.get("menu_status") is not None:
        new_st = str(body.get("menu_status") or "").strip().upper()
        if new_st not in _VALID_MENU_STATUSES:
            raise AppError("INVALID_MENU_STATUS", "menu_status must be DRAFT, PUBLISHED, or CLOSED", status.HTTP_400_BAD_REQUEST)
        daily.menu_status = new_st
        daily.closed_at = now_ist() if new_st == "CLOSED" else None
        daily.is_active = new_st == "PUBLISHED"
        daily.is_published = new_st == "PUBLISHED"
    elif "is_active" in body and body.get("is_active") is not None:
        is_active = _parse_bool_flag(body.get("is_active"), default=daily.is_active)
        daily.is_active = is_active
        daily.is_published = is_active
        daily.menu_status = "PUBLISHED" if is_active else "DRAFT"

    remove_photo = _parse_bool_flag(body.get("remove_photo"), default=False)
    old_photo = daily.photo_url

    if raw_photo is not None:
        require_pro(auth.mess, "daily_menu_photos")
        mime_type = _normalize_upload_mime(raw_photo)
        photo_bytes = await raw_photo.read()
        new_photo_url = await run_in_threadpool(
            save_daily_menu_photo,
            mess_id=auth.mess_id,
            content=photo_bytes,
            mime_type=mime_type,
        )
        daily.photo_url = new_photo_url
        if old_photo and old_photo != new_photo_url:
            delete_stored_asset_if_applicable(old_photo)
    elif remove_photo and old_photo:
        daily.photo_url = None
        delete_stored_asset_if_applicable(old_photo)

    daily.updated_by_id = auth.user.id
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="DAILY_MENU_UPDATED",
        entity_type="DAILY_MENU",
        entity_id=str(daily.id),
        summary=f"Updated {daily.session_type or daily.slot} menu for {daily.menu_date.isoformat()}",
        before_data=before_snap,
        after_data=_daily_menu_snapshot(daily),
    )
    if daily.menu_status == "PUBLISHED" and daily.is_published and not was_published:
        await _notify_menu_watchers(db, auth=auth, daily=daily)
    await db.commit()
    invalidate_public_mess_cache(auth.mess_id)
    await db.refresh(daily)
    return _serialize_daily_menu(daily)


@router.patch("/daily/{menu_id}", response_model=DailyMenuOut)
async def patch_daily_menu(
    menu_id: UUID,
    request: Request,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> DailyMenuOut:
    return await _update_daily_menu_entry(menu_id, request, auth, db)


@router.put("/daily/{menu_id}", response_model=DailyMenuOut)
async def put_daily_menu(
    menu_id: UUID,
    request: Request,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> DailyMenuOut:
    return await _update_daily_menu_entry(menu_id, request, auth, db)


@router.delete("/daily/{menu_id}")
async def delete_daily_menu(
    menu_id: UUID,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    daily = await db.scalar(select(DailyMenu).where(DailyMenu.id == menu_id))
    if not daily:
        raise AppError("DAILY_MENU_NOT_FOUND", "Daily menu not found", status.HTTP_404_NOT_FOUND)
    if daily.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's daily menu", status.HTTP_403_FORBIDDEN)

    snap = _daily_menu_snapshot(daily)
    delete_stored_asset_if_applicable(daily.photo_url)
    await db.delete(daily)
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="DAILY_MENU_DELETED",
        entity_type="DAILY_MENU",
        entity_id=str(menu_id),
        summary=f"Deleted {snap['session_type']} menu for {snap['menu_date']}",
        before_data=snap,
    )
    await db.commit()
    invalidate_public_mess_cache(auth.mess_id)
    return {
        "deleted": True,
        "menu_id": str(menu_id),
        "message": "Daily menu deleted.",
    }


@router.delete("/daily/{menu_id}/photo", response_model=DailyMenuOut)
async def remove_daily_menu_photo(
    menu_id: UUID,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> DailyMenuOut:
    daily = await db.scalar(select(DailyMenu).where(DailyMenu.id == menu_id))
    if not daily:
        raise AppError("DAILY_MENU_NOT_FOUND", "Daily menu not found", status.HTTP_404_NOT_FOUND)
    if daily.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's daily menu", status.HTTP_403_FORBIDDEN)

    if daily.photo_url:
        before_snap = _daily_menu_snapshot(daily)
        delete_stored_asset_if_applicable(daily.photo_url)
        daily.photo_url = None
        daily.updated_by_id = auth.user.id
        await record_audit_log(
            db,
            actor=auth.user,
            mess_id=auth.mess_id,
            action="DAILY_MENU_PHOTO_REMOVED",
            entity_type="DAILY_MENU",
            entity_id=str(daily.id),
            summary=f"Removed photo from {daily.session_type or daily.slot} menu ({daily.menu_date.isoformat()})",
            before_data=before_snap,
            after_data=_daily_menu_snapshot(daily),
        )
        await db.commit()
        invalidate_public_mess_cache(auth.mess_id)
        await db.refresh(daily)

    return _serialize_daily_menu(daily)


@router.put("/individual-configs")
async def update_individual_meal_configs(
    payload: IndividualMealConfigsUpdateRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess_id = auth.mess_id
    existing = {
        c.slot: c
        for c in (
            await db.scalars(select(IndividualMealConfig).where(IndividualMealConfig.mess_id == mess_id))
        ).all()
    }
    for cfg in payload.configs:
        row = existing.get(cfg.slot)
        if row:
            row.is_enabled = cfg.is_enabled
            row.price = cfg.price
            row.daily_limit = cfg.daily_limit
            row.cutoff_time = cfg.cutoff_time.strip() if cfg.cutoff_time else None
        else:
            db.add(
                IndividualMealConfig(
                    mess_id=mess_id,
                    slot=cfg.slot,
                    is_enabled=cfg.is_enabled,
                    price=cfg.price,
                    daily_limit=cfg.daily_limit,
                    cutoff_time=cfg.cutoff_time.strip() if cfg.cutoff_time else None,
                )
            )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess_id,
        action="INDIVIDUAL_MEAL_CONFIG_UPDATED",
        entity_type="INDIVIDUAL_MEAL_CONFIG",
        summary="Updated single-meal purchase pricing, caps & cutoffs",
        after_data={"configs": [c.model_dump(mode="json") for c in payload.configs]},
    )
    await db.commit()
    invalidate_public_mess_cache()
    return {"message": "Individual meal configuration saved."}
