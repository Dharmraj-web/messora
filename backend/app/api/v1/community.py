import hmac
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import delete, desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import AuthContext, get_current_auth, get_db, require_mess_permission, require_owner_only, require_roles
from app.core.errors import AppError
from app.db.models import (
    Complaint,
    MealPass,
    Mess,
    MessEmployee,
    Notification,
    PushSubscription,
    Review,
    ReviewRatingHistory,
    User,
    UserNotificationPreference,
)
from app.schemas.phase4_to_6 import (
    AdminReviewModerateRequest,
    ComplaintCreateRequest,
    OwnerComplaintRespondRequest,
    OwnerReviewReplyRequest,
    PushSubscribeRequest,
    PushUnsubscribeRequest,
    ReviewCreateRequest,
    ReviewUpdateRequest,
)
from app.services.audit import record_audit_log
from app.services.cache_service import invalidate_public_mess_cache
from app.services.expiry_scheduler import run_expiry_and_reminders
from app.services.mess_helpers import close_expired_daily_menus
from app.services.notifications import notify_mess_staff_with_permission, send_notification
from app.services.payment_reconciliation import reconcile_stale_online_payments
from app.services.plan_service import require_pro
from app.services.trust_service import compute_mess_trust_profile

router = APIRouter(tags=["Reviews, Complaints & Notifications"])


# --- Helpers ---


async def recalculate_mess_ratings(db: AsyncSession, mess_id: UUID) -> None:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id).with_for_update())
    if not mess:
        return

    row = (
        await db.execute(
            select(
                func.count(Review.id),
                func.coalesce(func.avg(Review.overall_rating), 0),
                func.coalesce(func.avg(Review.food_quality), 0),
                func.coalesce(func.avg(Review.cleanliness), 0),
                func.coalesce(func.avg(Review.service), 0),
                func.coalesce(func.avg(Review.value_for_money), 0),
            ).where(Review.mess_id == mess_id, Review.is_moderated_hidden.is_(False))
        )
    ).one()

    cnt = int(row[0] or 0)
    mess.rating_count = cnt
    if cnt == 0:
        mess.rating_avg = Decimal("0.00")
        mess.rating_food_avg = Decimal("0.00")
        mess.rating_cleanliness_avg = Decimal("0.00")
        mess.rating_service_avg = Decimal("0.00")
        mess.rating_value_avg = Decimal("0.00")
    else:
        mess.rating_avg = Decimal(str(round(float(row[1]), 2)))
        mess.rating_food_avg = Decimal(str(round(float(row[2]), 2)))
        mess.rating_cleanliness_avg = Decimal(str(round(float(row[3]), 2)))
        mess.rating_service_avg = Decimal(str(round(float(row[4]), 2)))
        mess.rating_value_avg = Decimal(str(round(float(row[5]), 2)))
    await compute_mess_trust_profile(db, mess, persist=True)
    invalidate_public_mess_cache()


async def _serialize_review(db: AsyncSession, r: Review) -> dict:
    student = await db.scalar(select(User).where(User.id == r.student_id))
    history = (
        await db.scalars(
            select(ReviewRatingHistory)
            .where(ReviewRatingHistory.review_id == r.id)
            .order_by(desc(ReviewRatingHistory.changed_at))
        )
    ).all()
    return {
        "id": str(r.id),
        "mess_id": str(r.mess_id),
        "student_name": student.full_name if student else "Verified Diner",
        "overall_rating": float(r.overall_rating),
        "food_quality": r.food_quality,
        "cleanliness": r.cleanliness,
        "service": r.service,
        "value_for_money": r.value_for_money,
        "comment": r.comment,
        "suggestions": r.suggestions,
        "photo_urls": list(r.photo_urls or []),
        "owner_reply": r.owner_reply,
        "owner_replied_at": r.owner_replied_at.isoformat() if r.owner_replied_at else None,
        "is_moderated_hidden": r.is_moderated_hidden,
        "moderation_reason": r.moderation_reason,
        "is_edited": len(history) > 0,
        "rating_history": [
            {
                "id": str(h.id),
                "previous_ratings": h.previous_ratings_json,
                "new_ratings": h.new_ratings_json,
                "update_explanation": h.update_explanation,
                "changed_at": h.changed_at.isoformat(),
            }
            for h in history
        ],
        "created_at": r.created_at.isoformat(),
        "updated_at": r.updated_at.isoformat(),
    }


