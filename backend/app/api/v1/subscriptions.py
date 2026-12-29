from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_db, require_mess_permission, require_roles
from app.core.errors import AppError
from app.db.models import (
    Mess,
    MessPolicy,
    Payment,
    PolicyAcceptance,
    Subscription,
    SubscriptionPlan,
    User,
)
from app.schemas.phase4_to_6 import (
    OwnerSubscriptionRejectRequest,
    SubscriptionCancelRequest,
    SubscriptionRequestCreate,
)
from app.services.audit import record_audit_log
from app.services.mess_helpers import serialize_policy, today_ist
from app.services.notifications import notify_mess_staff_with_permission, send_notification

router = APIRouter(tags=["Subscriptions"])


async def _serialize_subscription(db: AsyncSession, sub: Subscription) -> dict:
    mess = await db.scalar(select(Mess).where(Mess.id == sub.mess_id))
    plan = await db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.id == sub.plan_id))
    student = await db.scalar(select(User).where(User.id == sub.student_id))
    acceptance = await db.scalar(select(PolicyAcceptance).where(PolicyAcceptance.id == sub.policy_acceptance_id))
    latest_payment = await db.scalar(
        select(Payment)
        .where(Payment.target_type == "SUBSCRIPTION", Payment.target_id == sub.id)
        .order_by(desc(Payment.created_at))
    )

    today = today_ist()
    days_remaining = None
    if sub.end_date and sub.subscription_status == "ACTIVE":
        days_remaining = max(0, (sub.end_date - today).days + 1)

    return {
        "id": str(sub.id),
        "mess_id": str(sub.mess_id),
        "mess_name": mess.name if mess else "Mess",
        "mess_slug": mess.slug if mess else "",
        "mess_area": mess.area if mess else "",
        "student_id": str(sub.student_id),
        "student_name": student.full_name if student else "Student",
        "student_mobile": student.mobile_number if student else None,
        "plan_id": str(sub.plan_id),
        "plan_name": plan.name if plan else "Plan",
        "plan_duration_days": plan.duration_days if plan else 30,
        "request_status": sub.request_status,
        "payment_status": sub.payment_status,
        "subscription_status": sub.subscription_status,
        "payment_method_choice": sub.payment_method_choice,
        "plan_type": sub.plan_type,
        "included_slots": list(sub.included_slots or []),
        "amount_paise": sub.amount_paise,
        "amount_inr": round(sub.amount_paise / 100, 2),
        "preferred_start_date": sub.preferred_start_date.isoformat() if sub.preferred_start_date else None,
        "start_date": sub.start_date.isoformat() if sub.start_date else None,
        "end_date": sub.end_date.isoformat() if sub.end_date else None,
        "days_remaining": days_remaining,
        "total_meals": sub.total_meals,
        "remaining_meals": sub.remaining_meals,
        "rejection_reason": sub.rejection_reason,
        "cancellation_reason": sub.cancellation_reason,
        "refund_amount_paise": sub.refund_amount_paise,
        "policy_snapshot": acceptance.policy_snapshot if acceptance else {},
        "policy_version": acceptance.policy_version if acceptance else 1,
        "latest_payment": (
            {
                "id": str(latest_payment.id),
                "method": latest_payment.method,
                "status": latest_payment.status,
                "receipt_number": latest_payment.receipt_number,
                "messora_txn_ref": latest_payment.messora_txn_ref,
                "utr_number": latest_payment.utr_number,
                "rejection_reason": latest_payment.rejection_reason,
            }
            if latest_payment
            else None
        ),
        "created_at": sub.created_at.isoformat(),
    }


