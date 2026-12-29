from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import String, cast, desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_auth, get_db, require_mess_permission, require_owner_only
from app.core.errors import AppError
from app.db.models import (
    Complaint,
    IndividualMealOrder,
    MealPass,
    MessPolicy,
    MessStudent,
    Payment,
    PolicyAcceptance,
    Subscription,
    SubscriptionPlan,
    User,
)
from app.schemas.mess import VALID_SLOTS
from app.schemas.operations import (
    MessPolicyCreateRequest,
    MessPolicyOut,
    MessStudentCreateRequest,
    MessStudentOut,
    MessStudentUpdateRequest,
    OwnerSubscriptionActionRequest,
    SubscriptionPlanCreateRequest,
    SubscriptionPlanOut,
    SubscriptionPlanUpdateRequest,
)
from app.services.audit import record_audit_log
from app.services.mess_helpers import serialize_policy, today_ist
from app.services.notifications import send_notification
from app.services.plan_service import (
    FREE_MAX_ACTIVE_STUDENTS,
    FREE_MAX_PLANS,
    is_pro_active,
    require_pro,
)

router = APIRouter(prefix="/owner", tags=["Owner Plans, Policies & Students"])


# --- SUBSCRIPTION PLANS ---


@router.get("/plans", response_model=list[SubscriptionPlanOut])
async def list_plans(
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> list[SubscriptionPlanOut]:
    plans = (
        await db.scalars(
            select(SubscriptionPlan)
            .where(SubscriptionPlan.mess_id == auth.mess_id)
            .order_by(desc(SubscriptionPlan.created_at))
        )
    ).all()
    return [
        SubscriptionPlanOut(
            id=p.id,
            mess_id=p.mess_id,
            name=p.name,
            description=p.description,
            plan_type=p.plan_type,
            duration_days=p.duration_days,
            total_meals=p.total_meals,
            included_slots=list(p.included_slots or []),
            price=p.price,
            is_active=p.is_active,
            created_at=p.created_at,
        )
        for p in plans
    ]


@router.post("/plans", response_model=SubscriptionPlanOut, status_code=status.HTTP_201_CREATED)
async def create_plan(
    payload: SubscriptionPlanCreateRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> SubscriptionPlanOut:
    slots = [s.upper() for s in payload.included_slots if s.upper() in VALID_SLOTS]
    if not slots:
        raise AppError("INVALID_SLOTS", "Select at least one included meal slot")
    if payload.plan_type == "MEAL_COUNT" and not payload.total_meals:
        raise AppError("MISSING_TOTAL_MEALS", "Meal-count pack requires total_meals")
    if not is_pro_active(auth.mess):
        existing_plans_count = (
            await db.scalar(select(func.count(SubscriptionPlan.id)).where(SubscriptionPlan.mess_id == auth.mess_id))
            or 0
        )
        if existing_plans_count >= FREE_MAX_PLANS:
            require_pro(auth.mess, "unlimited_plans")

    plan = SubscriptionPlan(
        mess_id=auth.mess_id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        plan_type=payload.plan_type,
        duration_days=payload.duration_days,
        total_meals=payload.total_meals if payload.plan_type == "MEAL_COUNT" else None,
        included_slots=slots,
        price=payload.price,
        is_active=payload.is_active,
    )
    db.add(plan)
    await db.flush()
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="SUBSCRIPTION_PLAN_CREATED",
        entity_type="SUBSCRIPTION_PLAN",
        entity_id=str(plan.id),
        summary=f"Created {plan.plan_type} plan '{plan.name}' (₹{plan.price})",
    )
    await db.commit()
    await db.refresh(plan)
    return SubscriptionPlanOut(
        id=plan.id,
        mess_id=plan.mess_id,
        name=plan.name,
        description=plan.description,
        plan_type=plan.plan_type,
        duration_days=plan.duration_days,
        total_meals=plan.total_meals,
        included_slots=list(plan.included_slots or []),
        price=plan.price,
        is_active=plan.is_active,
        created_at=plan.created_at,
    )


@router.patch("/plans/{plan_id}", response_model=SubscriptionPlanOut)
async def update_plan(
    plan_id: UUID,
    payload: SubscriptionPlanUpdateRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> SubscriptionPlanOut:
    plan = await db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.id == plan_id))
    if not plan:
        raise AppError("PLAN_NOT_FOUND", "Subscription plan not found", status.HTTP_404_NOT_FOUND)
    if plan.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's plan", status.HTTP_403_FORBIDDEN)

    if payload.name is not None:
        plan.name = payload.name.strip()
    if payload.description is not None:
        plan.description = payload.description.strip()
    if payload.plan_type is not None:
        plan.plan_type = payload.plan_type
    if payload.duration_days is not None:
        plan.duration_days = payload.duration_days
    if payload.total_meals is not None:
        plan.total_meals = payload.total_meals
    if payload.included_slots is not None:
        slots = [s.upper() for s in payload.included_slots if s.upper() in VALID_SLOTS]
        if not slots:
            raise AppError("INVALID_SLOTS", "Select at least one included meal slot")
        plan.included_slots = slots
    if payload.price is not None:
        plan.price = payload.price
    if payload.is_active is not None:
        plan.is_active = payload.is_active

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="SUBSCRIPTION_PLAN_UPDATED",
        entity_type="SUBSCRIPTION_PLAN",
        entity_id=str(plan.id),
        summary=f"Updated subscription plan '{plan.name}' (active={plan.is_active})",
    )
    await db.commit()
    await db.refresh(plan)
    return SubscriptionPlanOut(
        id=plan.id,
        mess_id=plan.mess_id,
        name=plan.name,
        description=plan.description,
        plan_type=plan.plan_type,
        duration_days=plan.duration_days,
        total_meals=plan.total_meals,
        included_slots=list(plan.included_slots or []),
        price=plan.price,
        is_active=plan.is_active,
        created_at=plan.created_at,
    )


