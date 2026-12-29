from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_db, require_roles
from app.core.errors import AppError
from app.db.models import (
    AuditLog,
    Mess,
    MessChangeRequest,
    MessDocument,
    MessEmployee,
    MessPhoto,
    Payment,
    Review,
    Subscription,
    TrustScoreDispute,
    User,
)
from app.schemas.mess import (
    AdminChangeRequestAction,
    AdminMessActionRequest,
    AdminMessPayoutUpdateRequest,
    AuditLogOut,
    ChangeRequestOut,
    MessAdminOut,
    MessDocumentOut,
    MessPhotoOut,
)
from app.services.audit import record_audit_log
from app.services.cache_service import invalidate_public_mess_cache
from app.services.archive_service import generate_mess_menu_csv, run_monthly_csv_archival
from app.services.cleanup_service import run_cleanup
from app.services.mess_helpers import generate_unique_slug
from app.services.notifications import notify_super_admins, send_notification
from app.services.plan_service import effective_plan_tier, is_pro_active
from app.services.trust_service import compute_mess_trust_profile

router = APIRouter(prefix="/admin", tags=["Super Admin"])


async def _serialize_mess_admin(db: AsyncSession, mess: Mess) -> MessAdminOut:
    owner = await db.scalar(select(User).where(User.id == mess.owner_id))
    photos = (
        await db.scalars(select(MessPhoto).where(MessPhoto.mess_id == mess.id).order_by(MessPhoto.sort_order))
    ).all()
    docs = (await db.scalars(select(MessDocument).where(MessDocument.mess_id == mess.id))).all()
    emp_count = await db.scalar(select(func.count(MessEmployee.id)).where(MessEmployee.mess_id == mess.id)) or 0
    return MessAdminOut(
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
        ownership_info=mess.ownership_info or {},
        payout_mode=mess.payout_mode,
        razorpay_account_id=mess.razorpay_account_id,
        payout_status=mess.payout_status,
        settlement_bank_ref=mess.settlement_bank_ref,
        status=mess.status,
        is_open=mess.is_open,
        is_listed=mess.is_listed,
        available_slots=list(mess.available_slots or []),
        rating_avg=mess.rating_avg,
        rating_count=mess.rating_count,
        plan_tier=effective_plan_tier(mess),
        is_pro=is_pro_active(mess),
        billing_cycle=mess.billing_cycle,
        plan_expires_at=mess.plan_expires_at,
        admin_review_note=mess.admin_review_note,
        owner_name=owner.full_name if owner else "Owner",
        owner_email=owner.email if owner else None,
        owner_mobile=owner.mobile_number if owner else None,
        photos=[
            MessPhotoOut(
                id=p.id, photo_url=p.photo_url, is_cover=p.is_cover, caption=p.caption, sort_order=p.sort_order
            )
            for p in photos
        ],
        documents=[
            MessDocumentOut(
                id=d.id, doc_type=d.doc_type, file_name=d.file_name, file_url=d.file_url, created_at=d.created_at
            )
            for d in docs
        ],
        employee_count=emp_count,
        created_at=mess.created_at,
    )


@router.get("/overview")
async def get_admin_overview(
    _: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    total_messes = await db.scalar(select(func.count(Mess.id))) or 0
    active_messes = await db.scalar(
        select(func.count(Mess.id)).where(Mess.status == "APPROVED", Mess.is_open.is_(True))
    ) or 0
    pending_approvals = await db.scalar(select(func.count(Mess.id)).where(Mess.status == "PENDING")) or 0
    pending_change_requests = (
        await db.scalar(select(func.count(MessChangeRequest.id)).where(MessChangeRequest.status == "PENDING")) or 0
    )
    total_students = await db.scalar(select(func.count(User.id)).where(User.role == "STUDENT")) or 0

    recent_messes = (
        await db.scalars(select(Mess).order_by(desc(Mess.created_at)).limit(6))
    ).all()
    recent_list = [await _serialize_mess_admin(db, m) for m in recent_messes]

    status_counts_rows = (
        await db.execute(select(Mess.status, func.count(Mess.id)).group_by(Mess.status))
    ).all()
    status_breakdown = {row[0]: row[1] for row in status_counts_rows}

    growth_series = [
        {"label": "Week 1", "messes": max(1, total_messes - 2), "students": max(1, total_students)},
        {"label": "Week 2", "messes": max(1, total_messes - 1), "students": max(1, total_students)},
        {"label": "Current", "messes": total_messes, "students": total_students},
    ]

    return {
        "kpis": {
            "total_messes": total_messes,
            "total_students": total_students,
            "active_messes": active_messes,
            "pending_approvals": pending_approvals,
            "pending_change_requests": pending_change_requests,
        },
        "status_breakdown": status_breakdown,
        "recent_registrations": recent_list,
        "growth_series": growth_series,
    }


@router.get("/messes", response_model=list[MessAdminOut])
async def list_messes_admin(
    status_filter: Optional[str] = None,
    q: Optional[str] = None,
    _: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> list[MessAdminOut]:
    stmt = select(Mess)
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(Mess.status == status_filter.upper())
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Mess.name.ilike(pattern), Mess.area.ilike(pattern), Mess.city.ilike(pattern))
        )
    stmt = stmt.order_by(desc(Mess.created_at))
    messes = (await db.scalars(stmt)).all()
    return [await _serialize_mess_admin(db, m) for m in messes]