@router.post("/student/subscriptions/request", status_code=status.HTTP_201_CREATED)
async def request_subscription(
    payload: SubscriptionRequestCreate,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not payload.policy_accepted:
        raise AppError(
            "POLICY_ACCEPTANCE_REQUIRED",
            "You must accept the mess's subscription cancellation & refund policy before requesting",
            status.HTTP_400_BAD_REQUEST,
        )

    mess = await db.scalar(select(Mess).where(Mess.id == payload.mess_id))
    if not mess or mess.status != "APPROVED" or not mess.is_listed:
        raise AppError("MESS_UNAVAILABLE", "Mess is not available for subscriptions", status.HTTP_400_BAD_REQUEST)

    plan = await db.scalar(
        select(SubscriptionPlan).where(
            SubscriptionPlan.id == payload.plan_id,
            SubscriptionPlan.mess_id == mess.id,
            SubscriptionPlan.is_active.is_(True),
        )
    )
    if not plan:
        raise AppError("PLAN_NOT_FOUND", "Active subscription plan not found for this mess", status.HTTP_404_NOT_FOUND)

    # Allow concurrent subscriptions across different messes; only block overlapping slots at the SAME mess
    existing_same_mess = (
        await db.scalars(
            select(Subscription).where(
                Subscription.student_id == auth.user.id,
                Subscription.mess_id == mess.id,
                or_(
                    Subscription.subscription_status == "ACTIVE",
                    Subscription.request_status == "PENDING_APPROVAL",
                    (Subscription.request_status == "APPROVED") & (Subscription.payment_status != "PAID"),
                ),
            )
        )
    ).all()
    requested_slots = set(plan.included_slots or [])
    for ex in existing_same_mess:
        if ex.subscription_status in {"CANCELLED", "EXPIRED"} or ex.request_status == "REJECTED":
            continue
        if requested_slots & set(ex.included_slots or []):
            raise AppError(
                "DUPLICATE_MESS_SUBSCRIPTION",
                f"You already have an active or pending subscription at {mess.name} covering overlapping meal slots.",
                status.HTTP_409_CONFLICT,
            )

    policy = await db.scalar(
        select(MessPolicy).where(
            MessPolicy.mess_id == mess.id,
            MessPolicy.policy_type == "SUBSCRIPTION",
            MessPolicy.is_current.is_(True),
        )
    )
    if not policy:
        raise AppError("POLICY_MISSING", "Mess subscription policy is unavailable", status.HTTP_500_INTERNAL_SERVER_ERROR)

    acceptance = PolicyAcceptance(
        user_id=auth.user.id,
        mess_id=mess.id,
        policy_id=policy.id,
        policy_type=policy.policy_type,
        policy_version=policy.version_number,
        policy_snapshot=serialize_policy(policy, mess.name),
    )
    db.add(acceptance)
    await db.flush()

    amount_paise = int(round(float(plan.price) * 100))
    sub = Subscription(
        mess_id=mess.id,
        student_id=auth.user.id,
        plan_id=plan.id,
        policy_acceptance_id=acceptance.id,
        request_status="PENDING_APPROVAL",
        payment_status="UNPAID",
        subscription_status="INACTIVE",
        plan_type=plan.plan_type,
        included_slots=list(plan.included_slots or []),
        amount_paise=amount_paise,
        preferred_start_date=payload.preferred_start_date or today_ist(),
        total_meals=plan.total_meals if plan.plan_type == "MEAL_COUNT" else None,
        remaining_meals=plan.total_meals if plan.plan_type == "MEAL_COUNT" else None,
    )
    db.add(sub)
    await db.flush()

    await notify_mess_staff_with_permission(
        db,
        mess_id=mess.id,
        permission="MANAGE_STUDENTS",
        event_type="SUBSCRIPTION_REQUESTED",
        title="New Subscription Request",
        body=f"{auth.user.full_name} requested '{plan.name}'. Approve to enable payment.",
        action_url="/owner/subscriptions",
        metadata={"subscription_id": str(sub.id)},
    )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess.id,
        action="SUBSCRIPTION_REQUESTED",
        entity_type="SUBSCRIPTION",
        entity_id=str(sub.id),
        summary=f"Requested '{plan.name}' (Policy v{policy.version_number}, PENDING_APPROVAL)",
    )
    await db.commit()
    await db.refresh(sub)
    return await _serialize_subscription(db, sub)


