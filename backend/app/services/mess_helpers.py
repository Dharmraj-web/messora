import re
import secrets
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import (
    DailyMenu,
    IndividualMealConfig,
    MealSchedule,
    Mess,
    MessPolicy,
    User,
)


def now_ist() -> datetime:
    settings = get_settings()
    return datetime.now(ZoneInfo(settings.TIMEZONE))


def today_ist() -> date:
    return now_ist().date()


def parse_hhmm(value: Optional[str]) -> Optional[time]:
    if not value:
        return None
    try:
        parts = value.strip().split(":")
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except (ValueError, IndexError):
        return None


def is_cutoff_passed(meal_date: date, cutoff_time_str: Optional[str]) -> bool:
    if not cutoff_time_str:
        return False
    today = today_ist()
    if meal_date < today:
        return True
    if meal_date > today:
        return False
    cutoff = parse_hhmm(cutoff_time_str)
    if not cutoff:
        return False
    return now_ist().time() > cutoff


def compute_live_kitchen_status(
    mess: Mess,
    today_menus: Optional[list[DailyMenu]] = None,
    current_dt: Optional[datetime] = None,
) -> tuple[str, str]:
    """Server-computed live kitchen state in Asia/Kolkata."""
    if getattr(mess, "holiday_mode", False):
        return "HOLIDAY", "Mess on Holiday"
    if not mess.is_open or getattr(mess, "bookings_paused", False):
        return "CLOSED", "Kitchen Closed"
    if getattr(mess, "is_sold_out_today", False):
        return "SOLD_OUT", "Sold Out"

    menus = today_menus or []
    now_local = current_dt or now_ist()
    now_hhmm = now_local.strftime("%H:%M")

    published = [
        m for m in menus if getattr(m, "menu_status", "PUBLISHED") == "PUBLISHED" and m.is_active and m.is_published
    ]
    if not published:
        return "PREPARING", "Preparing Today's Meals"

    open_now = [
        m
        for m in published
        if (not m.closing_time or m.closing_time >= now_hhmm)
    ]
    if not open_now:
        return "CLOSED", "Kitchen Closed"

    limited = False
    all_sold_out = True
    for m in open_now:
        if m.max_plates is None:
            all_sold_out = False
        else:
            rem = max(0, int(m.max_plates) - int(getattr(m, "booked_plates", 0) or 0))
            if rem > 0:
                all_sold_out = False
                if rem <= 5 or rem <= max(1, int(m.max_plates * 0.15)):
                    limited = True

    if all_sold_out:
        return "SOLD_OUT", "Sold Out"
    if limited:
        return "LIMITED_PLATES", "Limited Plates Remaining"
    return "ACCEPTING_BOOKINGS", "Accepting Bookings"


async def close_expired_daily_menus(
    db: AsyncSession,
    *,
    current_dt: Optional[datetime] = None,
) -> int:
    """Mark PUBLISHED daily menus past their date or Asia/Kolkata closing_time as CLOSED."""
    now_local = current_dt or now_ist()
    today_d = now_local.date()
    now_hhmm = now_local.strftime("%H:%M")

    res_past_dates = await db.execute(
        update(DailyMenu)
        .where(DailyMenu.menu_status == "PUBLISHED", DailyMenu.menu_date < today_d)
        .values(menu_status="CLOSED", closed_at=now_local)
    )
    rows_today = (
        await db.scalars(
            select(DailyMenu).where(
                DailyMenu.menu_status == "PUBLISHED",
                DailyMenu.menu_date == today_d,
                DailyMenu.closing_time.is_not(None),
            )
        )
    ).all()
    closed_today = 0
    for d in rows_today:
        if d.closing_time and d.closing_time < now_hhmm:
            d.menu_status = "CLOSED"
            d.closed_at = now_local
            closed_today += 1

    return int(res_past_dates.rowcount or 0) + closed_today


def slugify_mess_name(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return base or "mess"


async def generate_unique_slug(db: AsyncSession, name: str, exclude_mess_id=None) -> str:
    base = slugify_mess_name(name)
    candidate = base
    suffix = 2
    while True:
        query = select(Mess.id).where(Mess.slug == candidate)
        if exclude_mess_id is not None:
            query = query.where(Mess.id != exclude_mess_id)
        existing = await db.scalar(query)
        if not existing:
            return candidate
        candidate = f"{base}-{suffix}"
        suffix += 1


def generate_order_code() -> str:
    stamp = now_ist().strftime("%Y%m%d")
    rand = secrets.token_hex(3).upper()
    return f"MSO-{stamp}-{rand}"


def serialize_policy(policy: MessPolicy, mess_name: Optional[str] = None) -> dict[str, Any]:
    data = {
        "id": str(policy.id),
        "mess_id": str(policy.mess_id),
        "policy_type": policy.policy_type,
        "version_number": policy.version_number,
        "is_current": policy.is_current,
        "cancellation_allowed": policy.cancellation_allowed,
        "cancellation_deadline_hours": policy.cancellation_deadline_hours,
        "refund_rule": policy.refund_rule,
        "refund_percentage": policy.refund_percentage,
        "carry_forward_allowed": policy.carry_forward_allowed,
        "pause_allowed": policy.pause_allowed,
        "extension_allowed": policy.extension_allowed,
        "custom_terms": policy.custom_terms,
        "created_at": policy.created_at.isoformat() if policy.created_at else None,
    }
    if mess_name:
        data["mess_name"] = mess_name
    return data


async def initialize_mess_defaults(
    db: AsyncSession,
    *,
    mess: Mess,
    actor: Optional[User] = None,
) -> None:
    """Create default meal schedules, individual configs, and version 1 policies for a new mess."""
    default_timings = [
        ("BREAKFAST", "07:30", "10:00", Decimal("50.00")),
        ("LUNCH", "12:00", "14:30", Decimal("75.00")),
        ("DINNER", "19:30", "22:00", Decimal("70.00")),
    ]
    slots_set = set(mess.available_slots or [])
    for slot, start_t, end_t, default_price in default_timings:
        served = slot in slots_set
        db.add(
            MealSchedule(
                mess_id=mess.id,
                slot=slot,
                is_served=served,
                start_time=start_t,
                end_time=end_t,
            )
        )
        db.add(
            IndividualMealConfig(
                mess_id=mess.id,
                slot=slot,
                is_enabled=False,
                price=default_price,
                daily_limit=None,
                cutoff_time=None,
            )
        )

    db.add(
        MessPolicy(
            mess_id=mess.id,
            policy_type="INDIVIDUAL_MEAL",
            version_number=1,
            is_current=True,
            cancellation_allowed=True,
            cancellation_deadline_hours=2,
            refund_rule="FULL_REFUND",
            refund_percentage=100,
            carry_forward_allowed=False,
            pause_allowed=False,
            extension_allowed=False,
            custom_terms="Single meals may be cancelled up to 2 hours before the meal slot starts.",
            created_by_id=actor.id if actor else None,
        )
    )
    db.add(
        MessPolicy(
            mess_id=mess.id,
            policy_type="SUBSCRIPTION",
            version_number=1,
            is_current=True,
            cancellation_allowed=True,
            cancellation_deadline_hours=48,
            refund_rule="PRO_RATA",
            refund_percentage=80,
            carry_forward_allowed=True,
            pause_allowed=True,
            extension_allowed=True,
            custom_terms="Unused meals can be paused with 12-hour advance notice; pro-rata refund applies on valid cancellation.",
            created_by_id=actor.id if actor else None,
        )
    )