@router.get("/messes/{mess_id}", response_model=MessAdminOut)
async def get_mess_admin(
    mess_id: UUID,
    _: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> MessAdminOut:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id))
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found", status.HTTP_404_NOT_FOUND)
    return await _serialize_mess_admin(db, mess)


async def _transition_mess_status(
    db: AsyncSession,
    *,
    mess_id: UUID,
    admin: User,
    new_status: str,
    note: Optional[str],
    require_note: bool,
    action_name: str,
) -> MessAdminOut:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id))
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found", status.HTTP_404_NOT_FOUND)

    clean_note = note.strip() if note else None
    if require_note and not clean_note:
        raise AppError("NOTE_REQUIRED", "A review note is required for this action", status.HTTP_400_BAD_REQUEST)

    old_status = mess.status
    mess.status = new_status
    mess.admin_review_note = clean_note
    if new_status == "APPROVED":
        mess.approved_at = datetime.now(timezone.utc)
        mess.approved_by_id = admin.id
        mess.is_listed = True

    await record_audit_log(
        db,
        actor=admin,
        mess_id=mess.id,
        action=action_name,
        entity_type="MESS",
        entity_id=str(mess.id),
        summary=f"Mess '{mess.name}' status changed {old_status} -> {new_status}",
        before_data={"status": old_status},
        after_data={"status": new_status, "note": clean_note},
    )
    await send_notification(
        db,
        recipient_user_id=mess.owner_id,
        mess_id=mess.id,
        event_type=action_name,
        title=f"Mess Status: {new_status.replace('_', ' ').title()}",
        body=(
            f"{mess.name} status updated from {old_status} to {new_status}."
            + (f" Note: {clean_note}" if clean_note else "")
        ),
        action_url="/owner/dashboard",
        metadata={"mess_id": str(mess.id), "mess_name": mess.name, "status": new_status},
        idempotency_key=f"mess_status:{mess.id}:{new_status}:{mess.approved_at.isoformat() if mess.approved_at else ''}",
    )
    await db.commit()
    await db.refresh(mess)
    invalidate_public_mess_cache()
    return await _serialize_mess_admin(db, mess)


