import math
from datetime import timedelta
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_db, require_roles
from app.core.errors import AppError
from app.db.models import (
    DailyMenu,
    IndividualMealConfig,
    IndividualMealOrder,
    MealSchedule,
    MenuItem,
    Mess,
    MessPhoto,
    MessPolicy,
    PolicyAcceptance,
    SubscriptionPlan,
)
from app.schemas.marketplace import (
    DailyMenuPublicOut,
    IndividualConfigPublicOut,
    IndividualMealOrderCreateRequest,
    IndividualMealOrderOut,
    MarketplaceMessCard,
    MarketplaceMessDetail,
    MealSchedulePublicOut,
    MenuItemPublicOut,
    MessCompareItem,
    PolicyAcceptanceOut,
)
from app.services.audit import record_audit_log
from app.services.cache_service import get_cached_public_messes, set_cached_public_messes
from app.services.mess_helpers import (
    compute_live_kitchen_status,
    generate_order_code,
    is_cutoff_passed,
    now_ist,
    serialize_policy,
    today_ist,
)
from app.services.plan_service import effective_plan_tier, is_pro_active

_SLOT_TO_SESSION = {"BREAKFAST": "MORNING", "LUNCH": "AFTERNOON", "DINNER": "EVENING"}
from app.services.trust_service import compute_mess_trust_profile

