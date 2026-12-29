from decimal import Decimal
import os
from typing import Optional
from datetime import date, datetime, timezone
import secrets
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import issue_auth_tokens
from app.api.v1.marketplace import list_public_messes
from app.core.config import get_settings
from app.core.deps import AuthContext, get_db, require_owner_only, require_roles
from app.core.errors import AppError
from app.core.rate_limit import client_ip, enforce_rate_limit
from app.core.security import hash_password
from app.db.models import (
    DailyMenu,
    EmployeePermission,
    MealSchedule,
    MenuWatchSubscription,
    Mess,
    MessDocument,
    MessEmployee,
    MessPhoto,
    User,
)
from app.schemas.auth import AuthResponse
from app.schemas.marketplace import MarketplaceMessCard
from app.schemas.mess import (
    MessRegisterRequest,
    MessResubmitRequest,
    VALID_CATEGORIES,
    VALID_PERMISSIONS,
    VALID_SLOTS,
)
from app.schemas.operations import DailyMenuSessionOut, DailyMenuTodayResponse
from app.services.audit import record_audit_log
from app.services.cache_service import invalidate_public_mess_cache
from app.services.email_otp import verify_email_verification_token
from app.services.mess_helpers import (
    compute_live_kitchen_status,
    generate_unique_slug,
    initialize_mess_defaults,
    now_ist,
    today_ist,
)
from app.services.notifications import notify_super_admins
from app.services.payment_service import validate_upi_id

router = APIRouter(prefix="/messes", tags=["Mess Onboarding"])


