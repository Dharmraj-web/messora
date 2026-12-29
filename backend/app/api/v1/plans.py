from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_db, require_owner_only, require_roles
from app.core.errors import AppError
from app.db.models import Mess, MessEmployee, MessStudent, ProUpgradeRequest, SubscriptionPlan, User
from app.services.audit import record_audit_log
from app.services.cache_service import invalidate_public_mess_cache
from app.services.notifications import notify_super_admins, send_notification
from app.services.plan_service import (
    FREE_MAX_ACTIVE_STUDENTS,
    FREE_MAX_EMPLOYEES,
    FREE_MAX_PLANS,
    PRO_FEATURE_LABELS,
    PRO_MAX_EMPLOYEES,
    PRO_MONTHLY_INR,
    PRO_MONTHLY_LIST_INR,
    PRO_YEARLY_INR,
    PRO_YEARLY_LIST_INR,
    effective_plan_tier,
    is_pro_active,
)

router = APIRouter(tags=["Messora Pro Plan & Billing"])


class ProUpgradeRequestCreate(BaseModel):
    billing_cycle: Literal["MONTHLY", "YEARLY"]
    payment_reference: Optional[str] = Field(default=None, max_length=120)
    owner_note: Optional[str] = Field(default=None, max_length=300)


class AdminMessPlanUpdateRequest(BaseModel):
    plan_tier: Literal["FREE", "PRO"]
    billing_cycle: Optional[Literal["MONTHLY", "YEARLY", "TRIAL"]] = None
    duration_days: Optional[int] = Field(default=None, ge=1, le=730)
    request_id: Optional[UUID] = None
    request_action: Optional[Literal["APPROVE", "REJECT"]] = None
    admin_note: Optional[str] = Field(default=None, max_length=300)


def _serialize_upgrade_request(req: ProUpgradeRequest, mess: Optional[Mess] = None, requester: Optional[User] = None) -> dict:
    return {
        "id": str(req.id),
        "mess_id": str(req.mess_id),
        "mess_name": mess.name if mess else None,
        "mess_slug": mess.slug if mess else None,
        "current_plan_tier": effective_plan_tier(mess) if mess else None,
        "requested_by_id": str(req.requested_by_id),
        "owner_name": requester.full_name if requester else None,
        "billing_cycle": req.billing_cycle,
        "quoted_amount_inr": req.quoted_amount_inr,
        "status": req.status,
        "payment_reference": req.payment_reference,
        "owner_note": req.owner_note,
        "admin_note": req.admin_note,
        "reviewed_at": req.reviewed_at.isoformat() if req.reviewed_at else None,
        "created_at": req.created_at.isoformat(),
    }