router = APIRouter(prefix="/marketplace", tags=["Public Marketplace & Meal Checkout"])


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    f_lat1, f_lon1 = float(lat1), float(lon1)
    f_lat2, f_lon2 = float(lat2), float(lon2)
    p1 = math.radians(f_lat1)
    p2 = math.radians(f_lat2)
    dp = math.radians(f_lat2 - f_lat1)
    dl = math.radians(f_lon2 - f_lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return round(r * c, 2)


def _derive_diet_summary(mess: Mess) -> str:
    if mess.diet_summary:
        return mess.diet_summary.upper()
    if mess.category == "PURE_VEG":
        return "VEG"
    if mess.category == "NON_VEG":
        return "NON_VEG"
    return "BOTH"


def _matches_diet_filter(mess: Mess, diet_filter: Optional[str]) -> bool:
    if not diet_filter or diet_filter.upper() == "ALL":
        return True
    dt = diet_filter.upper().strip()
    derived = _derive_diet_summary(mess)
    if dt == "VEG":
        return derived in {"VEG", "BOTH", "PURE_VEG"}
    if dt == "NON_VEG":
        return derived in {"NON_VEG", "BOTH", "VEG_NON_VEG"}
    if dt == "BOTH":
        return derived == "BOTH"
    return True


def _trust_meta_from_mess(mess: Mess) -> tuple[Optional[float], Optional[str], str]:
    if mess.trust_score is not None and mess.trust_tier:
        score_val = float(mess.trust_score)
        return score_val, mess.trust_tier, f"{score_val:.0f}/100"
    return None, mess.trust_tier or "INSUFFICIENT_DATA", "Not enough data"


@router.get("/messes", response_model=list[MarketplaceMessCard])
async def list_public_messes(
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
    """Zero-login public marketplace listing of approved, publicly listed messes (cached & paginated)."""
    effective_limit = min(limit, 50)
    response.headers["Cache-Control"] = "public, max-age=60, stale-while-revalidate=120"
    response.headers["X-Limit"] = str(effective_limit)
    response.headers["X-Offset"] = str(offset)

    cache_key = (
        q.strip().lower() if q else "",
        city.strip().lower() if city else "",
        area.strip().lower() if area else "",
        category.upper() if category else "",
        slot.upper() if slot else "",
        purchase_type.upper() if purchase_type else "",
        str(min_price) if min_price is not None else "",
        str(max_price) if max_price is not None else "",
        str(min_rating) if min_rating is not None else "",
        bool(only_open),
        round(lat, 3) if lat is not None else "",
        round(lng, 3) if lng is not None else "",
        str(radius_km) if radius_km is not None else "",
        diet_type.upper() if diet_type else "",
        sort_by.lower() if sort_by else "",
        effective_limit,
        offset,
    )
    cached = get_cached_public_messes(cache_key)
    if cached is not None:
        return cached

    stmt = select(Mess).where(Mess.status == "APPROVED", Mess.is_listed.is_(True))
    if city:
        stmt = stmt.where(Mess.city.ilike(city.strip()))
    if area:
        stmt = stmt.where(Mess.area.ilike(f"%{area.strip()}%"))
    if category and category != "ALL":
        stmt = stmt.where(Mess.category == category.upper())
    if min_rating is not None:
        stmt = stmt.where(Mess.rating_avg >= min_rating)
    if only_open:
        stmt = stmt.where(Mess.is_open.is_(True))

    messes = (await db.scalars(stmt.order_by(desc(Mess.rating_avg), Mess.name))).all()
    if not messes:
        return []

    mess_ids = [m.id for m in messes]
    today = today_ist()

    photos = (
        await db.scalars(select(MessPhoto).where(MessPhoto.mess_id.in_(mess_ids)).order_by(MessPhoto.sort_order))
    ).all()
    cover_by_mess: dict[UUID, str] = {}
    for p in photos:
        if p.mess_id not in cover_by_mess or p.is_cover:
            cover_by_mess[p.mess_id] = p.photo_url

    ind_configs = (
        await db.scalars(
            select(IndividualMealConfig).where(
                IndividualMealConfig.mess_id.in_(mess_ids), IndividualMealConfig.is_enabled.is_(True)
            )
        )
    ).all()
    ind_by_mess: dict[UUID, list[IndividualMealConfig]] = {}
    for c in ind_configs:
        ind_by_mess.setdefault(c.mess_id, []).append(c)

    plans = (
        await db.scalars(
            select(SubscriptionPlan).where(
                SubscriptionPlan.mess_id.in_(mess_ids), SubscriptionPlan.is_active.is_(True)
            )
        )
    ).all()
    plans_by_mess: dict[UUID, list[SubscriptionPlan]] = {}
    for p in plans:
        plans_by_mess.setdefault(p.mess_id, []).append(p)

    daily_menus = (
        await db.scalars(
            select(DailyMenu).where(
                DailyMenu.mess_id.in_(mess_ids),
                DailyMenu.menu_date == today,
                DailyMenu.is_published.is_(True),
                DailyMenu.is_active.is_(True),
                DailyMenu.menu_status == "PUBLISHED",
            )
        )
    ).all()
    daily_by_mess: dict[UUID, list[DailyMenu]] = {}
    for d in daily_menus:
        daily_by_mess.setdefault(d.mess_id, []).append(d)

    menu_items = (
        await db.scalars(
            select(MenuItem).where(MenuItem.mess_id.in_(mess_ids), MenuItem.is_available.is_(True))
        )
    ).all()
    items_by_mess: dict[UUID, list[MenuItem]] = {}
    for it in menu_items:
        items_by_mess.setdefault(it.mess_id, []).append(it)

    query_lower = q.strip().lower() if q else None
    slot_upper = slot.upper().strip() if slot and slot != "ALL" else None
    ptype_upper = purchase_type.upper().strip() if purchase_type and purchase_type != "ALL" else None

    cards: list[MarketplaceMessCard] = []
    for m in messes:
        m_ind = ind_by_mess.get(m.id, [])
        m_plans = plans_by_mess.get(m.id, [])
        m_daily = daily_by_mess.get(m.id, [])
        m_items = items_by_mess.get(m.id, [])

        if slot_upper and slot_upper not in (m.available_slots or []):
            continue
        if not _matches_diet_filter(m, diet_type):
            continue

        dist_km: Optional[float] = None
        if lat is not None and lng is not None and m.latitude is not None and m.longitude is not None:
            dist_km = _haversine_km(lat, lng, m.latitude, m.longitude)
            if radius_km is not None and dist_km > radius_km:
                continue
        elif radius_km is not None and (lat is not None and lng is not None):
            # Exclude messes lacking coordinates only when an explicit distance radius filter is active
            continue

        min_ind_price = min(
            [p for p in [c.price for c in m_ind] + [d.meal_price for d in m_daily if d.meal_price is not None]],
            default=None,
        )
        has_ind = len(m_ind) > 0 or any(d.meal_price is not None for d in m_daily)
        has_sub = len(m_plans) > 0
        if ptype_upper == "INDIVIDUAL" and not has_ind:
            continue
        if ptype_upper == "SUBSCRIPTION" and not has_sub:
            continue

        min_sub_price = min((p.price for p in m_plans), default=None)

        if min_price is not None:
            ref_price = min_ind_price if ptype_upper == "INDIVIDUAL" else (min_sub_price if ptype_upper == "SUBSCRIPTION" else min_ind_price)
            if ref_price is None or ref_price < min_price:
                continue
        if max_price is not None:
            ref_price = min_ind_price if ptype_upper == "INDIVIDUAL" else (min_sub_price if ptype_upper == "SUBSCRIPTION" else min_ind_price)
            if ref_price is None or ref_price > max_price:
                continue

        if query_lower:
            searchable = " ".join(
                [
                    m.name,
                    m.area,
                    m.city,
                    m.description or "",
                    " ".join(d.title + " " + d.items_summary for d in m_daily),
                    " ".join(i.name for i in m_items),
                ]
            ).lower()
            if query_lower not in searchable:
                continue

        preview = [f"{d.slot.title()}: {d.title}" for d in m_daily[:3]]
        if not preview:
            preview = [i.name for i in m_items[:3]]

        t_score, t_tier, t_label = _trust_meta_from_mess(m)
        kitchen_code, kitchen_label = compute_live_kitchen_status(m, m_daily)
        cards.append(
            MarketplaceMessCard(
                id=m.id,
                name=m.name,
                slug=m.slug,
                category=m.category,
                area=m.area,
                city=m.city,
                description=m.description,
                is_open=m.is_open,
                bookings_paused=bool(getattr(m, "bookings_paused", False)),
                is_sold_out_today=bool(getattr(m, "is_sold_out_today", False)),
                holiday_mode=bool(getattr(m, "holiday_mode", False)),
                holiday_note=getattr(m, "holiday_note", None),
                live_kitchen_status=kitchen_code,
                live_kitchen_label=kitchen_label,
                is_pro=is_pro_active(m),
                plan_tier=effective_plan_tier(m),
                available_slots=list(m.available_slots or []),
                rating_avg=m.rating_avg,
                rating_count=m.rating_count,
                latitude=m.latitude,
                longitude=m.longitude,
                distance_km=dist_km,
                diet_summary=_derive_diet_summary(m),
                trust_score=t_score,
                trust_tier=t_tier,
                trust_status_label=t_label,
                cover_photo_url=cover_by_mess.get(m.id),
                has_individual_meals=has_ind,
                min_individual_price=min_ind_price,
                has_subscriptions=has_sub,
                min_subscription_price=min_sub_price,
                today_menu_preview=preview,
            )
        )

    sb = (sort_by or "rating").lower().strip()
    if sb == "distance" and lat is not None and lng is not None:
        cards.sort(key=lambda c: (c.distance_km is None, c.distance_km if c.distance_km is not None else 99999.0, -float(c.rating_avg)))
    elif sb == "price_asc":
        cards.sort(key=lambda c: (
            (c.min_individual_price is None and c.min_subscription_price is None),
            float(c.min_individual_price if c.min_individual_price is not None else (c.min_subscription_price or Decimal("999999"))),
        ))
    elif sb == "price_desc":
        cards.sort(key=lambda c: -float(c.min_subscription_price if c.min_subscription_price is not None else (c.min_individual_price or Decimal("0"))))
    else:
        # Verified Pro priority placement on default discovery ranking
        cards.sort(key=lambda c: (not c.is_pro, -float(c.rating_avg), c.name))

    paged = cards[offset : offset + effective_limit]
    set_cached_public_messes(cache_key, paged)
    return paged


@router.get("/compare", response_model=list[MessCompareItem])
async def compare_public_messes(
    ids: str = Query(..., description="Comma-separated list of up to 3 mess UUIDs"),
    lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    lng: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    db: AsyncSession = Depends(get_db),
) -> list[MessCompareItem]:
    raw_ids = [s.strip() for s in ids.split(",") if s.strip()]
    if not raw_ids:
        raise AppError("COMPARE_IDS_REQUIRED", "Select at least 1 mess to compare", status.HTTP_400_BAD_REQUEST)
    if len(raw_ids) > 3:
        raise AppError("COMPARE_LIMIT_EXCEEDED", "You can compare at most 3 messes side-by-side", status.HTTP_400_BAD_REQUEST)
    try:
        parsed_ids = [UUID(x) for x in raw_ids]
    except ValueError:
        raise AppError("INVALID_MESS_ID", "Invalid mess ID in compare list", status.HTTP_400_BAD_REQUEST)

    messes = (
        await db.scalars(
            select(Mess).where(Mess.id.in_(parsed_ids), Mess.status == "APPROVED", Mess.is_listed.is_(True))
        )
    ).all()
    mess_map = {m.id: m for m in messes}
    ordered = [mess_map[mid] for mid in parsed_ids if mid in mess_map]
    if not ordered:
        return []

    found_ids = [m.id for m in ordered]
    photos = (await db.scalars(select(MessPhoto).where(MessPhoto.mess_id.in_(found_ids)).order_by(MessPhoto.sort_order))).all()
    cover_by_mess: dict[UUID, str] = {}
    for p in photos:
        if p.mess_id not in cover_by_mess or p.is_cover:
            cover_by_mess[p.mess_id] = p.photo_url

    schedules = (await db.scalars(select(MealSchedule).where(MealSchedule.mess_id.in_(found_ids)))).all()
    sched_by_mess: dict[UUID, list[MealSchedule]] = {}
    for s in schedules:
        sched_by_mess.setdefault(s.mess_id, []).append(s)

    ind_configs = (
        await db.scalars(select(IndividualMealConfig).where(IndividualMealConfig.mess_id.in_(found_ids), IndividualMealConfig.is_enabled.is_(True)))
    ).all()
    ind_by_mess: dict[UUID, list[IndividualMealConfig]] = {}
    for c in ind_configs:
        ind_by_mess.setdefault(c.mess_id, []).append(c)

    plans = (
        await db.scalars(select(SubscriptionPlan).where(SubscriptionPlan.mess_id.in_(found_ids), SubscriptionPlan.is_active.is_(True)))
    ).all()
    plans_by_mess: dict[UUID, list[SubscriptionPlan]] = {}
    for p in plans:
        plans_by_mess.setdefault(p.mess_id, []).append(p)

    policies = (
        await db.scalars(
            select(MessPolicy).where(
                MessPolicy.mess_id.in_(found_ids),
                MessPolicy.policy_type == "SUBSCRIPTION",
                MessPolicy.is_current.is_(True),
            )
        )
    ).all()
    pol_by_mess = {p.mess_id: p for p in policies}

    result: list[MessCompareItem] = []
    for m in ordered:
        t_profile = await compute_mess_trust_profile(db, m, persist=True)
        m_ind = ind_by_mess.get(m.id, [])
        m_plans = plans_by_mess.get(m.id, [])
        m_scheds = sched_by_mess.get(m.id, [])
        pol = pol_by_mess.get(m.id)
        dist = _haversine_km(lat, lng, m.latitude, m.longitude) if (lat is not None and lng is not None and m.latitude is not None and m.longitude is not None) else None
        result.append(
            MessCompareItem(
                id=m.id,
                name=m.name,
                slug=m.slug,
                category=m.category,
                area=m.area,
                city=m.city,
                is_open=m.is_open,
                is_pro=is_pro_active(m),
                plan_tier=effective_plan_tier(m),
                available_slots=list(m.available_slots or []),
                rating_avg=float(m.rating_avg) if m.rating_count > 0 else None,
                rating_count=m.rating_count,
                latitude=m.latitude,
                longitude=m.longitude,
                distance_km=dist,
                diet_summary=_derive_diet_summary(m),
                trust_score=t_profile["score"],
                trust_tier=t_profile["tier"],
                trust_status_label=t_profile["label"],
                cover_photo_url=cover_by_mess.get(m.id),
                min_individual_price=float(min((c.price for c in m_ind))) if m_ind else None,
                min_subscription_price=float(min((p.price for p in m_plans))) if m_plans else None,
                schedules=[MealSchedulePublicOut(slot=s.slot, is_served=s.is_served, start_time=s.start_time, end_time=s.end_time) for s in m_scheds],
                subscription_plans=[
                    {
                        "id": str(p.id),
                        "name": p.name,
                        "plan_type": p.plan_type,
                        "duration_days": p.duration_days,
                        "total_meals": p.total_meals,
                        "included_slots": list(p.included_slots or []),
                        "price": float(p.price),
                    }
                    for p in m_plans
                ],
                pause_allowed=bool(pol.pause_allowed) if pol else None,
                cancellation_policy_summary=(
                    f"{pol.cancellation_deadline_hours}h notice • {pol.refund_rule}" if pol else None
                ),
            )
        )
    await db.commit()
    return result


@router.get("/messes/{slug}", response_model=MarketplaceMessDetail)
async def get_public_mess_detail(
    slug: str,
    db: AsyncSession = Depends(get_db),
) -> MarketplaceMessDetail:
    mess = await db.scalar(
        select(Mess).where(Mess.slug == slug, Mess.status == "APPROVED", Mess.is_listed.is_(True))
    )
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found or not publicly available", status.HTTP_404_NOT_FOUND)

    today = today_ist()
    photos = (
        await db.scalars(select(MessPhoto).where(MessPhoto.mess_id == mess.id).order_by(MessPhoto.sort_order))
    ).all()
    schedules = (await db.scalars(select(MealSchedule).where(MealSchedule.mess_id == mess.id))).all()
    daily_menus = (
        await db.scalars(
            select(DailyMenu).where(
                DailyMenu.mess_id == mess.id,
                DailyMenu.menu_date == today,
                DailyMenu.is_published.is_(True),
                DailyMenu.is_active.is_(True),
                DailyMenu.menu_status == "PUBLISHED",
            )
        )
    ).all()
    menu_items = (
        await db.scalars(select(MenuItem).where(MenuItem.mess_id == mess.id, MenuItem.is_available.is_(True)))
    ).all()
    ind_configs = (
        await db.scalars(select(IndividualMealConfig).where(IndividualMealConfig.mess_id == mess.id))
    ).all()
    plans = (
        await db.scalars(
            select(SubscriptionPlan).where(SubscriptionPlan.mess_id == mess.id, SubscriptionPlan.is_active.is_(True))
        )
    ).all()

    booked_rows = (
        await db.execute(
            select(IndividualMealOrder.slot, func.coalesce(func.sum(IndividualMealOrder.quantity), 0))
            .where(
                IndividualMealOrder.mess_id == mess.id,
                IndividualMealOrder.meal_date == today,
                IndividualMealOrder.order_status != "CANCELLED",
            )
            .group_by(IndividualMealOrder.slot)
        )
    ).all()
    booked_by_slot = {r[0]: int(r[1]) for r in booked_rows}

    ind_policy = await db.scalar(
        select(MessPolicy).where(
            MessPolicy.mess_id == mess.id,
            MessPolicy.policy_type == "INDIVIDUAL_MEAL",
            MessPolicy.is_current.is_(True),
        )
    )
    sub_policy = await db.scalar(
        select(MessPolicy).where(
            MessPolicy.mess_id == mess.id,
            MessPolicy.policy_type == "SUBSCRIPTION",
            MessPolicy.is_current.is_(True),
        )
    )

    ind_out = []
    for c in ind_configs:
        remaining = None
        if c.daily_limit is not None:
            remaining = max(0, c.daily_limit - booked_by_slot.get(c.slot, 0))
        ind_out.append(
            IndividualConfigPublicOut(
                slot=c.slot,
                is_enabled=c.is_enabled,
                price=c.price,
                daily_limit=c.daily_limit,
                remaining_today=remaining,
                cutoff_time=c.cutoff_time,
                is_cutoff_passed_today=is_cutoff_passed(today, c.cutoff_time),
            )
        )

    t_profile = await compute_mess_trust_profile(db, mess, persist=True)
    await db.commit()
    now_local = now_ist()
    now_hhmm = now_local.strftime("%H:%M")
    kitchen_code, kitchen_label = compute_live_kitchen_status(mess, daily_menus, now_local)

    return MarketplaceMessDetail(
        id=mess.id,
        name=mess.name,
        slug=mess.slug,
        category=mess.category,
        registered_address=mess.registered_address,
        area=mess.area,
        city=mess.city,
        pincode=mess.pincode,
        description=mess.description,
        contact_phone=mess.contact_phone,
        is_open=mess.is_open,
        bookings_paused=bool(getattr(mess, "bookings_paused", False)),
        is_sold_out_today=bool(getattr(mess, "is_sold_out_today", False)),
        holiday_mode=bool(getattr(mess, "holiday_mode", False)),
        holiday_note=getattr(mess, "holiday_note", None),
        live_kitchen_status=kitchen_code,
        live_kitchen_label=kitchen_label,
        is_pro=is_pro_active(mess),
        plan_tier=effective_plan_tier(mess),
        available_slots=list(mess.available_slots or []),
        rating_avg=mess.rating_avg,
        rating_count=mess.rating_count,
        latitude=mess.latitude,
        longitude=mess.longitude,
        diet_summary=_derive_diet_summary(mess),
        trust_score=t_profile["score"],
        trust_tier=t_profile["tier"],
        trust_status_label=t_profile["label"],
        photos=[
            {"id": str(p.id), "photo_url": p.photo_url, "is_cover": p.is_cover, "caption": p.caption}
            for p in photos
        ],
        schedules=[
            MealSchedulePublicOut(slot=s.slot, is_served=s.is_served, start_time=s.start_time, end_time=s.end_time)
            for s in schedules
        ],
        today_menus=[
            DailyMenuPublicOut(
                id=d.id,
                menu_date=d.menu_date,
                slot=d.slot,
                session_type=d.session_type or _SLOT_TO_SESSION.get(d.slot),
                title=d.title,
                items_summary=d.items_summary,
                dishes_text=d.dishes_text or d.items_summary,
                opening_time=d.opening_time or ("08:00" if d.slot == "BREAKFAST" else ("12:00" if d.slot == "LUNCH" else "19:30")),
                closing_time=d.closing_time or ("10:30" if d.slot == "BREAKFAST" else ("14:30" if d.slot == "LUNCH" else "22:00")),
                photo_url=d.photo_url,
                menu_status=getattr(d, "menu_status", "PUBLISHED"),
                meal_price=getattr(d, "meal_price", None),
                max_plates=getattr(d, "max_plates", None),
                booked_plates=int(getattr(d, "booked_plates", 0) or 0),
                remaining_plates=(
                    max(0, int(d.max_plates) - int(getattr(d, "booked_plates", 0) or 0))
                    if d.max_plates is not None
                    else None
                ),
                instructions=getattr(d, "instructions", None),
                is_closed_now=bool(d.closing_time and d.closing_time < now_hhmm),
                is_active=d.is_active,
                updated_at=d.updated_at,
            )
            for d in daily_menus
        ],
        menu_items=[
            MenuItemPublicOut(
                id=i.id,
                name=i.name,
                description=i.description,
                price=i.price,
                slot=i.slot,
                diet_type=i.diet_type,
                image_url=i.image_url,
                is_available=i.is_available,
            )
            for i in menu_items
        ],
        individual_meal_configs=ind_out,
        subscription_plans=[
            {
                "id": str(p.id),
                "name": p.name,
                "description": p.description,
                "plan_type": p.plan_type,
                "duration_days": p.duration_days,
                "total_meals": p.total_meals,
                "included_slots": list(p.included_slots or []),
                "price": float(p.price),
            }
            for p in plans
        ],
        individual_meal_policy=serialize_policy(ind_policy, mess.name) if ind_policy else None,
        subscription_policy=serialize_policy(sub_policy, mess.name) if sub_policy else None,
    )


@router.post("/individual-orders", response_model=IndividualMealOrderOut, status_code=status.HTTP_201_CREATED)
async def create_individual_meal_order(
    payload: IndividualMealOrderCreateRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> IndividualMealOrderOut:
    if not payload.policy_accepted:
        raise AppError(
            "POLICY_ACCEPTANCE_REQUIRED",
            "You must accept the mess's individual meal cancellation & refund policy before checkout",
            status.HTTP_400_BAD_REQUEST,
        )

    today = today_ist()
    if payload.meal_date < today or payload.meal_date > today + timedelta(days=7):
        raise AppError("INVALID_MEAL_DATE", "Meal date must be between today and 7 days ahead")

    mess = await db.scalar(select(Mess).where(Mess.id == payload.mess_id))
    if not mess or mess.status != "APPROVED" or not mess.is_listed:
        raise AppError("MESS_UNAVAILABLE", "This mess is not currently accepting marketplace orders")
    if getattr(mess, "holiday_mode", False):
        raise AppError("MESS_ON_HOLIDAY", mess.holiday_note or "This mess is currently on holiday", status.HTTP_400_BAD_REQUEST)
    if not mess.is_open or getattr(mess, "bookings_paused", False):
        raise AppError("MESS_CLOSED", "This mess is currently closed or pausing bookings", status.HTTP_400_BAD_REQUEST)
    if getattr(mess, "is_sold_out_today", False) and payload.meal_date == today:
        raise AppError("SOLD_OUT", "This mess is marked Sold Out for today", status.HTTP_409_CONFLICT)

    mapped_session = _SLOT_TO_SESSION.get(payload.slot)
    daily_menu = await db.scalar(
        select(DailyMenu)
        .where(
            DailyMenu.mess_id == mess.id,
            DailyMenu.menu_date == payload.meal_date,
            or_(DailyMenu.slot == payload.slot, DailyMenu.session_type == mapped_session),
            DailyMenu.menu_status.in_(("PUBLISHED", "CLOSED")),
        )
        .with_for_update()
    )

    if daily_menu:
        now_local = now_ist()
        if daily_menu.menu_status == "CLOSED" or (
            payload.meal_date == today
            and daily_menu.closing_time
            and now_local.strftime("%H:%M") > daily_menu.closing_time
        ):
            daily_menu.menu_status = "CLOSED"
            daily_menu.closed_at = now_local
            await db.commit()
            raise AppError(
                "MENU_CLOSED",
                f"Bookings for {mapped_session or payload.slot} closed at {daily_menu.closing_time}",
                status.HTTP_400_BAD_REQUEST,
            )
        if daily_menu.max_plates is not None and (daily_menu.booked_plates + payload.quantity) > daily_menu.max_plates:
            rem_plates = max(0, int(daily_menu.max_plates) - int(daily_menu.booked_plates))
            raise AppError(
                "DAILY_LIMIT_EXCEEDED",
                f"Only {rem_plates} plate(s) remaining for {mapped_session or payload.slot}",
                status.HTTP_409_CONFLICT,
            )

    # Lock config row to safely enforce daily_limit against concurrent orders
    cfg = await db.scalar(
        select(IndividualMealConfig)
        .where(IndividualMealConfig.mess_id == mess.id, IndividualMealConfig.slot == payload.slot)
        .with_for_update()
    )
    has_dynamic_price = bool(daily_menu and daily_menu.menu_status == "PUBLISHED" and daily_menu.meal_price is not None)
    if (not cfg or not cfg.is_enabled) and not has_dynamic_price:
        raise AppError("SLOT_DISABLED", f"Single meal orders are not enabled for {payload.slot}")

    if cfg and cfg.cutoff_time and is_cutoff_passed(payload.meal_date, cfg.cutoff_time):
        raise AppError(
            "CUTOFF_PASSED",
            f"Order cutoff time ({cfg.cutoff_time}) for {payload.slot} on {payload.meal_date.isoformat()} has passed",
            status.HTTP_400_BAD_REQUEST,
        )

    if cfg and cfg.daily_limit is not None:
        booked_qty = (
            await db.scalar(
                select(func.coalesce(func.sum(IndividualMealOrder.quantity), 0)).where(
                    IndividualMealOrder.mess_id == mess.id,
                    IndividualMealOrder.meal_date == payload.meal_date,
                    IndividualMealOrder.slot == payload.slot,
                    IndividualMealOrder.order_status != "CANCELLED",
                )
            )
            or 0
        )
        if booked_qty + payload.quantity > cfg.daily_limit:
            remaining = max(0, cfg.daily_limit - booked_qty)
            raise AppError(
                "DAILY_LIMIT_EXCEEDED",
                f"Only {remaining} single meals remaining for {payload.slot} on {payload.meal_date.isoformat()}",
                status.HTTP_409_CONFLICT,
            )

    policy = await db.scalar(
        select(MessPolicy).where(
            MessPolicy.mess_id == mess.id,
            MessPolicy.policy_type == "INDIVIDUAL_MEAL",
            MessPolicy.is_current.is_(True),
        )
    )
    if not policy:
        raise AppError("POLICY_MISSING", "Mess individual meal policy is unavailable", status.HTTP_500_INTERNAL_SERVER_ERROR)

    snapshot = serialize_policy(policy, mess.name)
    acceptance = PolicyAcceptance(
        user_id=auth.user.id,
        mess_id=mess.id,
        policy_id=policy.id,
        policy_type=policy.policy_type,
        policy_version=policy.version_number,
        policy_snapshot=snapshot,
    )
    db.add(acceptance)
    await db.flush()

    unit_price = (
        daily_menu.meal_price
        if (daily_menu and daily_menu.meal_price is not None)
        else cfg.price
    )
    total_amount = unit_price * payload.quantity

    if daily_menu:
        daily_menu.booked_plates = int(getattr(daily_menu, "booked_plates", 0) or 0) + payload.quantity

    order = IndividualMealOrder(
        order_code=generate_order_code(),
        mess_id=mess.id,
        student_id=auth.user.id,
        policy_acceptance_id=acceptance.id,
        meal_date=payload.meal_date,
        slot=payload.slot,
        quantity=payload.quantity,
        unit_price=unit_price,
        total_amount=total_amount,
        payment_status="UNPAID",
        order_status="PENDING_PAYMENT",
        daily_menu_id=daily_menu.id if daily_menu else None,
        booked_session_type=(daily_menu.session_type or mapped_session) if daily_menu else mapped_session,
        booked_dishes_text=(daily_menu.dishes_text or daily_menu.items_summary) if daily_menu else None,
        booked_title=daily_menu.title if daily_menu else None,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(order)
    await db.flush()

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess.id,
        action="INDIVIDUAL_ORDER_CREATED",
        entity_type="INDIVIDUAL_MEAL_ORDER",
        entity_id=str(order.id),
        summary=f"Created single-meal order {order.order_code} ({payload.quantity}x {payload.slot}) - PENDING_PAYMENT",
        after_data={"policy_version": policy.version_number, "total_amount": float(total_amount)},
    )
    await db.commit()
    await db.refresh(order)
    await db.refresh(acceptance)

    return IndividualMealOrderOut(
        id=order.id,
        order_code=order.order_code,
        mess_id=mess.id,
        mess_name=mess.name,
        mess_area=mess.area,
        student_id=order.student_id,
        meal_date=order.meal_date,
        slot=order.slot,
        quantity=order.quantity,
        unit_price=order.unit_price,
        total_amount=order.total_amount,
        payment_status=order.payment_status,
        order_status=order.order_status,
        daily_menu_id=order.daily_menu_id,
        booked_session_type=order.booked_session_type,
        booked_dishes_text=order.booked_dishes_text,
        booked_title=order.booked_title,
        notes=order.notes,
        policy_acceptance=PolicyAcceptanceOut(
            id=acceptance.id,
            policy_id=acceptance.policy_id,
            policy_type=acceptance.policy_type,
            policy_version=acceptance.policy_version,
            policy_snapshot=acceptance.policy_snapshot,
            accepted_at=acceptance.accepted_at,
        ),
        created_at=order.created_at,
    )


@router.get("/my-orders", response_model=list[IndividualMealOrderOut])
async def list_my_individual_orders(
    response: Response,
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> list[IndividualMealOrderOut]:
    effective_limit = min(limit, 50)
    response.headers["X-Limit"] = str(effective_limit)
    response.headers["X-Offset"] = str(offset)
    orders = (
        await db.scalars(
            select(IndividualMealOrder)
            .where(IndividualMealOrder.student_id == auth.user.id)
            .order_by(desc(IndividualMealOrder.created_at))
            .limit(effective_limit)
            .offset(offset)
        )
    ).all()
    if not orders:
        return []

    mess_ids = {o.mess_id for o in orders}
    mess_map = {
        m.id: m for m in (await db.scalars(select(Mess).where(Mess.id.in_(mess_ids)))).all()
    }
    acc_ids = {o.policy_acceptance_id for o in orders}
    acc_map = {
        a.id: a for a in (await db.scalars(select(PolicyAcceptance).where(PolicyAcceptance.id.in_(acc_ids)))).all()
    }

    result = []
    for o in orders:
        m = mess_map[o.mess_id]
        a = acc_map[o.policy_acceptance_id]
        result.append(
            IndividualMealOrderOut(
                id=o.id,
                order_code=o.order_code,
                mess_id=o.mess_id,
                mess_name=m.name,
                mess_area=m.area,
                student_id=o.student_id,
                meal_date=o.meal_date,
                slot=o.slot,
                quantity=o.quantity,
                unit_price=o.unit_price,
                total_amount=o.total_amount,
                payment_status=o.payment_status,
                order_status=o.order_status,
                daily_menu_id=o.daily_menu_id,
                booked_session_type=o.booked_session_type,
                booked_dishes_text=o.booked_dishes_text,
                booked_title=o.booked_title,
                notes=o.notes,
                policy_acceptance=PolicyAcceptanceOut(
                    id=a.id,
                    policy_id=a.policy_id,
                    policy_type=a.policy_type,
                    policy_version=a.policy_version,
                    policy_snapshot=a.policy_snapshot,
                    accepted_at=a.accepted_at,
                ),
                created_at=o.created_at,
            )
        )
    return result


@router.get("/my-orders/{order_id}", response_model=IndividualMealOrderOut)
async def get_my_individual_order(
    order_id: UUID,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> IndividualMealOrderOut:
    order = await db.scalar(select(IndividualMealOrder).where(IndividualMealOrder.id == order_id))
    if not order:
        raise AppError("ORDER_NOT_FOUND", "Order not found", status.HTTP_404_NOT_FOUND)
    if order.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Access denied for another student's order", status.HTTP_403_FORBIDDEN)

    mess = await db.scalar(select(Mess).where(Mess.id == order.mess_id))
    acc = await db.scalar(select(PolicyAcceptance).where(PolicyAcceptance.id == order.policy_acceptance_id))
    return IndividualMealOrderOut(
        id=order.id,
        order_code=order.order_code,
        mess_id=order.mess_id,
        mess_name=mess.name if mess else "Mess",
        mess_area=mess.area if mess else "",
        student_id=order.student_id,
        meal_date=order.meal_date,
        slot=order.slot,
        quantity=order.quantity,
        unit_price=order.unit_price,
        total_amount=order.total_amount,
        payment_status=order.payment_status,
        order_status=order.order_status,
        daily_menu_id=order.daily_menu_id,
        booked_session_type=order.booked_session_type,
        booked_dishes_text=order.booked_dishes_text,
        booked_title=order.booked_title,
        notes=order.notes,
        policy_acceptance=PolicyAcceptanceOut(
            id=acc.id,
            policy_id=acc.policy_id,
            policy_type=acc.policy_type,
            policy_version=acc.policy_version,
            policy_snapshot=acc.policy_snapshot,
            accepted_at=acc.accepted_at,
        ),
        created_at=order.created_at,
    )


@router.post("/my-orders/{order_id}/cancel", response_model=IndividualMealOrderOut)
async def cancel_my_individual_order(
    order_id: UUID,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> IndividualMealOrderOut:
    order = await db.scalar(select(IndividualMealOrder).where(IndividualMealOrder.id == order_id).with_for_update())
    if not order:
        raise AppError("ORDER_NOT_FOUND", "Order not found", status.HTTP_404_NOT_FOUND)
    if order.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Access denied for another student's order", status.HTTP_403_FORBIDDEN)
    if order.order_status in {"COMPLETED", "CANCELLED"}:
        raise AppError("ORDER_NOT_CANCELLABLE", f"Cannot cancel order in {order.order_status} state", status.HTTP_400_BAD_REQUEST)

    order.order_status = "CANCELLED"
    if order.daily_menu_id:
        dm = await db.scalar(select(DailyMenu).where(DailyMenu.id == order.daily_menu_id).with_for_update())
        if dm:
            dm.booked_plates = max(0, int(dm.booked_plates or 0) - int(order.quantity or 1))

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=order.mess_id,
        action="INDIVIDUAL_ORDER_CANCELLED",
        entity_type="INDIVIDUAL_MEAL_ORDER",
        entity_id=str(order.id),
        summary=f"Cancelled individual order {order.order_code}",
    )
    await db.commit()
    await db.refresh(order)

    mess = await db.scalar(select(Mess).where(Mess.id == order.mess_id))
    acc = await db.scalar(select(PolicyAcceptance).where(PolicyAcceptance.id == order.policy_acceptance_id))
    return IndividualMealOrderOut(
        id=order.id,
        order_code=order.order_code,
        mess_id=order.mess_id,
        mess_name=mess.name if mess else "Mess",
        mess_area=mess.area if mess else "",
        student_id=order.student_id,
        meal_date=order.meal_date,
        slot=order.slot,
        quantity=order.quantity,
        unit_price=order.unit_price,
        total_amount=order.total_amount,
        payment_status=order.payment_status,
        order_status=order.order_status,
        daily_menu_id=order.daily_menu_id,
        booked_session_type=order.booked_session_type,
        booked_dishes_text=order.booked_dishes_text,
        booked_title=order.booked_title,
        notes=order.notes,
        policy_acceptance=PolicyAcceptanceOut(
            id=acc.id,
            policy_id=acc.policy_id,
            policy_type=acc.policy_type,
            policy_version=acc.policy_version,
            policy_snapshot=acc.policy_snapshot,
            accepted_at=acc.accepted_at,
        ),
        created_at=order.created_at,
    )