@router.post("/messes/{mess_id}/approve", response_model=MessAdminOut)
async def approve_mess(
    mess_id: UUID,
    payload: AdminMessActionRequest = AdminMessActionRequest(),
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> MessAdminOut:
    return await _transition_mess_status(
        db,
        mess_id=mess_id,
        admin=auth.user,
        new_status="APPROVED",
        note=payload.note,
        require_note=False,
        action_name="MESS_APPROVED",
    )


@router.post("/messes/{mess_id}/reject", response_model=MessAdminOut)
async def reject_mess(
    mess_id: UUID,
    payload: AdminMessActionRequest,
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> MessAdminOut:
    return await _transition_mess_status(
        db,
        mess_id=mess_id,
        admin=auth.user,
        new_status="REJECTED",
        note=payload.note,
        require_note=True,
        action_name="MESS_REJECTED",
    )


@router.post("/messes/{mess_id}/request-resubmission", response_model=MessAdminOut)
async def request_resubmission(
    mess_id: UUID,
    payload: AdminMessActionRequest,
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> MessAdminOut:
    return await _transition_mess_status(
        db,
        mess_id=mess_id,
        admin=auth.user,
        new_status="RESUBMISSION_REQUIRED",
        note=payload.note,
        require_note=True,
        action_name="MESS_RESUBMISSION_REQUESTED",
    )


@router.post("/messes/{mess_id}/suspend", response_model=MessAdminOut)
async def suspend_mess(
    mess_id: UUID,
    payload: AdminMessActionRequest,
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> MessAdminOut:
    return await _transition_mess_status(
        db,
        mess_id=mess_id,
        admin=auth.user,
        new_status="SUSPENDED",
        note=payload.note,
        require_note=True,
        action_name="MESS_SUSPENDED",
    )


@router.post("/messes/{mess_id}/reactivate", response_model=MessAdminOut)
async def reactivate_mess(
    mess_id: UUID,
    payload: AdminMessActionRequest = AdminMessActionRequest(),
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> MessAdminOut:
    return await _transition_mess_status(
        db,
        mess_id=mess_id,
        admin=auth.user,
        new_status="APPROVED",
        note=payload.note,
        require_note=False,
        action_name="MESS_REACTIVATED",
    )


@router.get("/change-requests", response_model=list[ChangeRequestOut])
async def list_change_requests(
    status_filter: Optional[str] = None,
    _: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> list[ChangeRequestOut]:
    stmt = select(MessChangeRequest)
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(MessChangeRequest.status == status_filter.upper())
    stmt = stmt.order_by(desc(MessChangeRequest.created_at))
    reqs = (await db.scalars(stmt)).all()

    mess_ids = {r.mess_id for r in reqs}
    mess_names: dict[UUID, str] = {}
    if mess_ids:
        rows = (await db.execute(select(Mess.id, Mess.name).where(Mess.id.in_(mess_ids)))).all()
        mess_names = {row[0]: row[1] for row in rows}

    return [
        ChangeRequestOut(
            id=r.id,
            mess_id=r.mess_id,
            mess_name=mess_names.get(r.mess_id),
            status=r.status,
            old_values=r.old_values,
            new_values=r.new_values,
            reason=r.reason,
            review_note=r.review_note,
            reviewed_at=r.reviewed_at,
            created_at=r.created_at,
        )
        for r in reqs
    ]


@router.post("/change-requests/{request_id}/approve", response_model=ChangeRequestOut)
async def approve_change_request(
    request_id: UUID,
    payload: AdminChangeRequestAction = AdminChangeRequestAction(),
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> ChangeRequestOut:
    cr = await db.scalar(select(MessChangeRequest).where(MessChangeRequest.id == request_id))
    if not cr:
        raise AppError("CHANGE_REQUEST_NOT_FOUND", "Change request not found", status.HTTP_404_NOT_FOUND)
    if cr.status != "PENDING":
        raise AppError("ALREADY_REVIEWED", "Change request has already been reviewed", status.HTTP_400_BAD_REQUEST)

    mess = await db.scalar(select(Mess).where(Mess.id == cr.mess_id))
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Target mess not found", status.HTTP_404_NOT_FOUND)

    new_vals = cr.new_values or {}
    if "name" in new_vals and new_vals["name"]:
        mess.name = str(new_vals["name"]).strip()
        mess.slug = await generate_unique_slug(db, mess.name, exclude_mess_id=mess.id)
    if "registered_address" in new_vals and new_vals["registered_address"]:
        mess.registered_address = str(new_vals["registered_address"]).strip()
    if "ownership_info" in new_vals and isinstance(new_vals["ownership_info"], dict):
        mess.ownership_info = new_vals["ownership_info"]

    cr.status = "APPROVED"
    cr.reviewed_by_id = auth.user.id
    cr.review_note = payload.review_note.strip() if payload.review_note else None
    cr.reviewed_at = datetime.now(timezone.utc)

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess.id,
        action="CHANGE_REQUEST_APPROVED",
        entity_type="MESS_CHANGE_REQUEST",
        entity_id=str(cr.id),
        summary=f"Approved sensitive profile update for '{mess.name}'",
        before_data=cr.old_values,
        after_data=cr.new_values,
    )
    await send_notification(
        db,
        recipient_user_id=mess.owner_id,
        mess_id=mess.id,
        event_type="CHANGE_REQUEST_APPROVED",
        title="Profile Change Request Approved",
        body=f"Your sensitive profile update for {mess.name} has been approved and is now live.",
        action_url="/owner/settings",
        metadata={"change_request_id": str(cr.id), "mess_name": mess.name},
        idempotency_key=f"cr:{cr.id}:APPROVED",
    )
    await db.commit()
    invalidate_public_mess_cache()
    return ChangeRequestOut(
        id=cr.id,
        mess_id=cr.mess_id,
        mess_name=mess.name,
        status=cr.status,
        old_values=cr.old_values,
        new_values=cr.new_values,
        reason=cr.reason,
        review_note=cr.review_note,
        reviewed_at=cr.reviewed_at,
        created_at=cr.created_at,
    )


@router.post("/change-requests/{request_id}/reject", response_model=ChangeRequestOut)
async def reject_change_request(
    request_id: UUID,
    payload: AdminChangeRequestAction,
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> ChangeRequestOut:
    cr = await db.scalar(select(MessChangeRequest).where(MessChangeRequest.id == request_id))
    if not cr:
        raise AppError("CHANGE_REQUEST_NOT_FOUND", "Change request not found", status.HTTP_404_NOT_FOUND)
    if cr.status != "PENDING":
        raise AppError("ALREADY_REVIEWED", "Change request has already been reviewed", status.HTTP_400_BAD_REQUEST)
    if not payload.review_note or not payload.review_note.strip():
        raise AppError("NOTE_REQUIRED", "Review note is required when rejecting a change request")

    mess = await db.scalar(select(Mess).where(Mess.id == cr.mess_id))
    cr.status = "REJECTED"
    cr.reviewed_by_id = auth.user.id
    cr.review_note = payload.review_note.strip()
    cr.reviewed_at = datetime.now(timezone.utc)

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=cr.mess_id,
        action="CHANGE_REQUEST_REJECTED",
        entity_type="MESS_CHANGE_REQUEST",
        entity_id=str(cr.id),
        summary=f"Rejected sensitive profile update for '{mess.name if mess else cr.mess_id}'",
        after_data={"review_note": cr.review_note},
    )
    if mess:
        await send_notification(
            db,
            recipient_user_id=mess.owner_id,
            mess_id=mess.id,
            event_type="CHANGE_REQUEST_REJECTED",
            title="Profile Change Request Declined",
            body=f"Sensitive update for {mess.name} was declined: {cr.review_note}",
            action_url="/owner/settings",
            metadata={"change_request_id": str(cr.id), "mess_name": mess.name},
            idempotency_key=f"cr:{cr.id}:REJECTED",
        )
    await db.commit()
    return ChangeRequestOut(
        id=cr.id,
        mess_id=cr.mess_id,
        mess_name=mess.name if mess else None,
        status=cr.status,
        old_values=cr.old_values,
        new_values=cr.new_values,
        reason=cr.reason,
        review_note=cr.review_note,
        reviewed_at=cr.reviewed_at,
        created_at=cr.created_at,
    )


@router.get("/audit-logs", response_model=list[AuditLogOut])
async def list_platform_audit_logs(
    mess_id: Optional[UUID] = None,
    limit: int = 50,
    _: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> list[AuditLogOut]:
    stmt = select(AuditLog)
    if mess_id:
        stmt = stmt.where(AuditLog.mess_id == mess_id)
    stmt = stmt.order_by(desc(AuditLog.created_at)).limit(min(limit, 200))
    logs = (await db.scalars(stmt)).all()
    return [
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
        )
        for l in logs
    ]


@router.patch("/messes/{mess_id}/payout", response_model=MessAdminOut)
async def update_mess_payout_config(
    mess_id: UUID,
    payload: AdminMessPayoutUpdateRequest,
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> MessAdminOut:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id))
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found", status.HTTP_404_NOT_FOUND)

    rzp_acc = payload.razorpay_account_id.strip() if payload.razorpay_account_id else None
    if payload.payout_mode == "ROUTE_LINKED" and payload.payout_status == "VERIFIED" and not rzp_acc:
        raise AppError(
            "RAZORPAY_ACCOUNT_REQUIRED",
            "razorpay_account_id (acc_...) is required for verified ROUTE_LINKED payouts.",
            status.HTTP_400_BAD_REQUEST,
        )

    before = {
        "payout_mode": mess.payout_mode,
        "payout_status": mess.payout_status,
        "razorpay_account_id": mess.razorpay_account_id,
        "settlement_bank_ref": mess.settlement_bank_ref,
    }
    mess.payout_mode = payload.payout_mode
    mess.payout_status = payload.payout_status
    mess.razorpay_account_id = rzp_acc or None
    mess.settlement_bank_ref = payload.settlement_bank_ref.strip() if payload.settlement_bank_ref else None

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess.id,
        action="MESS_PAYOUT_UPDATED",
        entity_type="MESS",
        entity_id=str(mess.id),
        summary=f"Updated payout mode to {mess.payout_mode} ({mess.payout_status})",
        before_data=before,
        after_data={
            "payout_mode": mess.payout_mode,
            "payout_status": mess.payout_status,
            "razorpay_account_id": mess.razorpay_account_id,
            "settlement_bank_ref": mess.settlement_bank_ref,
        },
    )
    await send_notification(
        db,
        recipient_user_id=mess.owner_id,
        mess_id=mess.id,
        event_type="MESS_PAYOUT_UPDATED",
        title="Payout / Route Config Updated",
        body=f"Payout mode for {mess.name} is now {mess.payout_mode} ({mess.payout_status}).",
        action_url="/owner/settings",
        metadata={"mess_id": str(mess.id), "payout_mode": mess.payout_mode, "payout_status": mess.payout_status},
    )
    await notify_super_admins(
        db,
        event_type="PAYOUT_CONFIG_UPDATED",
        title="Payout / Route Configuration Updated",
        body=f"{mess.name} updated to {mess.payout_mode} ({mess.payout_status}).",
        mess_id=mess.id,
        action_url="/admin/messes",
        metadata={"mess_id": str(mess.id), "mess_name": mess.name, "payout_mode": mess.payout_mode, "payout_status": mess.payout_status},
    )
    await db.commit()
    await db.refresh(mess)
    invalidate_public_mess_cache()
    return await _serialize_mess_admin(db, mess)


@router.post("/maintenance/cleanup")
async def trigger_maintenance_cleanup(
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    summary = await run_cleanup(db)
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=None,
        action="MAINTENANCE_CLEANUP_EXECUTED",
        entity_type="SYSTEM",
        entity_id="cleanup",
        summary=(
            f"Pruned {summary['deleted_expired_otps']} expired OTPs, "
            f"{summary['deleted_old_read_notifications']} old read notifications, "
            f"{summary['deleted_stale_upi_drafts']} stale UPI drafts"
        ),
        after_data=summary,
    )
    await db.commit()
    return {"ok": True, **summary}


@router.post("/maintenance/archive-monthly")
async def trigger_monthly_csv_archive(
    month: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    summary = await run_monthly_csv_archival(db, month_key=month)
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=None,
        action="MONTHLY_CSV_ARCHIVAL_EXECUTED",
        entity_type="SYSTEM",
        entity_id="archive",
        summary=f"Archived {summary['archived_messes']} mess CSV report(s) for {summary['month']}",
        after_data={"month": summary["month"], "archived_messes": summary["archived_messes"]},
    )
    await db.commit()
    return {"ok": True, **summary}


@router.get("/export/monthly-report")
async def admin_download_mess_monthly_csv(
    mess_id: UUID,
    month: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    _: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> Response:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id))
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found", status.HTTP_404_NOT_FOUND)
    filename, content, _, _ = await generate_mess_menu_csv(db, mess, month_key=month, period="monthly")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class AdminTrustDisputeResolveRequest(BaseModel):
    status: str = Field(..., pattern="^(RESOLVED|DISMISSED)$")
    admin_note: str = Field(..., min_length=5, max_length=1500)


@router.get("/trust/disputes")
async def list_admin_trust_disputes(
    status_filter: Optional[str] = None,
    _: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    stmt = select(TrustScoreDispute).order_by(desc(TrustScoreDispute.created_at)).limit(50)
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(TrustScoreDispute.status == status_filter.upper())
    rows = (await db.scalars(stmt)).all()
    mess_ids = {r.mess_id for r in rows}
    mess_map: dict[UUID, Mess] = {}
    if mess_ids:
        m_rows = (await db.scalars(select(Mess).where(Mess.id.in_(mess_ids)))).all()
        mess_map = {m.id: m for m in m_rows}

    out = []
    for d in rows:
        m = mess_map.get(d.mess_id)
        trust = await compute_mess_trust_profile(db, m, persist=False) if m else None
        out.append(
            {
                "id": str(d.id),
                "mess_id": str(d.mess_id),
                "mess_name": m.name if m else "Mess",
                "reason": d.reason,
                "status": d.status,
                "admin_note": d.admin_resolution_note,
                "trust_score": trust["score"] if trust else None,
                "trust_tier": trust["tier"] if trust else None,
                "created_at": d.created_at.isoformat(),
                "resolved_at": d.reviewed_at.isoformat() if d.reviewed_at else None,
            }
        )
    return out


@router.post("/trust/disputes/{dispute_id}/resolve")
async def resolve_admin_trust_dispute(
    dispute_id: UUID,
    payload: AdminTrustDisputeResolveRequest,
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    dispute = await db.scalar(select(TrustScoreDispute).where(TrustScoreDispute.id == dispute_id).with_for_update())
    if not dispute:
        raise AppError("DISPUTE_NOT_FOUND", "Trust dispute not found", status.HTTP_404_NOT_FOUND)
    if dispute.status not in {"OPEN", "UNDER_REVIEW"}:
        raise AppError("ALREADY_RESOLVED", "Dispute has already been resolved", status.HTTP_409_CONFLICT)

    mess = await db.scalar(select(Mess).where(Mess.id == dispute.mess_id))
    dispute.status = payload.status
    dispute.admin_resolution_note = payload.admin_note.strip()
    dispute.reviewed_by_user_id = auth.user.id
    dispute.reviewed_at = datetime.now(timezone.utc)

    # Recompute trust deterministically — admin NEVER sets raw numeric score directly
    trust = await compute_mess_trust_profile(db, mess, persist=True) if mess else None

    if mess:
        await send_notification(
            db,
            recipient_user_id=mess.owner_id,
            mess_id=mess.id,
            event_type="TRUST_DISPUTE_RESOLVED",
            title=f"Trust Score Dispute {dispute.status}",
            body=f"Super Admin reviewed your trust dispute: {(dispute.admin_resolution_note or '')[:160]}",
            action_url="/owner/trust",
        )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=dispute.mess_id,
        action="TRUST_DISPUTE_RESOLVED",
        entity_type="TRUST_DISPUTE",
        entity_id=str(dispute.id),
        summary=f"Resolved trust dispute -> {dispute.status}",
        after_data={"status": dispute.status, "recomputed_score": trust["score"] if trust else None},
    )
    await db.commit()
    invalidate_public_mess_cache()
    return {
        "id": str(dispute.id),
        "status": dispute.status,
        "admin_note": dispute.admin_resolution_note,
        "trust": trust,
    }


@router.get("/reports")
async def get_admin_platform_reports(
    _: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    total_messes = await db.scalar(select(func.count(Mess.id))) or 0
    approved_messes = await db.scalar(select(func.count(Mess.id)).where(Mess.status == "APPROVED")) or 0
    pending_messes = await db.scalar(select(func.count(Mess.id)).where(Mess.status == "PENDING")) or 0
    suspended_messes = await db.scalar(select(func.count(Mess.id)).where(Mess.status == "SUSPENDED")) or 0
    total_students = await db.scalar(select(func.count(User.id)).where(User.role == "STUDENT")) or 0
    active_subscriptions = (
        await db.scalar(select(func.count(Subscription.id)).where(Subscription.subscription_status == "ACTIVE")) or 0
    )
    total_verified_paise = (
        await db.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(Payment.status.in_(("VERIFIED", "APPROVED"))))
        or 0
    )
    open_disputes = (
        await db.scalar(select(func.count(TrustScoreDispute.id)).where(TrustScoreDispute.status.in_(("OPEN", "UNDER_REVIEW")))) or 0
    )
    verified_reviews = await db.scalar(select(func.count(Review.id)).where(Review.is_moderated_hidden.is_(False))) or 0

    return {
        "summary": {
            "total_messes": int(total_messes),
            "approved_messes": int(approved_messes),
            "pending_messes": int(pending_messes),
            "suspended_messes": int(suspended_messes),
            "total_students": int(total_students),
            "active_subscriptions": int(active_subscriptions),
            "verified_payment_volume_inr": round(int(total_verified_paise) / 100, 2),
            "open_trust_disputes": int(open_disputes),
            "verified_reviews": int(verified_reviews),
        }
    }