# --- Phase 6: Verified Reviews ---


@router.get("/marketplace/messes/{mess_id}/reviews")
async def get_mess_reviews_public(
    mess_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id, Mess.status == "APPROVED"))
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found", status.HTTP_404_NOT_FOUND)

    reviews = (
        await db.scalars(
            select(Review)
            .where(Review.mess_id == mess_id, Review.is_moderated_hidden.is_(False))
            .order_by(desc(Review.updated_at))
        )
    ).all()

    return {
        "aggregates": {
            "overall": float(mess.rating_avg),
            "food_quality": float(mess.rating_food_avg),
            "cleanliness": float(mess.rating_cleanliness_avg),
            "service": float(mess.rating_service_avg),
            "value_for_money": float(mess.rating_value_avg),
            "verified_review_count": mess.rating_count,
        },
        "reviews": [await _serialize_review(db, r) for r in reviews],
    }


@router.get("/student/reviews")
async def list_my_reviews(
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    reviews = (
        await db.scalars(select(Review).where(Review.student_id == auth.user.id).order_by(desc(Review.updated_at)))
    ).all()
    mess_ids = {r.mess_id for r in reviews}
    mess_map = {}
    if mess_ids:
        rows = (await db.execute(select(Mess.id, Mess.name, Mess.slug).where(Mess.id.in_(mess_ids)))).all()
        mess_map = {r[0]: (r[1], r[2]) for r in rows}

    out = []
    for r in reviews:
        item = await _serialize_review(db, r)
        item["mess_name"] = mess_map.get(r.mess_id, ("Mess", ""))[0]
        item["mess_slug"] = mess_map.get(r.mess_id, ("Mess", ""))[1]
        out.append(item)
    return out


@router.post("/student/messes/{mess_id}/reviews", status_code=status.HTTP_201_CREATED)
async def create_verified_review(
    mess_id: UUID,
    payload: ReviewCreateRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id, Mess.status == "APPROVED"))
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found", status.HTTP_404_NOT_FOUND)

    is_staff = (
        mess.owner_id == auth.user.id
        or (
            await db.scalar(
                select(MessEmployee.id).where(MessEmployee.mess_id == mess_id, MessEmployee.user_id == auth.user.id)
            )
        )
        is not None
    )
    if is_staff:
        raise AppError(
            "SELF_REVIEW_FORBIDDEN",
            "Mess owners and employees cannot submit reviews for their own mess.",
            status.HTTP_403_FORBIDDEN,
        )

    served_pass = await db.scalar(
        select(MealPass)
        .where(
            MealPass.mess_id == mess_id,
            MealPass.student_id == auth.user.id,
            MealPass.status == "SERVED",
        )
        .order_by(MealPass.served_at)
    )
    if not served_pass:
        raise AppError(
            "VERIFIED_DINER_REQUIRED",
            "Only students with at least one SERVED meal pass at this mess can submit a verified review.",
            status.HTTP_403_FORBIDDEN,
        )

    existing = await db.scalar(select(Review).where(Review.mess_id == mess_id, Review.student_id == auth.user.id))
    if existing:
        raise AppError("REVIEW_ALREADY_EXISTS", "You have already reviewed this mess; update your existing review instead.", status.HTTP_409_CONFLICT)

    rev = Review(
        mess_id=mess_id,
        student_id=auth.user.id,
        first_verified_pass_id=served_pass.id,
        overall_rating=payload.overall_rating,
        food_quality=payload.food_quality,
        cleanliness=payload.cleanliness,
        service=payload.service,
        value_for_money=payload.value_for_money,
        comment=payload.comment.strip(),
        suggestions=payload.suggestions.strip() if payload.suggestions else None,
        photo_urls=payload.photo_urls,
    )
    db.add(rev)
    await db.flush()
    await recalculate_mess_ratings(db, mess_id)

    await send_notification(
        db,
        recipient_user_id=mess.owner_id,
        mess_id=mess_id,
        event_type="REVIEW_SUBMITTED",
        title="New Verified Diner Review",
        body=f"{auth.user.full_name} rated {mess.name} {payload.overall_rating}★.",
        action_url="/owner/reviews",
    )
    await db.commit()
    await db.refresh(rev)
    return await _serialize_review(db, rev)


