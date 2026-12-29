from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_auth, get_db, require_mess_permission, require_owner_only
from app.core.errors import AppError
from app.db.models import (
    AuditLog,
    Complaint,
    DailyMenu,
    IndividualMealConfig,
    IndividualMealOrder,
    MealPass,
    MenuItem,
    MessStudent,
    Payment,
    Subscription,
    SubscriptionPlan,
    TrustScoreDispute,
)
from app.schemas.mess import AuditLogOut
from app.services.audit import record_audit_log
from app.services.cache_service import invalidate_public_mess_cache
from app.services.mess_helpers import compute_live_kitchen_status, today_ist
from app.services.notifications import notify_super_admins, send_notification
from app.services.plan_service import effective_plan_tier, is_pro_active, require_pro
from app.services.trust_service import compute_mess_trust_profile

router = APIRouter(prefix="/owner", tags=["Owner Dashboard & Reports"])


class TrustDisputeCreateRequest(BaseModel):
    reason: str = Field(..., min_length=15, max_length=1500)


class KitchenStatusUpdateRequest(BaseModel):
    is_open: Optional[bool] = None
    bookings_paused: Optional[bool] = None
    is_sold_out_today: Optional[bool] = None
    holiday_mode: Optional[bool] = None
    is_holiday_mode: Optional[bool] = None
    holiday_note: Optional[str] = Field(default=None, max_length=255)