# --- VERSIONED CANCELLATION & REFUND POLICIES ---


@router.get("/policies", response_model=list[MessPolicyOut])
async def list_policies(
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> list[MessPolicyOut]:
    rows = (
        await db.scalars(
            select(MessPolicy)
            .where(MessPolicy.mess_id == auth.mess_id)
            .order_by(MessPolicy.policy_type, desc(MessPolicy.version_number))
        )
    ).all()
    return [
        MessPolicyOut(
            id=p.id,
            mess_id=p.mess_id,
            policy_type=p.policy_type,
            version_number=p.version_number,
            is_current=p.is_current,
            cancellation_allowed=p.cancellation_allowed,
            cancellation_deadline_hours=p.cancellation_deadline_hours,
            refund_rule=p.refund_rule,
            refund_percentage=p.refund_percentage,
            carry_forward_allowed=p.carry_forward_allowed,
            pause_allowed=p.pause_allowed,
            extension_allowed=p.extension_allowed,
            custom_terms=p.custom_terms,
            created_at=p.created_at,
        )
        for p in rows
    ]


@router.post("/policies", response_model=MessPolicyOut, status_code=status.HTTP_201_CREATED)
async def publish_policy_version(
    payload: MessPolicyCreateRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> MessPolicyOut:
    """Publishes a new immutable version of a policy without modifying historical versions."""
    max_ver = (
        await db.scalar(
            select(func.coalesce(func.max(MessPolicy.version_number), 0)).where(
                MessPolicy.mess_id == auth.mess_id,
                MessPolicy.policy_type == payload.policy_type,
            )
        )
        or 0
    )

    await db.execute(
        update(MessPolicy)
        .where(
            MessPolicy.mess_id == auth.mess_id,
            MessPolicy.policy_type == payload.policy_type,
            MessPolicy.is_current.is_(True),
        )
        .values(is_current=False)
    )

    new_policy = MessPolicy(
        mess_id=auth.mess_id,
        policy_type=payload.policy_type,
        version_number=max_ver + 1,
        is_current=True,
        cancellation_allowed=payload.cancellation_allowed,
        cancellation_deadline_hours=payload.cancellation_deadline_hours,
        refund_rule=payload.refund_rule,
        refund_percentage=payload.refund_percentage,
        carry_forward_allowed=payload.carry_forward_allowed,
        pause_allowed=payload.pause_allowed,
        extension_allowed=payload.extension_allowed,
        custom_terms=payload.custom_terms.strip() if payload.custom_terms else None,
        created_by_id=auth.user.id,
    )
    db.add(new_policy)
    await db.flush()

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="POLICY_VERSION_PUBLISHED",
        entity_type="MESS_POLICY",
        entity_id=str(new_policy.id),
        summary=f"Published {new_policy.policy_type} policy v{new_policy.version_number}",
    )
    await db.commit()
    await db.refresh(new_policy)
    return MessPolicyOut(
        id=new_policy.id,
        mess_id=new_policy.mess_id,
        policy_type=new_policy.policy_type,
        version_number=new_policy.version_number,
        is_current=new_policy.is_current,
        cancellation_allowed=new_policy.cancellation_allowed,
        cancellation_deadline_hours=new_policy.cancellation_deadline_hours,
        refund_rule=new_policy.refund_rule,
        refund_percentage=new_policy.refund_percentage,
        carry_forward_allowed=new_policy.carry_forward_allowed,
        pause_allowed=new_policy.pause_allowed,
        extension_allowed=new_policy.extension_allowed,
        custom_terms=new_policy.custom_terms,
        created_at=new_policy.created_at,
    )


# --- STUDENT DIRECTORY & OFFLINE ONBOARDING ---


@router.get("/students", response_model=list[MessStudentOut])
async def list_mess_students(
    q: Optional[str] = None,
    status_filter: Optional[str] = None,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_STUDENTS")),
    db: AsyncSession = Depends(get_db),
) -> list[MessStudentOut]:
    stmt = select(MessStudent).where(MessStudent.mess_id == auth.mess_id)
    sf = status_filter.upper().strip() if status_filter else "ALL"
    if sf in {"ACTIVE", "INACTIVE"}:
        stmt = stmt.where(MessStudent.status == sf)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                MessStudent.full_name.ilike(pattern),
                MessStudent.mobile_number.ilike(pattern),
                MessStudent.email.ilike(pattern),
                MessStudent.plan_notes.ilike(pattern),
                cast(MessStudent.id, String).ilike(pattern),
                cast(MessStudent.user_id, String).ilike(pattern),
            )
        )
    stmt = stmt.order_by(desc(MessStudent.created_at))
    rows = (await db.scalars(stmt)).all()

    user_ids = [r.user_id for r in rows if r.user_id is not None]
    sub_by_user: dict[UUID, Subscription] = {}
    plan_by_id: dict[UUID, SubscriptionPlan] = {}
    acc_by_id: dict[UUID, PolicyAcceptance] = {}
    pending_pay_users: set[UUID] = set()

    if user_ids:
        subs = (
            await db.scalars(
                select(Subscription)
                .where(Subscription.mess_id == auth.mess_id, Subscription.student_id.in_(user_ids))
                .order_by(desc(Subscription.created_at))
            )
        ).all()
        for s in subs:
            if s.student_id not in sub_by_user:
                sub_by_user[s.student_id] = s

        p_ids = {s.plan_id for s in sub_by_user.values()}
        if p_ids:
            p_rows = (await db.scalars(select(SubscriptionPlan).where(SubscriptionPlan.id.in_(p_ids)))).all()
            plan_by_id = {p.id: p for p in p_rows}

        acc_ids = {s.policy_acceptance_id for s in sub_by_user.values()}
        if acc_ids:
            a_rows = (await db.scalars(select(PolicyAcceptance).where(PolicyAcceptance.id.in_(acc_ids)))).all()
            acc_by_id = {a.id: a for a in a_rows}

        p_users = (
            await db.scalars(
                select(Payment.student_id).where(
                    Payment.mess_id == auth.mess_id,
                    Payment.student_id.in_(user_ids),
                    Payment.status.in_(("PENDING_OWNER_APPROVAL", "PENDING_UPI_SUBMISSION", "PENDING_CASH_CONFIRMATION")),
                )
            )
        ).all()
        pending_pay_users = set(p_users)

    today = today_ist()
    out: list[MessStudentOut] = []
    for r in rows:
        sub = sub_by_user.get(r.user_id) if r.user_id else None
        plan = plan_by_id.get(sub.plan_id) if sub else None
        acc = acc_by_id.get(sub.policy_acceptance_id) if sub else None
        exp_days = (sub.end_date - today).days if (sub and sub.end_date) else None
        has_pend_pay = bool(r.user_id and r.user_id in pending_pay_users)
        sub_st = sub.subscription_status if sub else None

        if sf == "EXPIRING":
            if not (sub_st == "ACTIVE" and exp_days is not None and 0 <= exp_days <= 7):
                continue
        elif sf == "EXPIRED":
            if sub_st != "EXPIRED":
                continue
        elif sf == "PAUSED":
            if sub_st != "PAUSED":
                continue
        elif sf in {"PENDING", "PENDING_PAYMENTS"}:
            if not has_pend_pay and not (sub and sub.payment_status == "PAYMENT_PENDING"):
                continue

        pause_ok = None
        if acc and isinstance(acc.policy_snapshot, dict) and "pause_allowed" in acc.policy_snapshot:
            pause_ok = bool(acc.policy_snapshot.get("pause_allowed"))

        out.append(
            MessStudentOut(
                id=r.id,
                mess_id=r.mess_id,
                user_id=r.user_id,
                full_name=r.full_name,
                mobile_number=r.mobile_number,
                email=r.email,
                plan_notes=r.plan_notes,
                enrollment_source=r.enrollment_source,
                status=r.status,
                notes=r.notes,
                linked_account=r.user_id is not None,
                created_at=r.created_at,
                subscription_status=sub_st,
                active_plan_name=plan.name if plan else None,
                subscription_end_date=sub.end_date if sub else None,
                expires_in_days=exp_days,
                has_pending_payment=has_pend_pay,
                pause_allowed=pause_ok,
            )
        )
    return out


