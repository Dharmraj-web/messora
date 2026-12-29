import hashlib
import hmac
import secrets
import time
from datetime import date, datetime, timedelta
from typing import Optional
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import IndividualMealOrder, MealPass, MealSchedule
from app.services.mess_helpers import now_ist, parse_hhmm

QR_BUCKET_SECONDS = 45

DEFAULT_SLOT_WINDOWS = {
    "BREAKFAST": ("07:00", "10:30"),
    "LUNCH": ("11:30", "15:00"),
    "DINNER": ("19:00", "22:30"),
}


async def get_slot_window_times(db: AsyncSession, mess_id: UUID, meal_slot: str) -> tuple[str, str]:
    sched = await db.scalar(
        select(MealSchedule).where(MealSchedule.mess_id == mess_id, MealSchedule.slot == meal_slot)
    )
    if sched:
        return sched.start_time, sched.end_time
    return DEFAULT_SLOT_WINDOWS.get(meal_slot, ("00:00", "23:59"))


def compute_slot_bounds(meal_date: date, start_str: str, end_str: str) -> tuple[datetime, datetime]:
    settings = get_settings()
    tz = ZoneInfo(settings.TIMEZONE)
    st = parse_hhmm(start_str) or parse_hhmm("00:00")
    et = parse_hhmm(end_str) or parse_hhmm("23:59")
    assert st is not None and et is not None
    start_dt = datetime.combine(meal_date, st, tzinfo=tz) - timedelta(minutes=30)
    end_dt = datetime.combine(meal_date, et, tzinfo=tz) + timedelta(minutes=30)
    return start_dt, end_dt


async def generate_unique_fallback_code(
    db: AsyncSession, mess_id: UUID, meal_date: date, meal_slot: str
) -> str:
    for _ in range(30):
        code = f"{secrets.randbelow(900000) + 100000}"
        exists = await db.scalar(
            select(MealPass.id).where(
                MealPass.mess_id == mess_id,
                MealPass.meal_date == meal_date,
                MealPass.meal_slot == meal_slot,
                MealPass.fallback_code == code,
                MealPass.status.notin_(["CANCELLED", "EXPIRED"]),
            )
        )
        if not exists:
            return code
    return f"{secrets.randbelow(900000) + 100000}"


async def create_meal_pass(
    db: AsyncSession,
    *,
    mess_id: UUID,
    student_id: UUID,
    entitlement_type: str,
    meal_date: date,
    meal_slot: str,
    subscription_id: Optional[UUID] = None,
    individual_order_id: Optional[UUID] = None,
) -> MealPass:
    start_s, end_s = await get_slot_window_times(db, mess_id, meal_slot)
    _, expires_at = compute_slot_bounds(meal_date, start_s, end_s)
    code = await generate_unique_fallback_code(db, mess_id, meal_date, meal_slot)
    mp = MealPass(
        mess_id=mess_id,
        student_id=student_id,
        entitlement_type=entitlement_type,
        subscription_id=subscription_id,
        individual_order_id=individual_order_id,
        meal_date=meal_date,
        meal_slot=meal_slot,
        status="RESERVED",
        pass_secret=secrets.token_hex(32),
        fallback_code=code,
        expires_at=expires_at,
    )
    db.add(mp)
    await db.flush()
    return mp


async def create_passes_for_individual_order(
    db: AsyncSession,
    order: IndividualMealOrder,
) -> list[MealPass]:
    existing = (
        await db.scalars(
            select(MealPass).where(
                MealPass.individual_order_id == order.id,
                MealPass.status.notin_(["CANCELLED", "EXPIRED"]),
            )
        )
    ).all()
    if existing:
        return list(existing)

    passes: list[MealPass] = []
    for _ in range(order.quantity):
        mp = await create_meal_pass(
            db,
            mess_id=order.mess_id,
            student_id=order.student_id,
            entitlement_type="INDIVIDUAL_MEAL",
            meal_date=order.meal_date,
            meal_slot=order.slot,
            individual_order_id=order.id,
        )
        passes.append(mp)
    return passes


def generate_qr_token(meal_pass: MealPass, at_timestamp: Optional[float] = None) -> tuple[str, int]:
    now_ts = int(at_timestamp if at_timestamp is not None else time.time())
    bucket = now_ts // QR_BUCKET_SECONDS
    msg = f"{meal_pass.id}:{bucket}".encode("utf-8")
    sig = hmac.new(meal_pass.pass_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    expires_in = QR_BUCKET_SECONDS - (now_ts % QR_BUCKET_SECONDS)
    return f"MSR1|{meal_pass.id}|{bucket}|{sig}", expires_in


def verify_qr_payload(qr_payload: str) -> tuple[Optional[UUID], Optional[int], Optional[str]]:
    parts = qr_payload.strip().split("|")
    if len(parts) != 4 or parts[0] != "MSR1":
        return None, None, None
    try:
        pass_id = UUID(parts[1])
        bucket = int(parts[2])
        sig = parts[3]
        return pass_id, bucket, sig
    except ValueError:
        return None, None, None


def verify_qr_hmac_for_pass(
    meal_pass: MealPass, bucket: int, sig: str, at_timestamp: Optional[float] = None
) -> tuple[bool, str]:
    now_ts = int(at_timestamp if at_timestamp is not None else time.time())
    current_bucket = now_ts // QR_BUCKET_SECONDS
    if bucket < current_bucket - 1 or bucket > current_bucket + 1:
        return False, "QR_EXPIRED"

    msg = f"{meal_pass.id}:{bucket}".encode("utf-8")
    expected = hmac.new(meal_pass.pass_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return False, "INVALID_QR_SIGNATURE"
    return True, "OK"


async def expire_stale_passes(
    db: AsyncSession, *, mess_id: Optional[UUID] = None, student_id: Optional[UUID] = None
) -> None:
    now = now_ist()
    stmt = (
        update(MealPass)
        .where(
            MealPass.status.in_(["RESERVED", "VERIFIED"]),
            MealPass.expires_at < now,
        )
        .values(status="EXPIRED")
    )
    if mess_id is not None:
        stmt = stmt.where(MealPass.mess_id == mess_id)
    if student_id is not None:
        stmt = stmt.where(MealPass.student_id == student_id)
    await db.execute(stmt)