@router.get("", response_model=list[MarketplaceMessCard])
async def list_messes_alias(
    response: Response,
    q: Optional[str] = None,
    city: Optional[str] = None,
    area: Optional[str] = None,
    category: Optional[str] = None,
    slot: Optional[str] = None,
    purchase_type: Optional[str] = None,
    min_price: Optional[Decimal] = None,
    max_price: Optional[Decimal] = None,
    min_rating: Optional[Decimal] = None,
    only_open: bool = False,
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    lng: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    radius_km: Optional[float] = Query(default=None, gt=0, le=200),
    diet_type: Optional[str] = None,
    sort_by: Optional[str] = None,
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> list[MarketplaceMessCard]:
    """Paginated, TTL-cached public mess listing endpoint."""
    return await list_public_messes(
        response=response,
        q=q,
        city=city,
        area=area,
        category=category,
        slot=slot,
        purchase_type=purchase_type,
        min_price=min_price,
        max_price=max_price,
        min_rating=min_rating,
        only_open=only_open,
        lat=lat,
        lng=lng,
        radius_km=radius_km,
        diet_type=diet_type,
        sort_by=sort_by,
        limit=limit,
        offset=offset,
        db=db,
    )


@router.get("/{mess_id}/menu/today", response_model=DailyMenuTodayResponse)
async def get_public_mess_today_menu(
    mess_id: UUID,
    menu_date: Optional[date] = None,
    hide_closed: bool = False,
    db: AsyncSession = Depends(get_db),
) -> DailyMenuTodayResponse:
    """Public read of MORNING, AFTERNOON, and EVENING daily menus strictly scoped to one approved, listed mess."""
    mess = await db.scalar(
        select(Mess).where(Mess.id == mess_id, Mess.status == "APPROVED", Mess.is_listed.is_(True))
    )
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found or not publicly available", status.HTTP_404_NOT_FOUND)

    now_local = now_ist()
    today_d = now_local.date()
    now_hhmm = now_local.strftime("%H:%M")
    target_date = menu_date or today_d

    rows = (
        await db.scalars(
            select(DailyMenu).where(
                DailyMenu.mess_id == mess.id,
                DailyMenu.menu_date == target_date,
                DailyMenu.is_published.is_(True),
                DailyMenu.is_active.is_(True),
                DailyMenu.menu_status == "PUBLISHED",
            )
        )
    ).all()

    morning: Optional[DailyMenuSessionOut] = None
    afternoon: Optional[DailyMenuSessionOut] = None
    evening: Optional[DailyMenuSessionOut] = None
    menus: list[DailyMenuSessionOut] = []

    for d in rows:
        sess = d.session_type or (
            "MORNING" if d.slot == "BREAKFAST" else ("AFTERNOON" if d.slot == "LUNCH" else ("EVENING" if d.slot == "DINNER" else None))
        )
        if sess not in {"MORNING", "AFTERNOON", "EVENING"}:
            continue
        open_default = "08:00" if sess == "MORNING" else ("12:00" if sess == "AFTERNOON" else "19:30")
        close_default = "10:30" if sess == "MORNING" else ("14:30" if sess == "AFTERNOON" else "22:00")
        open_t = d.opening_time or open_default
        close_t = d.closing_time or close_default
        is_closed_now = (
            getattr(d, "menu_status", "PUBLISHED") == "CLOSED"
            or target_date < today_d
            or (target_date == today_d and bool(close_t) and close_t < now_hhmm)
        )
        if hide_closed and is_closed_now:
            continue

        rem: Optional[int] = None
        if d.max_plates is not None:
            rem = max(0, int(d.max_plates) - int(getattr(d, "booked_plates", 0) or 0))

        item = DailyMenuSessionOut(
            id=d.id,
            mess_id=d.mess_id,
            menu_date=d.menu_date,
            session_type=sess,
            title=d.title,
            dishes_text=d.dishes_text or d.items_summary,
            opening_time=open_t,
            closing_time=close_t,
            photo_url=d.photo_url,
            menu_status="CLOSED" if is_closed_now else getattr(d, "menu_status", "PUBLISHED"),
            meal_price=getattr(d, "meal_price", None),
            max_plates=getattr(d, "max_plates", None),
            booked_plates=int(getattr(d, "booked_plates", 0) or 0),
            remaining_plates=rem,
            instructions=getattr(d, "instructions", None),
            is_closed_now=is_closed_now,
            is_active=d.is_active,
            updated_at=d.updated_at,
        )
        menus.append(item)
        if sess == "MORNING":
            morning = item
        elif sess == "AFTERNOON":
            afternoon = item
        elif sess == "EVENING":
            evening = item

    order_rank = {"MORNING": 0, "AFTERNOON": 1, "EVENING": 2}
    menus.sort(key=lambda m: order_rank.get(m.session_type, 9))

    schedules = (await db.scalars(select(MealSchedule).where(MealSchedule.mess_id == mess.id))).all()
    last_pub = await db.scalar(
        select(func.max(DailyMenu.menu_date)).where(
            DailyMenu.mess_id == mess.id,
            DailyMenu.menu_status.in_(("PUBLISHED", "CLOSED")),
            DailyMenu.is_published.is_(True),
        )
    )
    kitchen_code, kitchen_label = compute_live_kitchen_status(mess, rows, now_local)

    return DailyMenuTodayResponse(
        mess_id=mess.id,
        menu_date=target_date,
        morning=morning,
        afternoon=afternoon,
        evening=evening,
        menus=menus,
        live_kitchen_status=kitchen_code,
        live_kitchen_label=kitchen_label,
        regular_hours=[
            {"slot": s.slot, "is_served": s.is_served, "start_time": s.start_time, "end_time": s.end_time}
            for s in schedules
        ],
        last_published_date=last_pub,
    )


@router.get("/{mess_id}/notify-me")
async def get_menu_notify_status(
    mess_id: UUID,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    row = await db.scalar(
        select(MenuWatchSubscription).where(
            MenuWatchSubscription.mess_id == mess_id,
            MenuWatchSubscription.user_id == auth.user.id,
            MenuWatchSubscription.is_active.is_(True),
        )
    )
    return {"subscribed": row is not None}


@router.post("/{mess_id}/notify-me")
async def subscribe_menu_notify(
    mess_id: UUID,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id, Mess.status == "APPROVED", Mess.is_listed.is_(True)))
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found", status.HTTP_404_NOT_FOUND)
    existing = await db.scalar(
        select(MenuWatchSubscription).where(
            MenuWatchSubscription.mess_id == mess_id,
            MenuWatchSubscription.user_id == auth.user.id,
        )
    )
    if existing:
        existing.is_active = True
    else:
        db.add(MenuWatchSubscription(mess_id=mess_id, user_id=auth.user.id, is_active=True))
    await db.commit()
    return {
        "subscribed": True,
        "message": f"You'll receive a notification as soon as {mess.name} publishes today's menu!",
    }


@router.delete("/{mess_id}/notify-me")
async def unsubscribe_menu_notify(
    mess_id: UUID,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    existing = await db.scalar(
        select(MenuWatchSubscription).where(
            MenuWatchSubscription.mess_id == mess_id,
            MenuWatchSubscription.user_id == auth.user.id,
        )
    )
    if existing:
        existing.is_active = False
        await db.commit()
    return {"subscribed": False}


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_onboarding_asset(
    kind: str = "photo",
    file: UploadFile = File(...),
) -> dict:
    """Upload mess cover photo or verification document during onboarding."""
    settings = get_settings()
    sub = "docs" if kind == "document" else "photos"
    target_dir = Path(settings.UPLOAD_DIR) / sub
    target_dir.mkdir(parents=True, exist_ok=True)

    ext = os.path.splitext(file.filename or "file.bin")[1].lower()
    if kind == "photo" and ext not in {".jpg", ".jpeg", ".png", ".webp", ".svg"}:
        raise AppError("INVALID_FILE_TYPE", "Allowed image formats: jpg, jpeg, png, webp, svg")
    if kind == "document" and ext not in {".pdf", ".jpg", ".jpeg", ".png", ".webp"}:
        raise AppError("INVALID_FILE_TYPE", "Allowed document formats: pdf, jpg, jpeg, png, webp")

    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise AppError("FILE_TOO_LARGE", "Maximum file size is 5 MB")

    safe_name = f"{secrets.token_hex(12)}{ext}"
    dest = target_dir / safe_name
    dest.write_bytes(content)

    return {
        "file_name": file.filename or safe_name,
        "file_url": f"/uploads/{sub}/{safe_name}",
    }


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register_mess(
    payload: MessRegisterRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    await enforce_rate_limit(f"mess_register:{client_ip(request)}", limit=5, window_seconds=60)
    category = payload.category.upper()
    if category not in VALID_CATEGORIES:
        raise AppError("INVALID_CATEGORY", f"Category must be one of {sorted(VALID_CATEGORIES)}")

    slots = [s.upper() for s in payload.available_slots if s.upper() in VALID_SLOTS]
    if not slots:
        raise AppError("INVALID_SLOTS", "At least one valid meal slot (BREAKFAST, LUNCH, DINNER) is required")

    owner_email = verify_email_verification_token(
        payload.email_verification_token,
        expected_email=str(payload.owner_email),
        expected_purpose="OWNER_REGISTER",
    )
    owner_mobile = payload.owner_mobile.strip()

    if await db.scalar(select(User.id).where(func.lower(User.email) == owner_email)):
        raise AppError("EMAIL_EXISTS", "Owner email is already registered", status.HTTP_409_CONFLICT)
    if await db.scalar(select(User.id).where(User.mobile_number == owner_mobile)):
        raise AppError("MOBILE_EXISTS", "Owner mobile number is already registered", status.HTTP_409_CONFLICT)

    now = datetime.now(timezone.utc)
    owner = User(
        role="MESS_OWNER",
        full_name=payload.owner_full_name.strip(),
        email=owner_email,
        mobile_number=owner_mobile,
        password_hash=hash_password(payload.owner_password),
        city=payload.city.strip(),
        is_active=True,
        is_mobile_verified=False,
        is_email_verified=True,
        email_verified_at=now,
    )
    db.add(owner)
    await db.flush()

    slug = await generate_unique_slug(db, payload.mess_name.strip())
    validated_upi = validate_upi_id(payload.upi_id) if payload.upi_id else None
    mess = Mess(
        owner_id=owner.id,
        name=payload.mess_name.strip(),
        slug=slug,
        category=category,
        registered_address=payload.registered_address.strip(),
        area=payload.area.strip(),
        city=payload.city.strip(),
        pincode=payload.pincode.strip(),
        description=payload.description.strip() if payload.description else None,
        contact_phone=payload.contact_phone.strip(),
        upi_id=validated_upi,
        upi_display_name=(payload.upi_display_name.strip() if payload.upi_display_name else payload.mess_name.strip()),
        ownership_info=payload.ownership_info or {"legal_owner": owner.full_name},
        status="PENDING",
        is_open=True,
        is_listed=True,
        available_slots=slots,
    )
    db.add(mess)
    await db.flush()

    for idx, photo in enumerate(payload.photos):
        db.add(
            MessPhoto(
                mess_id=mess.id,
                photo_url=photo.photo_url,
                is_cover=photo.is_cover or idx == 0,
                caption=photo.caption,
                sort_order=idx,
            )
        )

    for doc in payload.documents:
        db.add(
            MessDocument(
                mess_id=mess.id,
                doc_type=doc.doc_type,
                file_name=doc.file_name,
                file_url=doc.file_url,
                uploaded_by_id=owner.id,
            )
        )

    await initialize_mess_defaults(db, mess=mess, actor=owner)

    # Optional Step 3 Employees
    if payload.add_employees and payload.employees:
        for emp_input in payload.employees:
            uname = emp_input.username.lower().strip()
            emp_mobile = emp_input.mobile_number.strip()
            emp_email = emp_input.email.lower().strip() if emp_input.email else None

            if await db.scalar(select(User.id).where(User.username == uname)):
                raise AppError("USERNAME_EXISTS", f"Employee username '{uname}' already exists", status.HTTP_409_CONFLICT)
            if await db.scalar(select(User.id).where(User.mobile_number == emp_mobile)):
                raise AppError("MOBILE_EXISTS", f"Employee mobile '{emp_mobile}' already exists", status.HTTP_409_CONFLICT)
            if emp_email and await db.scalar(select(User.id).where(User.email == emp_email)):
                raise AppError("EMAIL_EXISTS", f"Employee email '{emp_email}' already exists", status.HTTP_409_CONFLICT)

            emp_user = User(
                role="MESS_EMPLOYEE",
                full_name=emp_input.full_name.strip(),
                mobile_number=emp_mobile,
                email=emp_email,
                username=uname,
                password_hash=hash_password(emp_input.password),
                city=payload.city.strip(),
                is_active=True,
                is_mobile_verified=True,
            )
            db.add(emp_user)
            await db.flush()

            emp_record = MessEmployee(
                mess_id=mess.id,
                user_id=emp_user.id,
                is_active=True,
                notes=emp_input.notes,
            )
            db.add(emp_record)
            await db.flush()

            for perm in set(emp_input.permissions):
                if perm not in VALID_PERMISSIONS:
                    raise AppError("INVALID_PERMISSION", f"Unknown permission: {perm}")
                db.add(
                    EmployeePermission(
                        employee_id=emp_record.id,
                        mess_id=mess.id,
                        permission=perm,
                        granted_by_id=owner.id,
                    )
                )

    await record_audit_log(
        db,
        actor=owner,
        mess_id=mess.id,
        action="MESS_REGISTERED",
        entity_type="MESS",
        entity_id=str(mess.id),
        summary=f"Mess '{mess.name}' registered in {mess.area}, {mess.city} (status: PENDING)",
        after_data={"status": "PENDING", "employees_created": len(payload.employees) if payload.add_employees else 0},
    )
    await notify_super_admins(
        db,
        event_type="MESS_APPROVAL_REQUESTED",
        title="New Mess Registration Pending Approval",
        body=f"{mess.name} ({mess.area}, {mess.city}) registered by {owner.full_name} and awaits approval.",
        mess_id=mess.id,
        action_url=f"/admin/approvals?mess={mess.id}",
        metadata={"mess_id": str(mess.id), "mess_name": mess.name, "area": mess.area, "city": mess.city},
        idempotency_key=f"mess_register:{mess.id}",
    )

    auth_res = await issue_auth_tokens(db, response, owner)
    await db.commit()
    return auth_res


@router.post("/resubmit")
async def resubmit_mess(
    payload: MessResubmitRequest,
    auth: AuthContext = Depends(require_owner_only(require_approved=False)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess = auth.mess
    if mess.status != "RESUBMISSION_REQUIRED":
        raise AppError(
            "INVALID_STATUS",
            "Only messes marked RESUBMISSION_REQUIRED can be resubmitted",
            status.HTTP_400_BAD_REQUEST,
        )

    if payload.mess_name is not None:
        mess.name = payload.mess_name.strip()
        mess.slug = await generate_unique_slug(db, mess.name, exclude_mess_id=mess.id)
    if payload.category is not None:
        cat = payload.category.upper()
        if cat not in VALID_CATEGORIES:
            raise AppError("INVALID_CATEGORY", "Invalid mess category")
        mess.category = cat
    if payload.registered_address is not None:
        mess.registered_address = payload.registered_address.strip()
    if payload.area is not None:
        mess.area = payload.area.strip()
    if payload.city is not None:
        mess.city = payload.city.strip()
    if payload.pincode is not None:
        mess.pincode = payload.pincode.strip()
    if payload.description is not None:
        mess.description = payload.description.strip()
    if payload.contact_phone is not None:
        mess.contact_phone = payload.contact_phone.strip()
    if payload.available_slots is not None:
        slots = [s.upper() for s in payload.available_slots if s.upper() in VALID_SLOTS]
        if not slots:
            raise AppError("INVALID_SLOTS", "At least one valid meal slot is required")
        mess.available_slots = slots
    if payload.ownership_info is not None:
        mess.ownership_info = payload.ownership_info

    mess.status = "PENDING"
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess.id,
        action="MESS_RESUBMITTED",
        entity_type="MESS",
        entity_id=str(mess.id),
        summary=f"Mess '{mess.name}' updated details and resubmitted for Super Admin approval",
    )
    await notify_super_admins(
        db,
        event_type="MESS_APPROVAL_REQUESTED",
        title="Mess Resubmitted for Approval",
        body=f"{mess.name} resubmitted updated verification details and is back in the approval queue.",
        mess_id=mess.id,
        action_url=f"/admin/approvals?mess={mess.id}",
        metadata={"mess_id": str(mess.id), "mess_name": mess.name, "resubmitted": True},
    )
    await db.commit()
    invalidate_public_mess_cache()
    return {"message": "Mess resubmitted for approval.", "status": mess.status}