@router.get("/dashboard")
async def get_owner_dashboard(
    range_key: str = Query(default="7d", alias="range", pattern="^(today|7d|30d|custom)$"),
    start_date_param: Optional[date] = Query(default=None, alias="start_date"),
    end_date_param: Optional[date] = Query(default=None, alias="end_date"),
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if auth.user.role not in {"MESS_OWNER", "MESS_EMPLOYEE"} or not auth.mess or not auth.mess_id:
        raise AppError("FORBIDDEN", "Mess staff access required", status.HTTP_403_FORBIDDEN)

    today = today_ist()
    mess_id = auth.mess_id
    is_employee = auth.user.role == "MESS_EMPLOYEE"

    # Compute requested chart/date window
    if range_key == "today":
        win_start, win_end = today, today
    elif range_key == "30d":
        win_start, win_end = today - timedelta(days=29), today
    elif range_key == "custom" and start_date_param and end_date_param:
        win_start = min(start_date_param, end_date_param)
        win_end = max(start_date_param, end_date_param)
        if (win_end - win_start).days > 90:
            win_start = win_end - timedelta(days=90)
    else:
        win_start, win_end = today - timedelta(days=6), today

    month_start = today.replace(day=1)

    served_today = (
        await db.scalar(
            select(func.count(MealPass.id)).where(
                MealPass.mess_id == mess_id,
                MealPass.meal_date == today,
                MealPass.status == "SERVED",
            )
        )
        or 0
    )

    ordered_today = (
        await db.scalar(
            select(func.coalesce(func.sum(IndividualMealOrder.quantity), 0)).where(
                IndividualMealOrder.mess_id == mess_id,
                IndividualMealOrder.meal_date == today,
                IndividualMealOrder.order_status != "CANCELLED",
            )
        )
        or 0
    )

    active_students = (
        await db.scalar(
            select(func.count(MessStudent.id)).where(
                MessStudent.mess_id == mess_id,
                MessStudent.status == "ACTIVE",
            )
        )
        or 0
    )

    active_subs_count = (
        await db.scalar(
            select(func.count(Subscription.id)).where(
                Subscription.mess_id == mess_id,
                Subscription.subscription_status == "ACTIVE",
            )
        )
        or 0
    )

    expiring_subs_count = (
        await db.scalar(
            select(func.count(Subscription.id)).where(
                Subscription.mess_id == mess_id,
                Subscription.subscription_status == "ACTIVE",
                Subscription.end_date.is_not(None),
                Subscription.end_date >= today,
                Subscription.end_date <= today + timedelta(days=7),
            )
        )
        or 0
    )

    expired_subs_count = (
        await db.scalar(
            select(func.count(Subscription.id)).where(
                Subscription.mess_id == mess_id,
                Subscription.subscription_status == "EXPIRED",
            )
        )
        or 0
    )

    # Renewals = students with >= 2 paid/activated subscriptions at this mess
    renewed_student_subq = (
        select(Subscription.student_id)
        .where(Subscription.mess_id == mess_id, Subscription.payment_status == "PAID")
        .group_by(Subscription.student_id)
        .having(func.count(Subscription.id) > 1)
    ).subquery()
    renewed_subs_count = await db.scalar(select(func.count()).select_from(renewed_student_subq)) or 0

    pending_complaints_count = (
        await db.scalar(
            select(func.count(Complaint.id)).where(
                Complaint.mess_id == mess_id,
                Complaint.status.in_(("SUBMITTED", "IN_PROGRESS")),
            )
        )
        or 0
    )

    pending_orders = (
        await db.scalar(
            select(func.count(IndividualMealOrder.id)).where(
                IndividualMealOrder.mess_id == mess_id,
                IndividualMealOrder.order_status == "PENDING_PAYMENT",
            )
        )
        or 0
    )

    pending_sub_approvals = (
        await db.scalar(
            select(func.count(Subscription.id)).where(
                Subscription.mess_id == mess_id,
                Subscription.request_status == "PENDING_APPROVAL",
            )
        )
        or 0
    )

    pending_payments_count = (
        await db.scalar(
            select(func.count(Payment.id)).where(
                Payment.mess_id == mess_id,
                Payment.status.in_(("PENDING_OWNER_APPROVAL", "PENDING_UPI_SUBMISSION", "PENDING_CASH_CONFIRMATION")),
            )
        )
        or 0
    )

    verified_payments_count = (
        await db.scalar(
            select(func.count(Payment.id)).where(
                Payment.mess_id == mess_id,
                Payment.status.in_(("VERIFIED", "APPROVED")),
            )
        )
        or 0
    )

    # Recorded & Estimated Revenue — strictly hidden from MESS_EMPLOYEE
    revenue_today: Optional[float] = None
    monthly_revenue: Optional[float] = None
    range_recorded_revenue: Optional[float] = None
    estimated_active_sub_revenue: Optional[float] = None

    if not is_employee:
        verified_paise_today = (
            await db.scalar(
                select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
                    Payment.mess_id == mess_id,
                    Payment.status.in_(("VERIFIED", "APPROVED")),
                    func.date(Payment.verified_at) == today,
                )
            )
            or 0
        )
        verified_paise_month = (
            await db.scalar(
                select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
                    Payment.mess_id == mess_id,
                    Payment.status.in_(("VERIFIED", "APPROVED")),
                    func.date(Payment.verified_at) >= month_start,
                    func.date(Payment.verified_at) <= today,
                )
            )
            or 0
        )
        verified_paise_range = (
            await db.scalar(
                select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
                    Payment.mess_id == mess_id,
                    Payment.status.in_(("VERIFIED", "APPROVED")),
                    func.date(Payment.verified_at) >= win_start,
                    func.date(Payment.verified_at) <= win_end,
                )
            )
            or 0
        )
        active_plan_total = (
            await db.scalar(
                select(func.coalesce(func.sum(SubscriptionPlan.price), Decimal("0.00")))
                .select_from(Subscription)
                .join(SubscriptionPlan, Subscription.plan_id == SubscriptionPlan.id)
                .where(
                    Subscription.mess_id == mess_id,
                    Subscription.subscription_status == "ACTIVE",
                )
            )
            or Decimal("0.00")
        )
        revenue_today = round(int(verified_paise_today) / 100, 2)
        monthly_revenue = round(int(verified_paise_month) / 100, 2)
        range_recorded_revenue = round(int(verified_paise_range) / 100, 2)
        estimated_active_sub_revenue = round(float(active_plan_total), 2)

    # Chart series across selected window
    pass_rows = (
        await db.execute(
            select(MealPass.meal_date, MealPass.status, func.count(MealPass.id))
            .where(
                MealPass.mess_id == mess_id,
                MealPass.meal_date >= win_start,
                MealPass.meal_date <= win_end,
                MealPass.status.in_(("SERVED", "VERIFIED")),
            )
            .group_by(MealPass.meal_date, MealPass.status)
        )
    ).all()
    served_by_day: dict[date, int] = {}
    verified_only_by_day: dict[date, int] = {}
    for d_row, st_row, cnt_row in pass_rows:
        if st_row == "SERVED":
            served_by_day[d_row] = served_by_day.get(d_row, 0) + int(cnt_row)
        else:
            verified_only_by_day[d_row] = verified_only_by_day.get(d_row, 0) + int(cnt_row)

    ord_rows = (
        await db.execute(
            select(IndividualMealOrder.meal_date, func.coalesce(func.sum(IndividualMealOrder.quantity), 0))
            .where(
                IndividualMealOrder.mess_id == mess_id,
                IndividualMealOrder.meal_date >= win_start,
                IndividualMealOrder.meal_date <= win_end,
                IndividualMealOrder.order_status != "CANCELLED",
            )
            .group_by(IndividualMealOrder.meal_date)
        )
    ).all()
    orders_by_day = {row[0]: int(row[1]) for row in ord_rows}

    rev_by_day: dict[date, float] = {}
    if not is_employee:
        pay_rows = (
            await db.execute(
                select(func.date(Payment.verified_at), func.coalesce(func.sum(Payment.amount_paise), 0))
                .where(
                    Payment.mess_id == mess_id,
                    Payment.status.in_(("VERIFIED", "APPROVED")),
                    func.date(Payment.verified_at) >= win_start,
                    func.date(Payment.verified_at) <= win_end,
                )
                .group_by(func.date(Payment.verified_at))
            )
        ).all()
        rev_by_day = {row[0]: round(int(row[1]) / 100, 2) for row in pay_rows}

    sub_rows = (
        await db.execute(
            select(func.date(Subscription.created_at), func.count(Subscription.id))
            .where(
                Subscription.mess_id == mess_id,
                func.date(Subscription.created_at) >= win_start,
                func.date(Subscription.created_at) <= win_end,
            )
            .group_by(func.date(Subscription.created_at))
        )
    ).all()
    subs_by_day = {row[0]: int(row[1]) for row in sub_rows}

    sales_overview = []
    attendance_trends = []
    subscription_growth = []
    total_days = (win_end - win_start).days + 1
    for offset in range(total_days):
        d = win_start + timedelta(days=offset)
        label = d.strftime("%d %b")
        sales_overview.append(
            {
                "date": label,
                "meals": served_by_day.get(d, 0),
                "orders": orders_by_day.get(d, 0),
                "revenue": rev_by_day.get(d, 0.0) if not is_employee else None,
            }
        )
        attendance_trends.append(
            {
                "date": label,
                "served": served_by_day.get(d, 0),
                "verified_only": verified_only_by_day.get(d, 0),
            }
        )
        subscription_growth.append(
            {
                "date": label,
                "requests": subs_by_day.get(d, 0),
            }
        )

    # Meal popularity breakdown across selected range
    slot_pass_rows = (
        await db.execute(
            select(MealPass.meal_slot, func.count(MealPass.id))
            .where(
                MealPass.mess_id == mess_id,
                MealPass.meal_date >= win_start,
                MealPass.meal_date <= win_end,
                MealPass.status == "SERVED",
            )
            .group_by(MealPass.meal_slot)
        )
    ).all()
    slot_served_map = {r[0]: int(r[1]) for r in slot_pass_rows}

    slot_order_rows = (
        await db.execute(
            select(IndividualMealOrder.slot, func.coalesce(func.sum(IndividualMealOrder.quantity), 0))
            .where(
                IndividualMealOrder.mess_id == mess_id,
                IndividualMealOrder.meal_date >= win_start,
                IndividualMealOrder.meal_date <= win_end,
                IndividualMealOrder.order_status != "CANCELLED",
            )
            .group_by(IndividualMealOrder.slot)
        )
    ).all()
    slot_order_map = {r[0]: int(r[1]) for r in slot_order_rows}

    meal_popularity = [
        {
            "slot": s,
            "served": slot_served_map.get(s, 0),
            "single_orders": slot_order_map.get(s, 0),
        }
        for s in ("BREAKFAST", "LUNCH", "DINNER")
    ]

    logs = (
        await db.scalars(
            select(AuditLog)
            .where(AuditLog.mess_id == mess_id)
            .order_by(desc(AuditLog.created_at))
            .limit(8)
        )
    ).all()

    today_menus_list = (
        await db.scalars(
            select(DailyMenu).where(DailyMenu.mess_id == mess_id, DailyMenu.menu_date == today)
        )
    ).all()
    kitchen_code, kitchen_label = compute_live_kitchen_status(auth.mess, today_menus_list)
    pro_active = is_pro_active(auth.mess)
    effective_tier = effective_plan_tier(auth.mess)

    return {
        "mess": {
            "id": str(auth.mess.id),
            "name": auth.mess.name,
            "slug": auth.mess.slug,
            "area": auth.mess.area,
            "city": auth.mess.city,
            "status": auth.mess.status,
            "is_open": auth.mess.is_open,
            "bookings_paused": bool(getattr(auth.mess, "bookings_paused", False)),
            "is_sold_out_today": bool(getattr(auth.mess, "is_sold_out_today", False)),
            "holiday_mode": bool(getattr(auth.mess, "holiday_mode", False)),
            "is_holiday_mode": bool(getattr(auth.mess, "holiday_mode", False)),
            "holiday_note": getattr(auth.mess, "holiday_note", None),
            "live_kitchen_status": kitchen_code,
            "live_kitchen_label": kitchen_label,
            "plan_tier": effective_tier,
            "is_pro_active": pro_active,
            "admin_review_note": auth.mess.admin_review_note,
        },
        "permissions": sorted(auth.permissions),
        "financials_visible": not is_employee,
        "analytics_unlocked": pro_active,
        "range": {
            "key": range_key,
            "start_date": win_start.isoformat(),
            "end_date": win_end.isoformat(),
        },
        "kpis": {
            "today_meals": int(served_today),
            "today_attendance": int(served_today),
            "today_orders": int(ordered_today),
            "active_students": max(int(active_students), int(active_subs_count)),
            "active_subscriptions": int(active_subs_count),
            "expiring_subscriptions": int(expiring_subs_count),
            "expired_subscriptions": int(expired_subs_count),
            "renewed_subscriptions": int(renewed_subs_count),
            "pending_complaints": int(pending_complaints_count),
            "pending_payments_count": int(pending_payments_count),
            "verified_payments_count": int(verified_payments_count),
            "revenue_today": revenue_today,
            "monthly_revenue": monthly_revenue,
            "range_recorded_revenue": range_recorded_revenue if pro_active else None,
            "estimated_active_sub_revenue": estimated_active_sub_revenue,
            "pending_orders": int(pending_orders),
            "pending_sub_approvals": int(pending_sub_approvals),
        },
        "sales_overview": sales_overview if pro_active else sales_overview[-1:],
        "meal_popularity": meal_popularity,
        "attendance_trends": attendance_trends if pro_active else attendance_trends[-1:],
        "subscription_growth": subscription_growth if pro_active else subscription_growth[-1:],
        "recent_activities": [
            AuditLogOut(
                id=l.id,
                mess_id=l.mess_id,
                actor_id=l.actor_id,
                actor_role=l.actor_role,
                actor_name=l.actor_name,
                action=l.action,
                entity_type=l.entity_type,
                entity_id=l.entity_id,
                summary=l.summary,
                before_data=l.before_data,
                after_data=l.after_data,
                created_at=l.created_at,
            ).model_dump()
            for l in logs
        ],
    }