@router.get("/students/{student_id}/detail")
async def get_mess_student_detail(
    student_id: UUID,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_STUDENTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    student = await db.scalar(select(MessStudent).where(MessStudent.id == student_id, MessStudent.mess_id == auth.mess_id))
    if not student:
        raise AppError("STUDENT_NOT_FOUND", "Student record not found for this mess", status.HTTP_404_NOT_FOUND)

    subs_list: list[dict] = []
    payments_list: list[dict] = []
    attendance_list: list[dict] = []
    orders_list: list[dict] = []
    complaints_list: list[dict] = []

    if student.user_id:
        subs = (
            await db.scalars(
                select(Subscription)
                .where(Subscription.mess_id == auth.mess_id, Subscription.student_id == student.user_id)
                .order_by(desc(Subscription.created_at))
                .limit(20)
            )
        ).all()
        plan_ids = {s.plan_id for s in subs}
        plans_map: dict[UUID, SubscriptionPlan] = {}
        if plan_ids:
            p_rows = (await db.scalars(select(SubscriptionPlan).where(SubscriptionPlan.id.in_(plan_ids)))).all()
            plans_map = {p.id: p for p in p_rows}
        acc_ids = {s.policy_acceptance_id for s in subs}
        acc_map: dict[UUID, PolicyAcceptance] = {}
        if acc_ids:
            a_rows = (await db.scalars(select(PolicyAcceptance).where(PolicyAcceptance.id.in_(acc_ids)))).all()
            acc_map = {a.id: a for a in a_rows}

        for s in subs:
            pl = plans_map.get(s.plan_id)
            acc = acc_map.get(s.policy_acceptance_id)
            subs_list.append(
                {
                    "id": str(s.id),
                    "plan_id": str(s.plan_id),
                    "plan_name": pl.name if pl else "Plan",
                    "plan_type": s.plan_type,
                    "price": float(pl.price) if pl else None,
                    "request_status": s.request_status,
                    "payment_status": s.payment_status,
                    "subscription_status": s.subscription_status,
                    "start_date": s.start_date.isoformat() if s.start_date else None,
                    "end_date": s.end_date.isoformat() if s.end_date else None,
                    "remaining_meals": s.remaining_meals,
                    "pause_allowed": bool(acc.policy_snapshot.get("pause_allowed")) if acc and isinstance(acc.policy_snapshot, dict) else False,
                    "created_at": s.created_at.isoformat(),
                }
            )

        if auth.user.role == "MESS_OWNER" or "MANAGE_PAYMENTS" in auth.permissions:
            pays = (
                await db.scalars(
                    select(Payment)
                    .where(Payment.mess_id == auth.mess_id, Payment.student_id == student.user_id)
                    .order_by(desc(Payment.created_at))
                    .limit(20)
                )
            ).all()
            payments_list = [
                {
                    "id": str(p.id),
                    "amount": round(p.amount_paise / 100, 2),
                    "method": p.method,
                    "status": p.status,
                    "receipt_number": p.receipt_number,
                    "utr_number": p.utr_number,
                    "created_at": p.created_at.isoformat(),
                }
                for p in pays
            ]

        passes = (
            await db.scalars(
                select(MealPass)
                .where(MealPass.mess_id == auth.mess_id, MealPass.student_id == student.user_id)
                .order_by(desc(MealPass.created_at))
                .limit(25)
            )
        ).all()
        attendance_list = [
            {
                "id": str(mp.id),
                "meal_date": mp.meal_date.isoformat(),
                "meal_slot": mp.meal_slot,
                "entitlement_type": mp.entitlement_type,
                "status": mp.status,
                "served_at": mp.served_at.isoformat() if mp.served_at else None,
            }
            for mp in passes
        ]

        ords = (
            await db.scalars(
                select(IndividualMealOrder)
                .where(IndividualMealOrder.mess_id == auth.mess_id, IndividualMealOrder.student_id == student.user_id)
                .order_by(desc(IndividualMealOrder.created_at))
                .limit(15)
            )
        ).all()
        orders_list = [
            {
                "id": str(o.id),
                "order_code": o.order_code,
                "meal_date": o.meal_date.isoformat(),
                "slot": o.slot,
                "quantity": o.quantity,
                "total_amount": float(o.total_amount),
                "payment_status": o.payment_status,
                "order_status": o.order_status,
            }
            for o in ords
        ]

        if auth.user.role == "MESS_OWNER" or "MANAGE_COMPLAINTS" in auth.permissions:
            comps = (
                await db.scalars(
                    select(Complaint)
                    .where(Complaint.mess_id == auth.mess_id, Complaint.student_id == student.user_id)
                    .order_by(desc(Complaint.created_at))
                    .limit(15)
                )
            ).all()
            complaints_list = [
                {
                    "id": str(c.id),
                    "subject": c.subject,
                    "status": c.status,
                    "created_at": c.created_at.isoformat(),
                }
                for c in comps
            ]

    return {
        "student": {
            "id": str(student.id),
            "user_id": str(student.user_id) if student.user_id else None,
            "full_name": student.full_name,
            "mobile_number": student.mobile_number,
            "email": student.email,
            "plan_notes": student.plan_notes,
            "enrollment_source": student.enrollment_source,
            "status": student.status,
            "notes": student.notes,
            "linked_account": student.user_id is not None,
            "created_at": student.created_at.isoformat(),
        },
        "subscriptions": subs_list,
        "payments": payments_list,
        "recent_attendance": attendance_list,
        "recent_orders": orders_list,
        "complaints": complaints_list,
    }


@router.post("/students/{student_id}/subscription-action")
async def owner_student_subscription_action(
    student_id: UUID,
    payload: OwnerSubscriptionActionRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_STUDENTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    student = await db.scalar(select(MessStudent).where(MessStudent.id == student_id, MessStudent.mess_id == auth.mess_id))
    if not student:
        raise AppError("STUDENT_NOT_FOUND", "Student record not found for this mess", status.HTTP_404_NOT_FOUND)
    if not student.user_id:
        raise AppError("STUDENT_NOT_LINKED", "This offline student has not linked an app account yet.", status.HTTP_400_BAD_REQUEST)

    latest_sub = await db.scalar(
        select(Subscription)
        .where(Subscription.mess_id == auth.mess_id, Subscription.student_id == student.user_id)
        .order_by(desc(Subscription.created_at))
        .with_for_update()
    )

    action = payload.action.upper()
    if action == "PAUSE":
        if not latest_sub or latest_sub.subscription_status != "ACTIVE":
            raise AppError("NO_ACTIVE_SUBSCRIPTION", "Only an ACTIVE subscription can be paused.", status.HTTP_400_BAD_REQUEST)
        acc = await db.scalar(select(PolicyAcceptance).where(PolicyAcceptance.id == latest_sub.policy_acceptance_id))
        pause_allowed = bool((acc.policy_snapshot or {}).get("pause_allowed")) if acc else False
        if not pause_allowed:
            raise AppError(
                "PAUSE_NOT_ALLOWED_BY_POLICY",
                "This subscription's accepted policy snapshot does not allow pausing.",
                status.HTTP_400_BAD_REQUEST,
            )
        latest_sub.subscription_status = "PAUSED"
        summary = f"Paused subscription {latest_sub.id} for {student.full_name}"
        await send_notification(
            db,
            recipient_user_id=student.user_id,
            mess_id=auth.mess_id,
            event_type="SUBSCRIPTION_PAUSED",
            title="Subscription Paused",
            body=f"{auth.mess.name} paused your subscription as requested. {payload.reason or ''}".strip(),
            action_url="/subscriptions",
        )
    elif action == "RESUME":
        if not latest_sub or latest_sub.subscription_status != "PAUSED":
            raise AppError("NOT_PAUSED", "Only a PAUSED subscription can be resumed.", status.HTTP_400_BAD_REQUEST)
        latest_sub.subscription_status = "ACTIVE"
        summary = f"Resumed subscription {latest_sub.id} for {student.full_name}"
        await send_notification(
            db,
            recipient_user_id=student.user_id,
            mess_id=auth.mess_id,
            event_type="SUBSCRIPTION_RESUMED",
            title="Subscription Resumed",
            body=f"{auth.mess.name} resumed your meal subscription. You can claim today's pass!",
            action_url="/subscriptions",
        )
    else:  # RENEW — creates an APPROVED + PAYMENT_PENDING renewal request (Approval != Payment!)
        target_plan_id = payload.plan_id or (latest_sub.plan_id if latest_sub else None)
        if not target_plan_id:
            raise AppError("PLAN_REQUIRED", "Select a subscription plan to create a renewal.", status.HTTP_400_BAD_REQUEST)
        plan = await db.scalar(
            select(SubscriptionPlan).where(
                SubscriptionPlan.id == target_plan_id,
                SubscriptionPlan.mess_id == auth.mess_id,
                SubscriptionPlan.is_active.is_(True),
            )
        )
        if not plan:
            raise AppError("PLAN_NOT_FOUND", "Active subscription plan not found for this mess.", status.HTTP_404_NOT_FOUND)
        pol = await db.scalar(
            select(MessPolicy).where(
                MessPolicy.mess_id == auth.mess_id,
                MessPolicy.policy_type == "SUBSCRIPTION",
                MessPolicy.is_current.is_(True),
            )
        )
        if not pol:
            raise AppError("POLICY_MISSING", "Configure a current Subscription policy first.", status.HTTP_400_BAD_REQUEST)
        acc = PolicyAcceptance(
            student_id=student.user_id,
            mess_id=auth.mess_id,
            policy_id=pol.id,
            policy_type="SUBSCRIPTION",
            policy_version=pol.version_number,
            policy_snapshot_json=serialize_policy(pol, auth.mess.name),
        )
        db.add(acc)
        await db.flush()
        new_sub = Subscription(
            mess_id=auth.mess_id,
            student_id=student.user_id,
            plan_id=plan.id,
            policy_acceptance_id=acc.id,
            plan_type=plan.plan_type,
            included_slots=list(plan.included_slots or []),
            request_status="APPROVED",
            payment_status="PAYMENT_PENDING",
            subscription_status="INACTIVE",
            approved_by_user_id=auth.user.id,
            approved_at=datetime.now(timezone.utc),
        )
        db.add(new_sub)
        await db.flush()
        latest_sub = new_sub
        summary = f"Created approved renewal ({plan.name}, PAYMENT_PENDING) for {student.full_name}"
        await send_notification(
            db,
            recipient_user_id=student.user_id,
            mess_id=auth.mess_id,
            event_type="SUBSCRIPTION_RENEWAL_READY",
            title="Renewal Ready — Pay to Activate",
            body=f"{auth.mess.name} prepared your renewal for {plan.name}. Pay via UPI or Cash to activate!",
            action_url="/subscriptions",
            metadata={"subscription_id": str(new_sub.id)},
        )

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action=f"SUBSCRIPTION_ACTION_{action}",
        entity_type="SUBSCRIPTION",
        entity_id=str(latest_sub.id),
        summary=summary,
    )
    await db.commit()
    return {
        "ok": True,
        "action": action,
        "subscription_id": str(latest_sub.id),
        "subscription_status": latest_sub.subscription_status,
        "payment_status": latest_sub.payment_status,
    }


@router.post("/students", response_model=MessStudentOut, status_code=status.HTTP_201_CREATED)
async def add_mess_student(
    payload: MessStudentCreateRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_STUDENTS")),
    db: AsyncSession = Depends(get_db),
) -> MessStudentOut:
    mobile = payload.mobile_number.strip()
    existing = await db.scalar(
        select(MessStudent).where(MessStudent.mess_id == auth.mess_id, MessStudent.mobile_number == mobile)
    )
    if existing:
        raise AppError("STUDENT_EXISTS", "A student with this mobile number is already in your directory", status.HTTP_409_CONFLICT)

    if not is_pro_active(auth.mess):
        active_stu_count = (
            await db.scalar(
                select(func.count(MessStudent.id)).where(
                    MessStudent.mess_id == auth.mess_id,
                    MessStudent.status == "ACTIVE",
                )
            )
            or 0
        )
        if active_stu_count >= FREE_MAX_ACTIVE_STUDENTS:
            require_pro(auth.mess, "unlimited_students")

    email_clean = payload.email.lower().strip() if payload.email else None
    matched_user = await db.scalar(
        select(User).where(
            User.mobile_number == mobile,
            User.is_mobile_verified.is_(True),
            User.role == "STUDENT",
        )
    )
    if not matched_user and email_clean:
        matched_user = await db.scalar(
            select(User).where(
                func.lower(User.email) == email_clean,
                User.is_email_verified.is_(True),
                User.role == "STUDENT",
            )
        )
    student = MessStudent(
        mess_id=auth.mess_id,
        user_id=matched_user.id if matched_user else None,
        full_name=payload.full_name.strip(),
        mobile_number=mobile,
        email=email_clean or (matched_user.email if matched_user else None),
        plan_notes=payload.plan_notes.strip() if payload.plan_notes else None,
        enrollment_source="OFFLINE_ADDED",
        status="ACTIVE",
        notes=payload.notes.strip() if payload.notes else None,
        added_by_id=auth.user.id,
    )
    db.add(student)
    await db.flush()

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="MESS_STUDENT_ADDED",
        entity_type="MESS_STUDENT",
        entity_id=str(student.id),
        summary=f"Added offline student '{student.full_name}' ({mobile})",
    )
    await db.commit()
    await db.refresh(student)
    return MessStudentOut(
        id=student.id,
        mess_id=student.mess_id,
        user_id=student.user_id,
        full_name=student.full_name,
        mobile_number=student.mobile_number,
        email=student.email,
        plan_notes=student.plan_notes,
        enrollment_source=student.enrollment_source,
        status=student.status,
        notes=student.notes,
        linked_account=student.user_id is not None,
        created_at=student.created_at,
    )