@router.get("/owner/plan")
async def get_owner_plan(
    auth: AuthContext = Depends(require_owner_only(require_approved=False)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess = auth.mess
    assert mess is not None
    now_utc = datetime.now(timezone.utc)
    pro_active = is_pro_active(mess, now_utc=now_utc)
    tier = "PRO" if pro_active else "FREE"

    active_students = (
        await db.scalar(
            select(func.count(MessStudent.id)).where(
                MessStudent.mess_id == mess.id,
                MessStudent.status == "ACTIVE",
            )
        )
        or 0
    )
    active_employees = (
        await db.scalar(
            select(func.count(MessEmployee.id)).where(
                MessEmployee.mess_id == mess.id,
                MessEmployee.is_active.is_(True),
            )
        )
        or 0
    )
    total_plans = (
        await db.scalar(
            select(func.count(SubscriptionPlan.id)).where(SubscriptionPlan.mess_id == mess.id)
        )
        or 0
    )
    latest_req = await db.scalar(
        select(ProUpgradeRequest)
        .where(ProUpgradeRequest.mess_id == mess.id)
        .order_by(desc(ProUpgradeRequest.created_at))
        .limit(1)
    )

    is_expired = (
        (mess.plan_tier or "FREE").upper() == "PRO"
        and mess.plan_expires_at is not None
        and not pro_active
    )

    return {
        "mess_id": str(mess.id),
        "mess_name": mess.name,
        "plan_tier": tier,
        "raw_plan_tier": (mess.plan_tier or "FREE").upper(),
        "is_pro_active": pro_active,
        "is_expired": is_expired,
        "billing_cycle": mess.billing_cycle,
        "plan_started_at": mess.plan_started_at.isoformat() if mess.plan_started_at else None,
        "plan_expires_at": mess.plan_expires_at.isoformat() if mess.plan_expires_at else None,
        "usage": {
            "active_students": int(active_students),
            "max_active_students": None if pro_active else FREE_MAX_ACTIVE_STUDENTS,
            "employees": int(active_employees),
            "max_employees": PRO_MAX_EMPLOYEES if pro_active else FREE_MAX_EMPLOYEES,
            "plans": int(total_plans),
            "max_plans": None if pro_active else FREE_MAX_PLANS,
        },
        "pricing": {
            "monthly_inr": PRO_MONTHLY_INR,
            "monthly_list_inr": PRO_MONTHLY_LIST_INR,
            "monthly_savings_inr": PRO_MONTHLY_LIST_INR - PRO_MONTHLY_INR,
            "yearly_inr": PRO_YEARLY_INR,
            "yearly_list_inr": PRO_YEARLY_LIST_INR,
            "yearly_savings_inr": PRO_YEARLY_LIST_INR - PRO_YEARLY_INR,
            "yearly_effective_monthly_inr": round(PRO_YEARLY_INR / 12),
        },
        "latest_request": _serialize_upgrade_request(latest_req) if latest_req else None,
        "pro_features": list(PRO_FEATURE_LABELS.keys()),
    }


@router.post("/owner/plan/request-upgrade", status_code=status.HTTP_201_CREATED)
async def request_pro_upgrade(
    payload: ProUpgradeRequestCreate,
    auth: AuthContext = Depends(require_owner_only(require_approved=False)),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess = auth.mess
    assert mess is not None
    quoted_inr = PRO_MONTHLY_INR if payload.billing_cycle == "MONTHLY" else PRO_YEARLY_INR

    existing_pending = await db.scalar(
        select(ProUpgradeRequest).where(
            ProUpgradeRequest.mess_id == mess.id,
            ProUpgradeRequest.status == "PENDING",
        )
    )
    if existing_pending:
        existing_pending.billing_cycle = payload.billing_cycle
        existing_pending.quoted_amount_inr = quoted_inr
        existing_pending.payment_reference = (payload.payment_reference or "").strip() or existing_pending.payment_reference
        existing_pending.owner_note = (payload.owner_note or "").strip() or existing_pending.owner_note
        req = existing_pending
    else:
        req = ProUpgradeRequest(
            mess_id=mess.id,
            requested_by_id=auth.user.id,
            billing_cycle=payload.billing_cycle,
            quoted_amount_inr=quoted_inr,
            status="PENDING",
            payment_reference=(payload.payment_reference or "").strip() or None,
            owner_note=(payload.owner_note or "").strip() or None,
        )
        db.add(req)
        await db.flush()

    await notify_super_admins(
        db,
        event_type="PRO_UPGRADE_REQUESTED",
        title=f"Messora Pro Request: {mess.name}",
        body=f"{mess.name} requested Messora Pro ({payload.billing_cycle} • ₹{quoted_inr}).",
        action_url="/admin/messes",
        metadata={"mess_id": str(mess.id), "request_id": str(req.id), "billing_cycle": payload.billing_cycle},
    )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess.id,
        action="PRO_UPGRADE_REQUESTED",
        entity_type="PRO_UPGRADE_REQUEST",
        entity_id=str(req.id),
        summary=f"Requested Messora Pro {payload.billing_cycle} (₹{quoted_inr})",
        after_data={"billing_cycle": payload.billing_cycle, "quoted_amount_inr": quoted_inr},
    )
    await db.commit()
    await db.refresh(req)
    return _serialize_upgrade_request(req, mess=mess, requester=auth.user)


@router.get("/admin/plan-requests")
async def list_admin_plan_requests(
    status_filter: Optional[str] = Query(default=None),
    limit: int = Query(default=25, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    _: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    stmt = select(ProUpgradeRequest)
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(ProUpgradeRequest.status == status_filter.upper())
    rows = (
        await db.scalars(
            stmt.order_by(desc(ProUpgradeRequest.created_at)).limit(min(limit, 50)).offset(offset)
        )
    ).all()
    mess_ids = {r.mess_id for r in rows}
    user_ids = {r.requested_by_id for r in rows}
    mess_map: dict[UUID, Mess] = {}
    user_map: dict[UUID, User] = {}
    if mess_ids:
        for m in (await db.scalars(select(Mess).where(Mess.id.in_(mess_ids)))).all():
            mess_map[m.id] = m
    if user_ids:
        for u in (await db.scalars(select(User).where(User.id.in_(user_ids)))).all():
            user_map[u.id] = u
    return [
        _serialize_upgrade_request(r, mess=mess_map.get(r.mess_id), requester=user_map.get(r.requested_by_id))
        for r in rows
    ]


@router.post("/admin/messes/{mess_id}/plan")
async def admin_update_mess_plan(
    mess_id: UUID,
    payload: AdminMessPlanUpdateRequest,
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id).with_for_update())
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found", status.HTTP_404_NOT_FOUND)

    now_utc = datetime.now(timezone.utc)
    before = {
        "plan_tier": mess.plan_tier,
        "billing_cycle": mess.billing_cycle,
        "plan_expires_at": mess.plan_expires_at.isoformat() if mess.plan_expires_at else None,
    }

    target_req: Optional[ProUpgradeRequest] = None
    if payload.request_id:
        target_req = await db.scalar(
            select(ProUpgradeRequest).where(
                ProUpgradeRequest.id == payload.request_id,
                ProUpgradeRequest.mess_id == mess.id,
            )
        )
    else:
        target_req = await db.scalar(
            select(ProUpgradeRequest)
            .where(ProUpgradeRequest.mess_id == mess.id, ProUpgradeRequest.status == "PENDING")
            .order_by(desc(ProUpgradeRequest.created_at))
            .limit(1)
        )

    if payload.request_action == "REJECT":
        if target_req:
            target_req.status = "REJECTED"
            target_req.admin_note = (payload.admin_note or "").strip() or "Upgrade request not approved"
            target_req.reviewed_by_id = auth.user.id
            target_req.reviewed_at = now_utc
        await send_notification(
            db,
            recipient_user_id=mess.owner_id,
            mess_id=mess.id,
            event_type="PRO_UPGRADE_REJECTED",
            title="Messora Pro Request Not Approved",
            body=(payload.admin_note or "Please verify your payment details and submit again.").strip(),
            action_url="/owner/pricing",
        )
        await record_audit_log(
            db,
            actor=auth.user,
            mess_id=mess.id,
            action="MESS_PLAN_REQUEST_REJECTED",
            entity_type="MESS",
            entity_id=str(mess.id),
            summary=f"Rejected Pro upgrade request for '{mess.name}'",
            before_data=before,
            after_data=before,
        )
        await db.commit()
        return {
            "mess_id": str(mess.id),
            "plan_tier": effective_plan_tier(mess, now_utc=now_utc),
            "is_pro_active": is_pro_active(mess, now_utc=now_utc),
            "billing_cycle": mess.billing_cycle,
            "plan_expires_at": mess.plan_expires_at.isoformat() if mess.plan_expires_at else None,
        }

    if payload.plan_tier == "PRO":
        cycle = payload.billing_cycle or (target_req.billing_cycle if target_req else "MONTHLY")
        default_days = 365 if cycle == "YEARLY" else (14 if cycle == "TRIAL" else 30)
        days = payload.duration_days or default_days
        mess.plan_tier = "PRO"
        mess.billing_cycle = cycle
        mess.plan_started_at = now_utc
        mess.plan_expires_at = now_utc + timedelta(days=days)
        if target_req and target_req.status == "PENDING":
            target_req.status = "APPROVED"
            target_req.admin_note = (payload.admin_note or "").strip() or f"Activated {cycle} ({days}d)"
            target_req.reviewed_by_id = auth.user.id
            target_req.reviewed_at = now_utc
        await send_notification(
            db,
            recipient_user_id=mess.owner_id,
            mess_id=mess.id,
            event_type="PRO_PLAN_ACTIVATED",
            title="Messora Pro Activated!",
            body=f"Your mess '{mess.name}' is now on Messora Pro ({cycle}) until {mess.plan_expires_at.date().isoformat()}.",
            action_url="/owner/pricing",
        )
    else:
        mess.plan_tier = "FREE"
        mess.billing_cycle = None
        mess.plan_started_at = None
        mess.plan_expires_at = None
        await send_notification(
            db,
            recipient_user_id=mess.owner_id,
            mess_id=mess.id,
            event_type="PRO_PLAN_UPDATED",
            title="Mess Plan Switched to Free",
            body=f"'{mess.name}' has been moved to the Free tier.",
            action_url="/owner/pricing",
        )

    after = {
        "plan_tier": mess.plan_tier,
        "billing_cycle": mess.billing_cycle,
        "plan_expires_at": mess.plan_expires_at.isoformat() if mess.plan_expires_at else None,
    }
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess.id,
        action="MESS_PLAN_UPDATED",
        entity_type="MESS",
        entity_id=str(mess.id),
        summary=f"Set '{mess.name}' plan to {mess.plan_tier} ({mess.billing_cycle or 'FREE'})",
        before_data=before,
        after_data=after,
    )
    await db.commit()
    invalidate_public_mess_cache()
    return {
        "mess_id": str(mess.id),
        "plan_tier": effective_plan_tier(mess, now_utc=now_utc),
        "is_pro_active": is_pro_active(mess, now_utc=now_utc),
        "billing_cycle": mess.billing_cycle,
        "plan_started_at": mess.plan_started_at.isoformat() if mess.plan_started_at else None,
        "plan_expires_at": mess.plan_expires_at.isoformat() if mess.plan_expires_at else None,
    }