@router.get("/reports")
async def get_owner_reports(
    auth: AuthContext = Depends(require_mess_permission("VIEW_REPORTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess_id = auth.mess_id
    is_employee = auth.user.role == "MESS_EMPLOYEE"
    slot_rows = (
        await db.execute(
            select(
                IndividualMealOrder.slot,
                func.count(IndividualMealOrder.id),
                func.coalesce(func.sum(IndividualMealOrder.quantity), 0),
                func.coalesce(func.sum(IndividualMealOrder.total_amount), Decimal("0.00")),
            )
            .where(IndividualMealOrder.mess_id == mess_id, IndividualMealOrder.order_status != "CANCELLED")
            .group_by(IndividualMealOrder.slot)
        )
    ).all()

    total_items = await db.scalar(select(func.count(MenuItem.id)).where(MenuItem.mess_id == mess_id)) or 0
    active_plans = (
        await db.scalar(
            select(func.count(SubscriptionPlan.id)).where(
                SubscriptionPlan.mess_id == mess_id, SubscriptionPlan.is_active.is_(True)
            )
        )
        or 0
    )
    enabled_slots = (
        await db.scalar(
            select(func.count(IndividualMealConfig.id)).where(
                IndividualMealConfig.mess_id == mess_id, IndividualMealConfig.is_enabled.is_(True)
            )
        )
        or 0
    )
    total_students = await db.scalar(select(func.count(MessStudent.id)).where(MessStudent.mess_id == mess_id)) or 0

    return {
        "financials_visible": not is_employee,
        "summary": {
            "total_menu_items": int(total_items),
            "active_subscription_plans": int(active_plans),
            "enabled_individual_slots": int(enabled_slots),
            "total_students": int(total_students),
        },
        "orders_by_slot": [
            {
                "slot": r[0],
                "order_count": int(r[1]),
                "total_meals": int(r[2]),
                "gross_amount": float(r[3]) if not is_employee else None,
            }
            for r in slot_rows
        ],
    }


@router.get("/trust")
async def get_owner_trust_overview(
    auth: AuthContext = Depends(require_owner_only(require_approved=False)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    assert auth.mess is not None
    profile = await compute_mess_trust_profile(db, auth.mess, persist=True)
    disputes = (
        await db.scalars(
            select(TrustScoreDispute)
            .where(TrustScoreDispute.mess_id == auth.mess.id)
            .order_by(desc(TrustScoreDispute.created_at))
            .limit(20)
        )
    ).all()
    await db.commit()
    return {
        "trust": profile,
        "disputes": [
            {
                "id": str(d.id),
                "reason": d.reason,
                "status": d.status,
                "admin_note": d.admin_resolution_note,
                "created_at": d.created_at.isoformat(),
                "resolved_at": d.reviewed_at.isoformat() if d.reviewed_at else None,
            }
            for d in disputes
        ],
    }


@router.post("/trust/dispute", status_code=status.HTTP_201_CREATED)
async def submit_owner_trust_dispute(
    payload: TrustDisputeCreateRequest,
    auth: AuthContext = Depends(require_owner_only(require_approved=False)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    assert auth.mess is not None
    require_pro(auth.mess, "trust_insights")
    existing_open = await db.scalar(
        select(TrustScoreDispute).where(
            TrustScoreDispute.mess_id == auth.mess.id,
            TrustScoreDispute.status.in_(("OPEN", "UNDER_REVIEW")),
        )
    )
    if existing_open:
        raise AppError(
            "DISPUTE_ALREADY_OPEN",
            "A trust score review dispute is already pending Super Admin review.",
            status.HTTP_409_CONFLICT,
        )

    dispute = TrustScoreDispute(
        mess_id=auth.mess.id,
        submitted_by_user_id=auth.user.id,
        reason=payload.reason.strip(),
        status="OPEN",
    )
    db.add(dispute)
    await db.flush()

    await notify_super_admins(
        db,
        event_type="TRUST_DISPUTE_SUBMITTED",
        title="Messora Trust Score Review Requested",
        body=f"{auth.mess.name} requested a Trust Score dispute review.",
        mess_id=auth.mess.id,
        action_url="/admin/trust",
        metadata={"dispute_id": str(dispute.id), "mess_id": str(auth.mess.id)},
    )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess.id,
        action="TRUST_DISPUTE_SUBMITTED",
        entity_type="TRUST_DISPUTE",
        entity_id=str(dispute.id),
        summary=f"Submitted Trust Score review request: {dispute.reason[:100]}",
    )
    await db.commit()
    await db.refresh(dispute)
    return {
        "id": str(dispute.id),
        "reason": dispute.reason,
        "status": dispute.status,
        "created_at": dispute.created_at.isoformat(),
    }


@router.patch("/operations/kitchen-status")
async def update_owner_kitchen_status(
    payload: KitchenStatusUpdateRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_MENU")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    assert auth.mess is not None
    mess = auth.mess
    requested_holiday = payload.is_holiday_mode if payload.is_holiday_mode is not None else payload.holiday_mode
    if payload.bookings_paused is not None or requested_holiday is not None:
        require_pro(mess, "kitchen_pro_controls")
    before = {
        "is_open": mess.is_open,
        "bookings_paused": mess.bookings_paused,
        "is_sold_out_today": mess.is_sold_out_today,
        "holiday_mode": mess.holiday_mode,
        "holiday_note": mess.holiday_note,
    }
    if payload.is_open is not None:
        mess.is_open = payload.is_open
    if payload.bookings_paused is not None:
        mess.bookings_paused = payload.bookings_paused
    if payload.is_sold_out_today is not None:
        mess.is_sold_out_today = payload.is_sold_out_today
    if requested_holiday is not None:
        mess.holiday_mode = requested_holiday
    if payload.holiday_note is not None:
        mess.holiday_note = payload.holiday_note.strip() or None

    today_menus = (
        await db.scalars(select(DailyMenu).where(DailyMenu.mess_id == mess.id, DailyMenu.menu_date == today_ist()))
    ).all()
    kitchen_code, kitchen_label = compute_live_kitchen_status(mess, today_menus)

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess.id,
        action="KITCHEN_STATUS_UPDATED",
        entity_type="MESS",
        entity_id=str(mess.id),
        summary=f"Kitchen operational status set to {kitchen_label}",
        before_data=before,
        after_data={
            "is_open": mess.is_open,
            "bookings_paused": mess.bookings_paused,
            "is_sold_out_today": mess.is_sold_out_today,
            "holiday_mode": mess.holiday_mode,
            "holiday_note": mess.holiday_note,
        },
    )
    await db.commit()
    invalidate_public_mess_cache(mess.id)
    return {
        "is_open": mess.is_open,
        "bookings_paused": mess.bookings_paused,
        "is_sold_out_today": mess.is_sold_out_today,
        "holiday_mode": mess.holiday_mode,
        "is_holiday_mode": mess.holiday_mode,
        "holiday_note": mess.holiday_note,
        "live_kitchen_status": kitchen_code,
        "live_kitchen_label": kitchen_label,
    }


@router.get("/analytics/chapati")
async def get_pro_chapati_analytics(
    days: int = Query(default=30, ge=7, le=90),
    auth: AuthContext = Depends(require_mess_permission("VIEW_REPORTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    assert auth.mess is not None
    require_pro(auth.mess, "pro_analytics")
    today = today_ist()
    win_start = today - timedelta(days=days - 1)
    served_rows = (
        await db.execute(
            select(MealPass.meal_date, MealPass.meal_slot, func.count(MealPass.id))
            .where(
                MealPass.mess_id == auth.mess_id,
                MealPass.meal_date >= win_start,
                MealPass.meal_date <= today,
                MealPass.status == "SERVED",
            )
            .group_by(MealPass.meal_date, MealPass.meal_slot)
        )
    ).all()
    return {
        "days": days,
        "start_date": win_start.isoformat(),
        "end_date": today.isoformat(),
        "breakdown": [
            {"date": r[0].isoformat(), "slot": r[1], "served": int(r[2])}
            for r in served_rows
        ],
    }


@router.post("/subscriptions/send-expiry-reminders")
async def trigger_owner_expiry_reminders(
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> dict:
    assert auth.mess is not None
    require_pro(auth.mess, "auto_expiry_reminders")
    today = today_ist()
    expiring = (
        await db.scalars(
            select(Subscription).where(
                Subscription.mess_id == auth.mess_id,
                Subscription.subscription_status == "ACTIVE",
                Subscription.end_date.is_not(None),
                Subscription.end_date >= today,
                Subscription.end_date <= today + timedelta(days=7),
            )
        )
    ).all()
    sent = 0
    for sub in expiring:
        days_left = (sub.end_date - today).days if sub.end_date else 0
        await send_notification(
            db,
            recipient_user_id=sub.student_id,
            mess_id=auth.mess_id,
            event_type="SUBSCRIPTION_EXPIRY_REMINDER",
            title=f"Subscription Expiring in {days_left} day(s)",
            body=f"Your meal plan at {auth.mess.name} expires on {sub.end_date.isoformat() if sub.end_date else ''}. Renew anytime!",
            action_url="/subscriptions",
            metadata={"subscription_id": str(sub.id), "days_left": days_left},
        )
        sent += 1
    await db.commit()
    return {"reminded_count": sent}