@router.put("/student/messes/{mess_id}/reviews")
async def update_verified_review(
    mess_id: UUID,
    payload: ReviewUpdateRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rev = await db.scalar(
        select(Review).where(Review.mess_id == mess_id, Review.student_id == auth.user.id).with_for_update()
    )
    if not rev:
        raise AppError("REVIEW_NOT_FOUND", "No existing review found to update", status.HTTP_404_NOT_FOUND)

    prev_json = {
        "overall_rating": float(rev.overall_rating),
        "food_quality": rev.food_quality,
        "cleanliness": rev.cleanliness,
        "service": rev.service,
        "value_for_money": rev.value_for_money,
    }
    new_json = {
        "overall_rating": float(payload.overall_rating),
        "food_quality": payload.food_quality,
        "cleanliness": payload.cleanliness,
        "service": payload.service,
        "value_for_money": payload.value_for_money,
    }

    db.add(
        ReviewRatingHistory(
            review_id=rev.id,
            mess_id=mess_id,
            student_id=auth.user.id,
            previous_ratings_json=prev_json,
            new_ratings_json=new_json,
            update_explanation=payload.update_explanation,
        )
    )

    rev.overall_rating = payload.overall_rating
    rev.food_quality = payload.food_quality
    rev.cleanliness = payload.cleanliness
    rev.service = payload.service
    rev.value_for_money = payload.value_for_money
    rev.comment = payload.comment.strip()
    rev.suggestions = payload.suggestions.strip() if payload.suggestions else None
    rev.photo_urls = payload.photo_urls

    await db.flush()
    await recalculate_mess_ratings(db, mess_id)
    await db.commit()
    await db.refresh(rev)
    return await _serialize_review(db, rev)


@router.get("/owner/reviews")
async def list_owner_reviews(
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if auth.user.role != "MESS_OWNER" or not auth.mess_id or not auth.mess:
        raise AppError("FORBIDDEN", "Mess owner access required", status.HTTP_403_FORBIDDEN)

    reviews = (
        await db.scalars(
            select(Review).where(Review.mess_id == auth.mess_id).order_by(desc(Review.updated_at))
        )
    ).all()
    return {
        "aggregates": {
            "overall": float(auth.mess.rating_avg),
            "food_quality": float(auth.mess.rating_food_avg),
            "cleanliness": float(auth.mess.rating_cleanliness_avg),
            "service": float(auth.mess.rating_service_avg),
            "value_for_money": float(auth.mess.rating_value_avg),
            "verified_review_count": auth.mess.rating_count,
        },
        "reviews": [await _serialize_review(db, r) for r in reviews],
    }


@router.post("/owner/reviews/{review_id}/reply")
async def reply_to_review(
    review_id: UUID,
    payload: OwnerReviewReplyRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> dict:
    require_pro(auth.mess, "review_replies")
    rev = await db.scalar(select(Review).where(Review.id == review_id))
    if not rev:
        raise AppError("REVIEW_NOT_FOUND", "Review not found", status.HTTP_404_NOT_FOUND)
    if rev.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's review", status.HTTP_403_FORBIDDEN)

    rev.owner_reply = payload.owner_reply.strip()
    rev.owner_replied_by_user_id = auth.user.id
    rev.owner_replied_at = datetime.now(timezone.utc)

    await send_notification(
        db,
        recipient_user_id=rev.student_id,
        mess_id=rev.mess_id,
        event_type="REVIEW_REPLIED",
        title="Mess Owner Replied to Your Review",
        body=f"{auth.mess.name} replied: \"{rev.owner_reply[:100]}\"",
        action_url=f"/mess/{auth.mess.slug}",
    )
    await db.commit()
    await db.refresh(rev)
    return await _serialize_review(db, rev)


@router.post("/admin/reviews/{review_id}/moderate")
async def moderate_review(
    review_id: UUID,
    payload: AdminReviewModerateRequest,
    auth: AuthContext = Depends(require_roles("SUPER_ADMIN")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rev = await db.scalar(select(Review).where(Review.id == review_id).with_for_update())
    if not rev:
        raise AppError("REVIEW_NOT_FOUND", "Review not found", status.HTTP_404_NOT_FOUND)

    rev.is_moderated_hidden = payload.hide
    rev.moderation_reason = payload.moderation_reason.strip()
    rev.moderated_by_user_id = auth.user.id
    rev.moderated_at = datetime.now(timezone.utc)

    await db.flush()
    await recalculate_mess_ratings(db, rev.mess_id)
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=rev.mess_id,
        action="REVIEW_MODERATED",
        entity_type="REVIEW",
        entity_id=str(rev.id),
        summary=f"{'Hid' if payload.hide else 'Restored'} review {rev.id}: {rev.moderation_reason}",
    )
    await db.commit()
    await db.refresh(rev)
    return await _serialize_review(db, rev)


# --- Phase 6: Two-Party Complaints (Student <-> Mess Owner/Staff ONLY) ---


async def _serialize_complaint(db: AsyncSession, c: Complaint) -> dict:
    mess = await db.scalar(select(Mess).where(Mess.id == c.mess_id))
    student = await db.scalar(select(User).where(User.id == c.student_id))
    return {
        "id": str(c.id),
        "mess_id": str(c.mess_id),
        "mess_name": mess.name if mess else "Mess",
        "student_id": str(c.student_id),
        "student_name": student.full_name if student else "Student",
        "subject": c.subject,
        "description": c.description,
        "status": c.status,
        "owner_response": c.owner_response,
        "responded_at": c.responded_at.isoformat() if c.responded_at else None,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }


@router.post("/student/complaints", status_code=status.HTTP_201_CREATED)
async def submit_complaint(
    payload: ComplaintCreateRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess = await db.scalar(select(Mess).where(Mess.id == payload.mess_id, Mess.status == "APPROVED"))
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found", status.HTTP_404_NOT_FOUND)

    comp = Complaint(
        mess_id=mess.id,
        student_id=auth.user.id,
        subject=payload.subject.strip(),
        description=payload.description.strip(),
        status="SUBMITTED",
    )
    db.add(comp)
    await db.flush()

    await notify_mess_staff_with_permission(
        db,
        mess_id=mess.id,
        permission="MANAGE_COMPLAINTS",
        event_type="COMPLAINT_SUBMITTED",
        title="New Student Complaint",
        body=f"{auth.user.full_name}: {comp.subject}",
        action_url="/owner/complaints",
        metadata={"complaint_id": str(comp.id)},
    )
    await db.commit()
    await db.refresh(comp)
    return await _serialize_complaint(db, comp)


@router.get("/student/complaints")
async def list_student_complaints(
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (
        await db.scalars(
            select(Complaint).where(Complaint.student_id == auth.user.id).order_by(desc(Complaint.created_at))
        )
    ).all()
    return [await _serialize_complaint(db, c) for c in rows]


@router.patch("/student/complaints/{complaint_id}/close")
async def close_student_complaint(
    complaint_id: UUID,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    comp = await db.scalar(select(Complaint).where(Complaint.id == complaint_id))
    if not comp:
        raise AppError("COMPLAINT_NOT_FOUND", "Complaint not found", status.HTTP_404_NOT_FOUND)
    if comp.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Access denied", status.HTTP_403_FORBIDDEN)
    if comp.status != "RESOLVED":
        raise AppError("INVALID_STATUS", "Only RESOLVED complaints can be marked CLOSED by the student")
    comp.status = "CLOSED"
    await db.commit()
    await db.refresh(comp)
    return await _serialize_complaint(db, comp)


@router.get("/owner/complaints")
async def list_owner_complaints(
    status_filter: Optional[str] = None,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_COMPLAINTS")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    stmt = select(Complaint).where(Complaint.mess_id == auth.mess_id)
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(Complaint.status == status_filter.upper())
    rows = (await db.scalars(stmt.order_by(desc(Complaint.created_at)))).all()
    return [await _serialize_complaint(db, c) for c in rows]


@router.patch("/owner/complaints/{complaint_id}/respond")
async def respond_to_complaint(
    complaint_id: UUID,
    payload: OwnerComplaintRespondRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_COMPLAINTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    require_pro(auth.mess, "complaint_tracker")
    comp = await db.scalar(select(Complaint).where(Complaint.id == complaint_id))
    if not comp:
        raise AppError("COMPLAINT_NOT_FOUND", "Complaint not found", status.HTTP_404_NOT_FOUND)
    if comp.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's complaint", status.HTTP_403_FORBIDDEN)

    comp.status = payload.status
    comp.owner_response = payload.owner_response.strip()
    comp.responded_by_user_id = auth.user.id
    comp.responded_at = datetime.now(timezone.utc)

    await send_notification(
        db,
        recipient_user_id=comp.student_id,
        mess_id=comp.mess_id,
        event_type="COMPLAINT_RESPONSE",
        title=f"Complaint Update ({comp.status})",
        body=f"{auth.mess.name} responded to '{comp.subject}': {comp.owner_response[:120]}",
        action_url="/complaints",
        metadata={"complaint_id": str(comp.id)},
    )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="COMPLAINT_RESPONDED",
        entity_type="COMPLAINT",
        entity_id=str(comp.id),
        summary=f"Responded to complaint '{comp.subject}' -> {comp.status}",
    )
    await db.commit()
    await db.refresh(comp)
    return await _serialize_complaint(db, comp)


# --- Phase 6: Notifications, Web Push & Internal Expiry Scheduler ---


_EMPLOYEE_EXCLUDED_NOTIFICATION_EVENTS = {
    "MESS_PAYOUT_UPDATED",
    "PAYOUT_CONFIG_UPDATED",
    "SETTLEMENT_UPDATED",
    "BANK_DETAILS_UPDATED",
}
_PAYMENT_STAFF_NOTIFICATION_EVENTS = {
    "CASH_PAYMENT_PENDING",
    "UPI_UTR_SUBMITTED",
    "PAYMENT_PENDING_APPROVAL",
}
_SENSITIVE_NOTIFICATION_META_KEYS = {
    "bank_account_number",
    "bank_ifsc",
    "settlement_bank_ref",
    "razorpay_account_id",
}


def _notification_scope_conditions(auth: AuthContext) -> list:
    conds = [Notification.recipient_user_id == auth.user.id]
    if auth.user.role in ("MESS_OWNER", "MESS_EMPLOYEE"):
        if auth.mess_id is not None:
            conds.append(or_(Notification.mess_id.is_(None), Notification.mess_id == auth.mess_id))
        else:
            conds.append(Notification.mess_id.is_(None))
    if auth.user.role == "MESS_EMPLOYEE":
        conds.append(~Notification.event_type.in_(_EMPLOYEE_EXCLUDED_NOTIFICATION_EVENTS))
        if "MANAGE_PAYMENTS" not in auth.permissions:
            conds.append(~Notification.event_type.in_(_PAYMENT_STAFF_NOTIFICATION_EVENTS))
    return conds


def _sanitize_notification_metadata(auth: AuthContext, meta: Optional[dict]) -> dict:
    raw = dict(meta or {})
    raw.pop("idempotency_key", None)
    if auth.user.role in ("STUDENT", "MESS_EMPLOYEE"):
        for key in _SENSITIVE_NOTIFICATION_META_KEYS:
            raw.pop(key, None)
    return raw


@router.get("/notifications")
async def list_notifications(
    response: Response,
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    effective_limit = min(limit, 50)
    conds = _notification_scope_conditions(auth)
    rows = (
        await db.scalars(
            select(Notification)
            .where(*conds)
            .order_by(desc(Notification.created_at))
            .limit(effective_limit)
            .offset(offset)
        )
    ).all()
    unread_count = (
        await db.scalar(
            select(func.count(Notification.id)).where(
                *conds,
                Notification.read_at.is_(None),
            )
        )
        or 0
    )
    response.headers["X-Limit"] = str(effective_limit)
    response.headers["X-Offset"] = str(offset)
    return {
        "unread_count": int(unread_count),
        "limit": effective_limit,
        "offset": offset,
        "notifications": [
            {
                "id": str(n.id),
                "mess_id": str(n.mess_id) if n.mess_id else None,
                "event_type": n.event_type,
                "title": n.title,
                "body": n.body,
                "action_url": n.action_url,
                "metadata": _sanitize_notification_metadata(auth, n.metadata_json),
                "is_read": n.read_at is not None,
                "read_at": n.read_at.isoformat() if n.read_at else None,
                "created_at": n.created_at.isoformat(),
            }
            for n in rows
        ],
    }


@router.patch("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    conds = _notification_scope_conditions(auth)
    n = await db.scalar(
        select(Notification).where(Notification.id == notification_id, *conds)
    )
    if not n:
        raise AppError("NOTIFICATION_NOT_FOUND", "Notification not found", status.HTTP_404_NOT_FOUND)
    already_read = n.read_at is not None
    if not already_read:
        n.read_at = datetime.now(timezone.utc)
        await db.commit()
    return {
        "ok": True,
        "is_read": True,
        "already_read": already_read,
        "read_at": n.read_at.isoformat() if n.read_at else None,
    }


@router.post("/notifications/read-all")
@router.patch("/notifications/read-all")
async def mark_all_notifications_read(
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    conds = _notification_scope_conditions(auth)
    res = await db.execute(
        update(Notification)
        .where(*conds, Notification.read_at.is_(None))
        .values(read_at=datetime.now(timezone.utc))
    )
    await db.commit()
    return {"ok": True, "updated_count": int(res.rowcount or 0)}


@router.delete("/notifications/clear-read")
@router.post("/notifications/clear-read")
async def clear_read_notifications(
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    conds = _notification_scope_conditions(auth)
    res = await db.execute(
        delete(Notification).where(*conds, Notification.read_at.is_not(None))
    )
    await db.commit()
    return {"ok": True, "deleted_count": int(res.rowcount or 0)}


@router.post("/notifications/push-subscribe", status_code=status.HTTP_201_CREATED)
async def subscribe_push(
    payload: PushSubscribeRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    existing = await db.scalar(select(PushSubscription).where(PushSubscription.endpoint == payload.endpoint))
    if existing:
        existing.user_id = auth.user.id
        existing.p256dh = payload.p256dh
        existing.auth = payload.auth
        existing.user_agent = payload.user_agent
    else:
        db.add(
            PushSubscription(
                user_id=auth.user.id,
                endpoint=payload.endpoint,
                p256dh=payload.p256dh,
                auth=payload.auth,
                user_agent=payload.user_agent,
            )
        )
    await db.commit()
    return {"subscribed": True}


@router.delete("/notifications/push-subscribe")
async def unsubscribe_push(
    payload: PushUnsubscribeRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sub = await db.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == payload.endpoint, PushSubscription.user_id == auth.user.id
        )
    )
    if sub:
        await db.delete(sub)
        await db.commit()
    return {"unsubscribed": True}


@router.post("/notifications/test-push")
async def send_test_push(
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = get_settings()
    if not settings.is_development and auth.user.role != "SUPER_ADMIN":
        raise AppError("FORBIDDEN", "Test push available in development or for Super Admin only", status.HTTP_403_FORBIDDEN)
    await send_notification(
        db,
        recipient_user_id=auth.user.id,
        event_type="TEST_PUSH",
        title="Messora Push Connected",
        body="Real-time alerts for approvals, meal passes & expiry reminders are active.",
        action_url="/",
    )
    await db.commit()
    return {"sent": True}


@router.get("/messes/{mess_id}/trust")
async def get_public_mess_trust_profile(
    mess_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id, Mess.status == "APPROVED", Mess.is_listed.is_(True)))
    if not mess:
        raise AppError("MESS_NOT_FOUND", "Mess not found", status.HTTP_404_NOT_FOUND)
    profile = await compute_mess_trust_profile(db, mess, persist=True)
    await db.commit()
    return profile


class NotificationPreferencesUpdateRequest(BaseModel):
    in_app_enabled: bool = True
    push_enabled: bool = True
    email_enabled: bool = True
    expiry_reminders_enabled: bool = True


@router.get("/notifications/preferences")
async def get_notification_preferences(
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    pref = await db.scalar(
        select(UserNotificationPreference).where(UserNotificationPreference.user_id == auth.user.id)
    )
    if not pref:
        return {
            "in_app_enabled": True,
            "push_enabled": True,
            "email_enabled": True,
            "expiry_reminders_enabled": True,
        }
    return {
        "in_app_enabled": pref.in_app_enabled,
        "push_enabled": pref.push_enabled,
        "email_enabled": pref.email_enabled,
        "expiry_reminders_enabled": pref.expiry_reminders_enabled,
    }


@router.put("/notifications/preferences")
async def update_notification_preferences(
    payload: NotificationPreferencesUpdateRequest,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    pref = await db.scalar(
        select(UserNotificationPreference).where(UserNotificationPreference.user_id == auth.user.id).with_for_update()
    )
    if not pref:
        pref = UserNotificationPreference(
            user_id=auth.user.id,
            in_app_enabled=payload.in_app_enabled,
            push_enabled=payload.push_enabled,
            email_enabled=payload.email_enabled,
            expiry_reminders_enabled=payload.expiry_reminders_enabled,
        )
        db.add(pref)
    else:
        pref.in_app_enabled = payload.in_app_enabled
        pref.push_enabled = payload.push_enabled
        pref.email_enabled = payload.email_enabled
        pref.expiry_reminders_enabled = payload.expiry_reminders_enabled
    await db.commit()
    return {
        "in_app_enabled": pref.in_app_enabled,
        "push_enabled": pref.push_enabled,
        "email_enabled": pref.email_enabled,
        "expiry_reminders_enabled": pref.expiry_reminders_enabled,
    }


@router.post("/internal/run-expiry-check")
async def trigger_expiry_check(
    x_cron_secret: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = get_settings()
    if not x_cron_secret or not hmac.compare_digest(x_cron_secret, settings.INTERNAL_CRON_SECRET):
        raise AppError("FORBIDDEN", "Invalid internal cron secret", status.HTTP_403_FORBIDDEN)
    return await run_expiry_and_reminders(db)


@router.post("/internal/reconcile-payments")
async def trigger_payment_reconciliation(
    x_cron_secret: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = get_settings()
    if not x_cron_secret or not hmac.compare_digest(x_cron_secret, settings.INTERNAL_CRON_SECRET):
        raise AppError("FORBIDDEN", "Invalid internal cron secret", status.HTTP_403_FORBIDDEN)
    return await reconcile_stale_online_payments(db)


@router.post("/internal/close-expired-menus")
async def trigger_close_expired_menus(
    x_cron_secret: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = get_settings()
    if not x_cron_secret or not hmac.compare_digest(x_cron_secret, settings.INTERNAL_CRON_SECRET):
        raise AppError("FORBIDDEN", "Invalid internal cron secret", status.HTTP_403_FORBIDDEN)
    closed = await close_expired_daily_menus(db)
    await db.commit()
    return {"ok": True, "closed_menus": closed}