@router.get("/student/subscriptions")
async def list_student_subscriptions(
    response: Response,
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    effective_limit = min(limit, 50)
    response.headers["X-Limit"] = str(effective_limit)
    response.headers["X-Offset"] = str(offset)
    subs = (
        await db.scalars(
            select(Subscription)
            .where(Subscription.student_id == auth.user.id)
            .order_by(desc(Subscription.created_at))
            .limit(effective_limit)
            .offset(offset)
        )
    ).all()
    return [await _serialize_subscription(db, s) for s in subs]


@router.post("/student/subscriptions/{subscription_id}/cancel")
async def cancel_student_subscription(
    subscription_id: UUID,
    payload: SubscriptionCancelRequest = SubscriptionCancelRequest(),
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sub = await db.scalar(
        select(Subscription).where(Subscription.id == subscription_id).with_for_update()
    )
    if not sub:
        raise AppError("SUBSCRIPTION_NOT_FOUND", "Subscription not found", status.HTTP_404_NOT_FOUND)
    if sub.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Cannot cancel another student's subscription", status.HTTP_403_FORBIDDEN)
    if sub.subscription_status in {"CANCELLED", "EXPIRED"}:
        raise AppError("ALREADY_CLOSED", "Subscription is already cancelled or expired", status.HTTP_400_BAD_REQUEST)

    acceptance = await db.scalar(select(PolicyAcceptance).where(PolicyAcceptance.id == sub.policy_acceptance_id))
    snap = acceptance.policy_snapshot if acceptance else {}

    # Non-retroactive policy evaluation strictly against frozen snapshot!
    if sub.subscription_status == "ACTIVE" and not snap.get("cancellation_allowed", True):
        raise AppError(
            "CANCELLATION_DISALLOWED_BY_POLICY",
            f"Your accepted policy (v{acceptance.policy_version if acceptance else 1}) does not allow cancelling an active subscription.",
            status.HTTP_400_BAD_REQUEST,
        )

    refund_paise = 0
    if sub.payment_status == "PAID":
        rule = snap.get("refund_rule", "NO_REFUND")
        pct = int(snap.get("refund_percentage", 0) or 0)
        if rule == "FULL_REFUND":
            refund_paise = sub.amount_paise
        elif rule == "PARTIAL_REFUND":
            refund_paise = int(sub.amount_paise * pct / 100)
        elif rule == "PRO_RATA":
            today = today_ist()
            if sub.plan_type == "MEAL_COUNT" and sub.total_meals:
                ratio = (sub.remaining_meals or 0) / sub.total_meals
            elif sub.start_date and sub.end_date:
                total_days = max(1, (sub.end_date - sub.start_date).days + 1)
                rem_days = max(0, (sub.end_date - max(today, sub.start_date)).days + 1)
                ratio = rem_days / total_days
            else:
                ratio = 1.0
            refund_paise = int(sub.amount_paise * ratio * (pct / 100))
        else:
            refund_paise = 0

        if refund_paise > 0:
            sub.payment_status = "REFUNDED"

    sub.subscription_status = "CANCELLED"
    sub.cancelled_at = datetime.now(timezone.utc)
    sub.cancellation_reason = payload.reason.strip() if payload.reason else "Cancelled by student"
    sub.refund_amount_paise = refund_paise

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=sub.mess_id,
        action="SUBSCRIPTION_CANCELLED",
        entity_type="SUBSCRIPTION",
        entity_id=str(sub.id),
        summary=f"Subscription cancelled under Policy v{acceptance.policy_version if acceptance else 1}; eligible refund ₹{refund_paise / 100:.2f}",
        after_data={"policy_version": acceptance.policy_version if acceptance else 1, "refund_amount_paise": refund_paise},
    )
    await db.commit()
    await db.refresh(sub)
    return await _serialize_subscription(db, sub)


# --- Owner / Employee Subscription Queue ---


@router.get("/owner/subscriptions")
async def list_owner_subscriptions(
    request_status: Optional[str] = None,
    subscription_status: Optional[str] = None,
    q: Optional[str] = None,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_STUDENTS")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    stmt = select(Subscription).where(Subscription.mess_id == auth.mess_id)
    if request_status and request_status != "ALL":
        stmt = stmt.where(Subscription.request_status == request_status.upper())
    if subscription_status and subscription_status != "ALL":
        stmt = stmt.where(Subscription.subscription_status == subscription_status.upper())
    subs = (await db.scalars(stmt.order_by(desc(Subscription.created_at)))).all()
    items = [await _serialize_subscription(db, s) for s in subs]
    if q and q.strip():
        needle = q.strip().lower()
        items = [
            it
            for it in items
            if needle in (it["student_name"] or "").lower()
            or needle in (it["student_mobile"] or "").lower()
            or needle in (it["plan_name"] or "").lower()
        ]
    return items


@router.post("/owner/subscriptions/{subscription_id}/approve")
async def approve_subscription(
    subscription_id: UUID,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_STUDENTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sub = await db.scalar(
        select(Subscription).where(Subscription.id == subscription_id).with_for_update()
    )
    if not sub:
        raise AppError("SUBSCRIPTION_NOT_FOUND", "Subscription not found", status.HTTP_404_NOT_FOUND)
    if sub.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess", status.HTTP_403_FORBIDDEN)
    if sub.request_status != "PENDING_APPROVAL":
        raise AppError("INVALID_STATE", "Only PENDING_APPROVAL requests can be approved", status.HTTP_400_BAD_REQUEST)

    # CRITICAL RULE: Approval != Payment. Subscription stays INACTIVE until verified payment!
    sub.request_status = "APPROVED"
    sub.payment_status = "PAYMENT_PENDING"
    sub.subscription_status = "INACTIVE"
    sub.approved_by_user_id = auth.user.id
    sub.approved_at = datetime.now(timezone.utc)

    await send_notification(
        db,
        recipient_user_id=sub.student_id,
        mess_id=sub.mess_id,
        event_type="SUBSCRIPTION_APPROVED",
        title="Subscription Approved — Pay to Activate",
        body=f"{auth.mess.name} approved your subscription request! Complete online or cash payment to activate.",
        action_url="/subscriptions",
        metadata={"subscription_id": str(sub.id)},
    )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="SUBSCRIPTION_APPROVED",
        entity_type="SUBSCRIPTION",
        entity_id=str(sub.id),
        summary=f"Approved subscription request (status remains INACTIVE / PAYMENT_PENDING until paid)",
    )
    await db.commit()
    await db.refresh(sub)
    return await _serialize_subscription(db, sub)


@router.post("/owner/subscriptions/{subscription_id}/reject")
async def reject_subscription(
    subscription_id: UUID,
    payload: OwnerSubscriptionRejectRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_STUDENTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sub = await db.scalar(
        select(Subscription).where(Subscription.id == subscription_id).with_for_update()
    )
    if not sub:
        raise AppError("SUBSCRIPTION_NOT_FOUND", "Subscription not found", status.HTTP_404_NOT_FOUND)
    if sub.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess", status.HTTP_403_FORBIDDEN)
    if sub.request_status != "PENDING_APPROVAL":
        raise AppError("INVALID_STATE", "Only PENDING_APPROVAL requests can be rejected", status.HTTP_400_BAD_REQUEST)

    sub.request_status = "REJECTED"
    sub.subscription_status = "INACTIVE"
    sub.rejection_reason = payload.rejection_reason.strip()

    await send_notification(
        db,
        recipient_user_id=sub.student_id,
        mess_id=sub.mess_id,
        event_type="SUBSCRIPTION_REJECTED",
        title="Subscription Request Declined",
        body=f"{auth.mess.name} declined your request: {sub.rejection_reason}",
        action_url="/subscriptions",
        metadata={"subscription_id": str(sub.id)},
    )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="SUBSCRIPTION_REJECTED",
        entity_type="SUBSCRIPTION",
        entity_id=str(sub.id),
        summary=f"Rejected subscription request: {sub.rejection_reason}",
    )
    await db.commit()
    await db.refresh(sub)
    return await _serialize_subscription(db, sub)


@router.get("/owner/subscriptions/summary")
async def get_owner_subscription_summary(
    auth: AuthContext = Depends(require_mess_permission("MANAGE_STUDENTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from datetime import timedelta
    from sqlalchemy import func

    today = today_ist()
    rows = (
        await db.scalars(select(Subscription).where(Subscription.mess_id == auth.mess_id))
    ).all()
    active = sum(1 for r in rows if r.subscription_status == "ACTIVE")
    paused = sum(1 for r in rows if r.subscription_status == "PAUSED")
    expired = sum(1 for r in rows if r.subscription_status == "EXPIRED")
    expiring_soon = sum(
        1
        for r in rows
        if r.subscription_status == "ACTIVE"
        and r.end_date is not None
        and 0 <= (r.end_date - today).days <= 7
    )
    paid_counts: dict[UUID, int] = {}
    for r in rows:
        if r.payment_status == "PAID":
            paid_counts[r.student_id] = paid_counts.get(r.student_id, 0) + 1
    renewed_students = sum(1 for c in paid_counts.values() if c > 1)
    return {
        "active_count": active,
        "paused_count": paused,
        "expired_count": expired,
        "expiring_soon_count": expiring_soon,
        "renewed_students_count": renewed_students,
    }