@router.patch("/students/{student_id}", response_model=MessStudentOut)
async def update_mess_student(
    student_id: UUID,
    payload: MessStudentUpdateRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_STUDENTS")),
    db: AsyncSession = Depends(get_db),
) -> MessStudentOut:
    student = await db.scalar(select(MessStudent).where(MessStudent.id == student_id))
    if not student:
        raise AppError("STUDENT_NOT_FOUND", "Student record not found", status.HTTP_404_NOT_FOUND)
    if student.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's student", status.HTTP_403_FORBIDDEN)

    if payload.full_name is not None:
        student.full_name = payload.full_name.strip()
    if payload.plan_notes is not None:
        student.plan_notes = payload.plan_notes.strip()
    if payload.status is not None:
        new_st = payload.status
        if new_st == "ACTIVE" and student.status != "ACTIVE" and not is_pro_active(auth.mess):
            active_stu_count = (
                await db.scalar(
                    select(func.count(MessStudent.id)).where(
                        MessStudent.mess_id == auth.mess_id,
                        MessStudent.status == "ACTIVE",
                    )
                )
                or 0
            )
            if active_stu_count >= FREE_MAX_ACTIVE_STUDENTS:
                require_pro(auth.mess, "unlimited_students")
        student.status = new_st
    if payload.notes is not None:
        student.notes = payload.notes.strip()

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="MESS_STUDENT_UPDATED",
        entity_type="MESS_STUDENT",
        entity_id=str(student.id),
        summary=f"Updated student '{student.full_name}' (status={student.status})",
    )
    await db.commit()
    await db.refresh(student)
    return MessStudentOut(
        id=student.id,
        mess_id=student.mess_id,
        user_id=student.user_id,
        full_name=student.full_name,
        mobile_number=student.mobile_number,
        email=student.email,
        plan_notes=student.plan_notes,
        enrollment_source=student.enrollment_source,
        status=student.status,
        notes=student.notes,
        linked_account=student.user_id is not None,
        created_at=student.created_at,
    )


