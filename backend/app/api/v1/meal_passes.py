import time
from collections import defaultdict
from datetime import date, datetime, time as dt_time
from typing import Optional
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import (
    AuthContext,
    PERMISSION_EQUIVALENTS,
    get_current_auth,
    get_db,
    require_mess_permission,
    require_roles,
)
from app.core.errors import AppError
from app.db.models import (
    AttendanceRecord,
    IndividualMealOrder,
    MealPass,
    Mess,
    PolicyAcceptance,
    Subscription,
    SubscriptionPlan,
    User,
)
from app.schemas.phase4_to_6 import (
    MealPassCancelRequest,
    MealPassClaimRequest,
    MealPassVerifyRequest,
)
from app.services.audit import record_audit_log
from app.services.mess_helpers import now_ist, today_ist
from app.services.notifications import send_notification
from app.services.pass_engine import (
    compute_slot_bounds,
    create_meal_pass,
    expire_stale_passes,
    generate_qr_token,
    get_slot_window_times,
    verify_qr_hmac_for_pass,
    verify_qr_payload,
)
from app.services.plan_service import require_pro

router = APIRouter(tags=["Digital Meal Passes"])

# In-memory failed fallback-code rate limit: staff_user_id -> list[timestamps]
_FALLBACK_FAIL_TIMESTAMPS: dict[UUID, list[float]] = defaultdict(list)


def _mask_mobile(mobile: Optional[str]) -> str:
    if not mobile or len(mobile) < 4:
        return "******"
    return f"******{mobile[-4:]}"


async def _serialize_pass_public(db: AsyncSession, mp: MealPass) -> dict:
    """Never exposes pass_secret."""
    mess = await db.scalar(select(Mess).where(Mess.id == mp.mess_id))
    student = await db.scalar(select(User).where(User.id == mp.student_id))
    label = "Single Meal"
    if mp.entitlement_type == "SUBSCRIPTION" and mp.subscription_id:
        sub = await db.scalar(select(Subscription).where(Subscription.id == mp.subscription_id))
        if sub:
            plan = await db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.id == sub.plan_id))
            label = plan.name if plan else "Monthly Subscription"
    elif mp.individual_order_id:
        order = await db.scalar(select(IndividualMealOrder).where(IndividualMealOrder.id == mp.individual_order_id))
        if order:
            label = f"Single Meal ({order.order_code})"

    _, end_s = await get_slot_window_times(db, mp.mess_id, mp.meal_slot)

    return {
        "id": str(mp.id),
        "mess_id": str(mp.mess_id),
        "mess_name": mess.name if mess else "Mess",
        "mess_area": mess.area if mess else "",
        "mess_slug": mess.slug if mess else "",
        "student_id": str(mp.student_id),
        "student_name": student.full_name if student else "Student",
        "student_mobile_masked": _mask_mobile(student.mobile_number if student else None),
        "entitlement_type": mp.entitlement_type,
        "subscription_id": str(mp.subscription_id) if mp.subscription_id else None,
        "individual_order_id": str(mp.individual_order_id) if mp.individual_order_id else None,
        "plan_or_order_label": label,
        "meal_date": mp.meal_date.isoformat(),
        "meal_slot": mp.meal_slot,
        "slot_end_time": end_s,
        "status": mp.status,
        "fallback_code": mp.fallback_code,
        "verified_at": mp.verified_at.isoformat() if mp.verified_at else None,
        "served_at": mp.served_at.isoformat() if mp.served_at else None,
        "expires_at": mp.expires_at.isoformat(),
        "created_at": mp.created_at.isoformat(),
    }