@router.get("/individual-orders")
async def list_mess_individual_orders(
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    if auth.user.role not in {"MESS_OWNER", "MESS_EMPLOYEE"} or not auth.mess_id or not auth.mess:
        raise AppError("FORBIDDEN", "Mess staff access required", status.HTTP_403_FORBIDDEN)
    if auth.mess.status != "APPROVED":
        raise AppError(
            "MESS_NOT_APPROVED",
            f"Mess status is {auth.mess.status}. Super Admin approval is required for operational access.",
            status.HTTP_403_FORBIDDEN,
        )
    if auth.user.role == "MESS_EMPLOYEE" and not (
        {"MANAGE_MEAL_PASSES", "MANAGE_PAYMENTS"} & auth.permissions
    ):
        raise AppError("PERMISSION_DENIED", "Requires MANAGE_MEAL_PASSES or MANAGE_PAYMENTS", status.HTTP_403_FORBIDDEN)

    orders = (
        await db.scalars(
            select(IndividualMealOrder)
            .where(IndividualMealOrder.mess_id == auth.mess_id)
            .order_by(desc(IndividualMealOrder.created_at))
            .limit(100)
        )
    ).all()
    student_ids = {o.student_id for o in orders}
    students_map = {}
    if student_ids:
        rows = (await db.execute(select(User.id, User.full_name, User.mobile_number).where(User.id.in_(student_ids)))).all()
        students_map = {r[0]: (r[1], r[2]) for r in rows}

    return [
        {
            "id": str(o.id),
            "order_code": o.order_code,
            "student_name": students_map.get(o.student_id, ("Student", ""))[0],
            "student_mobile": students_map.get(o.student_id, ("Student", ""))[1],
            "meal_date": o.meal_date.isoformat(),
            "slot": o.slot,
            "quantity": o.quantity,
            "unit_price": float(o.unit_price),
            "total_amount": float(o.total_amount),
            "payment_status": o.payment_status,
            "order_status": o.order_status,
            "created_at": o.created_at.isoformat(),
        }
        for o in orders
    ]