@router.post("/student/passes/claim", status_code=status.HTTP_201_CREATED)
async def claim_subscription_meal_pass(
    payload: MealPassClaimRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = get_settings()
    target_date = payload.meal_date or today_ist()
    today = today_ist()
    if target_date < today:
        raise AppError("PAST_MEAL_DATE", "Cannot claim a meal pass for a past date", status.HTTP_400_BAD_REQUEST)

    sub = await db.scalar(
        select(Subscription).where(Subscription.id == payload.subscription_id).with_for_update()
    )
    if not sub:
        raise AppError("SUBSCRIPTION_NOT_FOUND", "Subscription not found", status.HTTP_404_NOT_FOUND)
    if sub.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Cannot claim a pass for another student's subscription", status.HTTP_403_FORBIDDEN)
    if sub.subscription_status != "ACTIVE":
        raise AppError(
            "SUBSCRIPTION_INACTIVE",
            "Subscription must be ACTIVE (approved & paid) before claiming a meal pass",
            status.HTTP_400_BAD_REQUEST,
        )
    if payload.meal_slot not in (sub.included_slots or []):
        raise AppError(
            "SLOT_NOT_INCLUDED",
            f"Your subscription plan does not include {payload.meal_slot}",
            status.HTTP_400_BAD_REQUEST,
        )
    if sub.start_date and target_date < sub.start_date:
        raise AppError("BEFORE_START_DATE", "Meal date is before subscription start date", status.HTTP_400_BAD_REQUEST)
    if sub.end_date and target_date > sub.end_date:
        raise AppError("AFTER_END_DATE", "Meal date is after subscription end date", status.HTTP_400_BAD_REQUEST)
    if sub.plan_type == "MEAL_COUNT" and (sub.remaining_meals is None or sub.remaining_meals <= 0):
        raise AppError("NO_MEALS_REMAINING", "No meals remaining in your flex meal pack", status.HTTP_400_BAD_REQUEST)

    # NOTE: Intentionally does NOT check individual_meal_configs.is_enabled!
    # Subscription entitlements override individual meal toggles.

    existing = await db.scalar(
        select(MealPass).where(
            MealPass.subscription_id == sub.id,
            MealPass.meal_date == target_date,
            MealPass.meal_slot == payload.meal_slot,
            MealPass.status.notin_(["CANCELLED", "EXPIRED"]),
        )
    )
    if existing:
        raise AppError(
            "DUPLICATE_MEAL_PASS",
            f"You already have an active {payload.meal_slot} pass for {target_date.isoformat()}",
            status.HTTP_409_CONFLICT,
        )

    start_s, end_s = await get_slot_window_times(db, sub.mess_id, payload.meal_slot)
    _, end_dt = compute_slot_bounds(target_date, start_s, end_s)
    if not settings.is_development and now_ist() > end_dt:
        raise AppError("MEAL_WINDOW_ENDED", f"{payload.meal_slot} window has ended for today", status.HTTP_400_BAD_REQUEST)

    mp = await create_meal_pass(
        db,
        mess_id=sub.mess_id,
        student_id=auth.user.id,
        entitlement_type="SUBSCRIPTION",
        meal_date=target_date,
        meal_slot=payload.meal_slot,
        subscription_id=sub.id,
    )
    if settings.is_development and mp.expires_at <= now_ist():
        tz = ZoneInfo(settings.TIMEZONE)
        mp.expires_at = datetime.combine(target_date, dt_time(23, 59, 59), tzinfo=tz)

    mess = await db.scalar(select(Mess).where(Mess.id == sub.mess_id))
    await send_notification(
        db,
        recipient_user_id=auth.user.id,
        mess_id=sub.mess_id,
        event_type="MEAL_PASS_GENERATED",
        title="Meal Pass Ready",
        body=f"Your {payload.meal_slot} pass at {mess.name if mess else 'Mess'} for {target_date.isoformat()} is ready (Code {mp.fallback_code}).",
        action_url=f"/passes/{mp.id}",
    )
    await db.commit()
    await db.refresh(mp)
    return await _serialize_pass_public(db, mp)


@router.get("/student/passes")
async def list_student_passes(
    status_group: Optional[str] = None,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    await expire_stale_passes(db, student_id=auth.user.id)
    await db.commit()

    stmt = select(MealPass).where(MealPass.student_id == auth.user.id)
    if status_group == "ACTIVE":
        stmt = stmt.where(MealPass.status.in_(["RESERVED", "VERIFIED"]))
    elif status_group == "HISTORY":
        stmt = stmt.where(MealPass.status.in_(["SERVED", "EXPIRED", "CANCELLED"]))
    passes = (await db.scalars(stmt.order_by(desc(MealPass.meal_date), desc(MealPass.created_at)))).all()
    return [await _serialize_pass_public(db, mp) for mp in passes]


@router.get("/student/passes/{pass_id}/live-token")
async def get_live_pass_token(
    pass_id: UUID,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await expire_stale_passes(db, student_id=auth.user.id)
    await db.commit()

    mp = await db.scalar(select(MealPass).where(MealPass.id == pass_id))
    if not mp:
        raise AppError("PASS_NOT_FOUND", "Meal pass not found", status.HTTP_404_NOT_FOUND)
    if mp.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Access denied for another student's pass", status.HTTP_403_FORBIDDEN)
    if mp.status not in {"RESERVED", "VERIFIED"}:
        raise AppError("PASS_NOT_ACTIVE", f"Pass is {mp.status}; live QR unavailable", status.HTTP_400_BAD_REQUEST)
    if mp.expires_at < now_ist():
        mp.status = "EXPIRED"
        await db.commit()
        raise AppError("PASS_EXPIRED", "Meal pass has expired", status.HTTP_400_BAD_REQUEST)

    qr_payload, expires_in = generate_qr_token(mp)
    details = await _serialize_pass_public(db, mp)
    return {
        "qr_payload": qr_payload,
        "expires_in_seconds": expires_in,
        "fallback_code": mp.fallback_code,
        "pass_details": details,
    }


@router.post("/student/passes/{pass_id}/cancel")
async def cancel_student_pass(
    pass_id: UUID,
    payload: MealPassCancelRequest = MealPassCancelRequest(),
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mp = await db.scalar(select(MealPass).where(MealPass.id == pass_id).with_for_update())
    if not mp:
        raise AppError("PASS_NOT_FOUND", "Meal pass not found", status.HTTP_404_NOT_FOUND)
    if mp.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Access denied", status.HTTP_403_FORBIDDEN)
    if mp.status != "RESERVED":
        raise AppError("CANNOT_CANCEL", f"Only RESERVED passes can be cancelled (current: {mp.status})")

    # Check frozen policy snapshot if subscription or order
    if mp.subscription_id:
        sub = await db.scalar(select(Subscription).where(Subscription.id == mp.subscription_id))
        if sub:
            acc = await db.scalar(select(PolicyAcceptance).where(PolicyAcceptance.id == sub.policy_acceptance_id))
            if acc and not acc.policy_snapshot.get("cancellation_allowed", True):
                raise AppError("POLICY_DISALLOWS_CANCELLATION", "Accepted policy does not permit cancellation")
    elif mp.individual_order_id:
        order = await db.scalar(select(IndividualMealOrder).where(IndividualMealOrder.id == mp.individual_order_id))
        if order:
            acc = await db.scalar(select(PolicyAcceptance).where(PolicyAcceptance.id == order.policy_acceptance_id))
            if acc and not acc.policy_snapshot.get("cancellation_allowed", True):
                raise AppError("POLICY_DISALLOWS_CANCELLATION", "Accepted policy does not permit cancellation")

    mp.status = "CANCELLED"
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mp.mess_id,
        action="MEAL_PASS_CANCELLED",
        entity_type="MEAL_PASS",
        entity_id=str(mp.id),
        summary=f"Student cancelled {mp.meal_slot} pass ({payload.reason or 'no reason'})",
    )
    await db.commit()
    return await _serialize_pass_public(db, mp)


# --- Staff Verification & Serving ---


def _check_fallback_rate_limit(staff_id: UUID) -> None:
    now = time.time()
    recent = [ts for ts in _FALLBACK_FAIL_TIMESTAMPS[staff_id] if now - ts < 60]
    _FALLBACK_FAIL_TIMESTAMPS[staff_id] = recent
    if len(recent) >= 5:
        raise AppError(
            "RATE_LIMIT_EXCEEDED",
            "Too many failed fallback code attempts; wait 60 seconds and try again.",
            status.HTTP_429_TOO_MANY_REQUESTS,
        )


def _record_fallback_failure(staff_id: UUID) -> None:
    _FALLBACK_FAIL_TIMESTAMPS[staff_id].append(time.time())


async def _apply_pass_redemption(
    db: AsyncSession,
    *,
    auth: AuthContext,
    mp: MealPass,
    audit_action: str = "MEAL_PASS_SERVED",
) -> None:
    """Atomically redeem a pass, insert unique AttendanceRecord, and update subscription/order counters."""
    now_local = now_ist()
    if not mp.verified_at:
        mp.verified_by_user_id = auth.user.id
        mp.verified_at = now_local
    mp.status = "SERVED"
    mp.served_by_user_id = auth.user.id
    mp.served_at = now_local

    att = AttendanceRecord(
        mess_id=mp.mess_id,
        student_id=mp.student_id,
        meal_pass_id=mp.id,
        meal_date=mp.meal_date,
        slot=mp.meal_slot,
        entitlement_type=mp.entitlement_type,
        attendance_status="PRESENT",
        redeemed_at=now_local,
        redeemed_by_employee_id=auth.user.id,
    )
    db.add(att)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(
            "ALREADY_REDEEMED",
            "Meal Already Redeemed — This meal has already been collected.",
            status.HTTP_409_CONFLICT,
        ) from exc

    if mp.entitlement_type == "SUBSCRIPTION" and mp.subscription_id:
        sub = await db.scalar(select(Subscription).where(Subscription.id == mp.subscription_id).with_for_update())
        if sub and sub.plan_type == "MEAL_COUNT" and sub.remaining_meals is not None:
            sub.remaining_meals = max(0, sub.remaining_meals - 1)
            if sub.remaining_meals == 0:
                sub.subscription_status = "EXPIRED"
    elif mp.entitlement_type == "INDIVIDUAL_MEAL" and mp.individual_order_id:
        order = await db.scalar(
            select(IndividualMealOrder).where(IndividualMealOrder.id == mp.individual_order_id).with_for_update()
        )
        if order:
            unserved_count = (
                await db.scalar(
                    select(func.count(MealPass.id)).where(
                        MealPass.individual_order_id == order.id,
                        MealPass.id != mp.id,
                        MealPass.status != "SERVED",
                    )
                )
                or 0
            )
            if unserved_count == 0:
                order.order_status = "COMPLETED"

    await send_notification(
        db,
        recipient_user_id=mp.student_id,
        mess_id=mp.mess_id,
        event_type="MEAL_SERVED",
        title="Meal Served — Enjoy Your Food!",
        body=f"Your {mp.meal_slot} meal at {auth.mess.name} was marked served. Leave a verified review anytime!",
        action_url=f"/mess/{auth.mess.slug}",
    )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action=audit_action,
        entity_type="MEAL_PASS",
        entity_id=str(mp.id),
        summary=f"Redeemed {mp.meal_slot} pass ({mp.entitlement_type}) and marked attendance",
    )


async def _load_locked_pass_for_scan(
    db: AsyncSession,
    *,
    auth: AuthContext,
    payload: MealPassVerifyRequest,
) -> MealPass:
    settings = get_settings()
    await expire_stale_passes(db, mess_id=auth.mess_id)

    mp: Optional[MealPass] = None
    if payload.qr_payload:
        pass_id, bucket, sig = verify_qr_payload(payload.qr_payload)
        if not pass_id or bucket is None or not sig:
            raise AppError("INVALID_QR_FORMAT", "Malformed QR payload", status.HTTP_400_BAD_REQUEST)
        mp = await db.scalar(select(MealPass).where(MealPass.id == pass_id).with_for_update())
        if not mp:
            raise AppError("PASS_NOT_FOUND", "Meal pass not found", status.HTTP_404_NOT_FOUND)
        if mp.mess_id != auth.mess_id:
            raise AppError("WRONG_MESS", "This meal pass belongs to a different mess!", status.HTTP_403_FORBIDDEN)

        ok, reason = verify_qr_hmac_for_pass(mp, bucket, sig)
        if not ok:
            raise AppError(
                reason,
                "QR code expired — ask student to show live pass (screenshots are blocked)."
                if reason == "QR_EXPIRED"
                else "Invalid QR signature",
                status.HTTP_400_BAD_REQUEST,
            )
    elif payload.fallback_code:
        _check_fallback_rate_limit(auth.user.id)
        today = today_ist()
        stmt = (
            select(MealPass)
            .where(
                MealPass.mess_id == auth.mess_id,
                MealPass.meal_date == today,
                MealPass.fallback_code == payload.fallback_code.strip(),
            )
            .with_for_update()
        )
        if payload.meal_slot:
            stmt = stmt.where(MealPass.meal_slot == payload.meal_slot)
        mp = await db.scalar(stmt)
        if not mp:
            _record_fallback_failure(auth.user.id)
            raise AppError("PASS_NOT_FOUND", "No matching pass found for fallback code today", status.HTTP_404_NOT_FOUND)
    else:
        raise AppError("MISSING_VERIFICATION_INPUT", "Provide qr_payload or fallback_code", status.HTTP_400_BAD_REQUEST)

    if mp.mess_id != auth.mess_id:
        raise AppError("WRONG_MESS", "This meal pass belongs to a different mess!", status.HTTP_403_FORBIDDEN)

    if mp.status in {"CANCELLED", "EXPIRED"} or mp.expires_at < now_ist():
        if mp.status not in {"CANCELLED", "EXPIRED", "SERVED"}:
            mp.status = "EXPIRED"
            await db.commit()
        if mp.status != "SERVED":
            raise AppError("PASS_EXPIRED_OR_CANCELLED", f"Pass is {mp.status}", status.HTTP_400_BAD_REQUEST)

    if not settings.is_development and mp.status != "SERVED":
        start_s, end_s = await get_slot_window_times(db, mp.mess_id, mp.meal_slot)
        start_dt, end_dt = compute_slot_bounds(mp.meal_date, start_s, end_s)
        now = now_ist()
        if not (start_dt <= now <= end_dt):
            raise AppError("OUTSIDE_MEAL_WINDOW", f"Outside {mp.meal_slot} serving hours", status.HTTP_400_BAD_REQUEST)

    return mp


@router.post("/passes/redeem")
async def redeem_meal_pass_atomic(
    payload: MealPassVerifyRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MEAL_PASSES")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Single atomic transaction: validate pass, mark REDEEMED/SERVED, and record AttendanceRecord."""
    mp = await _load_locked_pass_for_scan(db, auth=auth, payload=payload)

    if mp.status == "SERVED":
        redeemed_str = mp.served_at.isoformat() if mp.served_at else "earlier"
        raise AppError(
            "ALREADY_REDEEMED",
            f"Meal Already Redeemed — This meal has already been collected at {redeemed_str}.",
            status.HTTP_409_CONFLICT,
            details={"redeemed_at": redeemed_str, "served_at": redeemed_str},
        )

    await _apply_pass_redemption(db, auth=auth, mp=mp, audit_action="MEAL_PASS_REDEEMED")
    await db.commit()
    await db.refresh(mp)
    return {
        "redeemed": True,
        "message": "Meal pass redeemed and attendance recorded!",
        "pass": await _serialize_pass_public(db, mp),
    }


@router.post("/passes/verify")
async def verify_meal_pass(
    payload: MealPassVerifyRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MEAL_PASSES")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mp = await _load_locked_pass_for_scan(db, auth=auth, payload=payload)
    if mp.status == "SERVED":
        served_str = mp.served_at.isoformat() if mp.served_at else "earlier"
        raise AppError(
            "ALREADY_SERVED",
            f"Meal pass was ALREADY SERVED at {served_str}",
            status.HTTP_409_CONFLICT,
            details={"served_at": served_str},
        )

    if mp.status == "RESERVED":
        mp.status = "VERIFIED"
        mp.verified_by_user_id = auth.user.id
        mp.verified_at = now_ist()
        await record_audit_log(
            db,
            actor=auth.user,
            mess_id=auth.mess_id,
            action="MEAL_PASS_VERIFIED",
            entity_type="MEAL_PASS",
            entity_id=str(mp.id),
            summary=f"Verified {mp.meal_slot} pass ({mp.entitlement_type})",
        )
    await db.commit()
    await db.refresh(mp)
    return await _serialize_pass_public(db, mp)


@router.post("/passes/{pass_id}/serve")
async def serve_meal_pass(
    pass_id: UUID,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MEAL_PASSES")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mp = await db.scalar(select(MealPass).where(MealPass.id == pass_id).with_for_update())
    if not mp:
        raise AppError("PASS_NOT_FOUND", "Meal pass not found", status.HTTP_404_NOT_FOUND)
    if mp.mess_id != auth.mess_id:
        raise AppError("WRONG_MESS", "Access denied for another mess's pass", status.HTTP_403_FORBIDDEN)
    if mp.status == "SERVED":
        raise AppError(
            "ALREADY_SERVED",
            f"Meal pass was ALREADY SERVED at {mp.served_at.isoformat() if mp.served_at else 'earlier'}",
            status.HTTP_409_CONFLICT,
        )
    if mp.status != "VERIFIED":
        raise AppError(
            "NOT_VERIFIED",
            f"Pass must be VERIFIED before confirming served (current: {mp.status})",
            status.HTTP_400_BAD_REQUEST,
        )

    await _apply_pass_redemption(db, auth=auth, mp=mp, audit_action="MEAL_PASS_SERVED")
    await db.commit()
    await db.refresh(mp)
    return await _serialize_pass_public(db, mp)


@router.get("/owner/passes/today")
async def list_owner_passes_today(
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MEAL_PASSES")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    today = today_ist()
    await expire_stale_passes(db, mess_id=auth.mess_id)
    await db.commit()

    passes = (
        await db.scalars(
            select(MealPass)
            .where(MealPass.mess_id == auth.mess_id, MealPass.meal_date == today)
            .order_by(desc(MealPass.created_at))
        )
    ).all()
    items = [await _serialize_pass_public(db, mp) for mp in passes]
    served = [i for i in items if i["status"] == "SERVED"]
    return {
        "date": today.isoformat(),
        "total_today": len(items),
        "served_count": len(served),
        "passes": items,
    }


@router.get("/owner/reports/meals")
async def get_owner_meal_reports(
    meal_date: Optional[date] = None,
    auth: AuthContext = Depends(require_mess_permission("VIEW_REPORTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    target_date = meal_date or today_ist()
    if target_date != today_ist():
        require_pro(auth.mess, "attendance_history_export")
    rows = (
        await db.execute(
            select(MealPass.meal_slot, MealPass.entitlement_type, func.count(MealPass.id))
            .where(
                MealPass.mess_id == auth.mess_id,
                MealPass.meal_date == target_date,
                MealPass.status == "SERVED",
            )
            .group_by(MealPass.meal_slot, MealPass.entitlement_type)
        )
    ).all()

    by_slot = {"BREAKFAST": 0, "LUNCH": 0, "DINNER": 0}
    by_entitlement = {"SUBSCRIPTION": 0, "INDIVIDUAL_MEAL": 0}
    for slot, ent, cnt in rows:
        by_slot[slot] = by_slot.get(slot, 0) + int(cnt)
        by_entitlement[ent] = by_entitlement.get(ent, 0) + int(cnt)

    served_passes = (
        await db.scalars(
            select(MealPass)
            .where(
                MealPass.mess_id == auth.mess_id,
                MealPass.meal_date == target_date,
                MealPass.status == "SERVED",
            )
            .order_by(desc(MealPass.served_at))
            .limit(100)
        )
    ).all()

    return {
        "date": target_date.isoformat(),
        "total_served": sum(by_slot.values()),
        "by_slot": by_slot,
        "by_entitlement": by_entitlement,
        "served_log": [await _serialize_pass_public(db, mp) for mp in served_passes],
    }


@router.get("/owner/attendance")
async def list_owner_attendance(
    response: Response,
    meal_date: Optional[date] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    slot: Optional[str] = None,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    q: Optional[str] = None,
    limit: int = Query(default=30, ge=1),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if auth.user.role not in {"MESS_OWNER", "MESS_EMPLOYEE"} or not auth.mess_id or not auth.mess:
        raise AppError("FORBIDDEN", "Mess staff access required", status.HTTP_403_FORBIDDEN)
    if auth.mess.status != "APPROVED":
        raise AppError(
            "MESS_NOT_APPROVED",
            f"Mess status is {auth.mess.status}. Super Admin approval is required for operational access.",
            status.HTTP_403_FORBIDDEN,
        )
    allowed_att = (
        PERMISSION_EQUIVALENTS["MANAGE_MEAL_PASSES"]
        | PERMISSION_EQUIVALENTS["VIEW_REPORTS"]
    )
    if auth.user.role == "MESS_EMPLOYEE" and not (allowed_att & auth.permissions):
        raise AppError("PERMISSION_DENIED", "Requires MANAGE_MEAL_PASSES or VIEW_REPORTS", status.HTTP_403_FORBIDDEN)

    effective_limit = min(limit, 50)
    today = today_ist()
    if (meal_date and meal_date != today) or (date_from and date_from != today) or (date_to and date_to != today):
        require_pro(auth.mess, "attendance_history_export")
    await expire_stale_passes(db, mess_id=auth.mess_id)
    await db.commit()

    stmt = select(MealPass).where(MealPass.mess_id == auth.mess_id)
    if meal_date:
        stmt = stmt.where(MealPass.meal_date == meal_date)
    else:
        if date_from:
            stmt = stmt.where(MealPass.meal_date >= date_from)
        if date_to:
            stmt = stmt.where(MealPass.meal_date <= date_to)
        if not date_from and not date_to:
            stmt = stmt.where(MealPass.meal_date == today_ist())

    if slot and slot.upper() != "ALL":
        stmt = stmt.where(MealPass.meal_slot == slot.upper())
    if status_filter and status_filter.upper() != "ALL":
        stmt = stmt.where(MealPass.status == status_filter.upper())

    all_matching = (await db.scalars(stmt.order_by(desc(MealPass.created_at)))).all()
    items = [await _serialize_pass_public(db, mp) for mp in all_matching]
    if q and q.strip():
        needle = q.strip().lower()
        items = [
            i
            for i in items
            if needle in (i.get("student_name") or "").lower()
            or needle in (i.get("student_mobile") or "").lower()
            or needle in (i.get("fallback_code") or "").lower()
        ]

    by_slot = {"BREAKFAST": 0, "LUNCH": 0, "DINNER": 0}
    served_cnt = 0
    verified_only_cnt = 0
    for i in items:
        if i["status"] == "SERVED":
            served_cnt += 1
            by_slot[i["meal_slot"]] = by_slot.get(i["meal_slot"], 0) + 1
        elif i["status"] == "VERIFIED":
            verified_only_cnt += 1

    response.headers["X-Limit"] = str(effective_limit)
    response.headers["X-Offset"] = str(offset)
    return {
        "items": items[offset : offset + effective_limit],
        "total_matching": len(items),
        "summary": {
            "total": len(items),
            "served": served_cnt,
            "verified_only": verified_only_cnt,
            "by_slot": by_slot,
        },
    }


@router.get("/owner/attendance/summary")
async def get_owner_attendance_summary(
    meal_date: Optional[date] = None,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if auth.user.role not in {"MESS_OWNER", "MESS_EMPLOYEE"} or not auth.mess_id or not auth.mess:
        raise AppError("FORBIDDEN", "Mess staff access required", status.HTTP_403_FORBIDDEN)
    if auth.mess.status != "APPROVED":
        raise AppError("MESS_NOT_APPROVED", "Mess is not approved", status.HTTP_403_FORBIDDEN)
    allowed_att = PERMISSION_EQUIVALENTS["MANAGE_MEAL_PASSES"] | PERMISSION_EQUIVALENTS["VIEW_REPORTS"]
    if auth.user.role == "MESS_EMPLOYEE" and not (allowed_att & auth.permissions):
        raise AppError("PERMISSION_DENIED", "Requires attendance or reports permission", status.HTTP_403_FORBIDDEN)

    target_date = meal_date or today_ist()
    if target_date != today_ist():
        require_pro(auth.mess, "attendance_history_export")
    att_rows = (
        await db.scalars(
            select(AttendanceRecord).where(
                AttendanceRecord.mess_id == auth.mess_id,
                AttendanceRecord.meal_date == target_date,
            )
        )
    ).all()

    by_slot = {"BREAKFAST": 0, "LUNCH": 0, "DINNER": 0}
    for r in att_rows:
        by_slot[r.slot] = by_slot.get(r.slot, 0) + 1

    active_subs_count = (
        await db.scalar(
            select(func.count(Subscription.id)).where(
                Subscription.mess_id == auth.mess_id,
                Subscription.subscription_status == "ACTIVE",
            )
        )
        or 0
    )

    unused_paid_passes = (
        await db.scalars(
            select(MealPass).where(
                MealPass.mess_id == auth.mess_id,
                MealPass.meal_date == target_date,
                MealPass.entitlement_type == "INDIVIDUAL_MEAL",
                MealPass.status.in_(("RESERVED", "VERIFIED")),
            )
        )
    ).all()

    present_count = len(att_rows)
    absent_count = max(0, int(active_subs_count) - present_count)
    return {
        "date": target_date.isoformat(),
        "present_count": present_count,
        "absent_count": absent_count,
        "morning": by_slot["BREAKFAST"],
        "afternoon": by_slot["LUNCH"],
        "evening": by_slot["DINNER"],
        "by_slot": by_slot,
        "unused_paid_bookings_count": len(unused_paid_passes),
        "unused_paid_bookings": [await _serialize_pass_public(db, mp) for mp in unused_paid_passes[:30]],
    }
