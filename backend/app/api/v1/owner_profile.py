import hashlib
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_current_auth, get_db, require_owner_only
from app.core.errors import AppError
from app.db.models import MessChangeRequest, MessPhoto
from app.schemas.mess import ChangeRequestOut, MessPhotoOut, VALID_CATEGORIES, VALID_SLOTS
from app.schemas.operations import (
    MessChangeRequestCreate,
    MessPhotoAddRequest,
    OwnerPaymentDetailsRequest,
    OwnerProfilePatchRequest,
    PhoneOtpRequest,
    PhoneOtpVerifyRequest,
)
from app.services.audit import record_audit_log
from app.services.cache_service import invalidate_public_mess_cache
from app.services.notifications import notify_super_admins
from app.services.otp import create_and_dispatch_otp, verify_otp_code
from app.services.payment_service import validate_upi_id
from app.services.storage_service import save_upi_qr_image

router = APIRouter(prefix="/owner/profile", tags=["Owner Hybrid Profile"])
payment_settings_router = APIRouter(prefix="/owner", tags=["Owner Payment Settings"])


@router.get("")
async def get_owner_profile(
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if auth.user.role not in {"MESS_OWNER", "MESS_EMPLOYEE"} or not auth.mess or not auth.mess_id:
        raise AppError("FORBIDDEN", "Mess staff access required", status.HTTP_403_FORBIDDEN)

    mess = auth.mess
    photos = (
        await db.scalars(select(MessPhoto).where(MessPhoto.mess_id == mess.id).order_by(MessPhoto.sort_order))
    ).all()
    change_requests = (
        await db.scalars(
            select(MessChangeRequest)
            .where(MessChangeRequest.mess_id == mess.id)
            .order_by(desc(MessChangeRequest.created_at))
            .limit(20)
        )
    ).all()

    return {
        "mess": {
            "id": str(mess.id),
            "name": mess.name,
            "slug": mess.slug,
            "category": mess.category,
            "registered_address": mess.registered_address,
            "area": mess.area,
            "city": mess.city,
            "pincode": mess.pincode,
            "description": mess.description,
            "contact_phone": mess.contact_phone,
            "upi_id": mess.upi_id,
            "upi_display_name": mess.upi_display_name,
            "upi_qr_url": mess.upi_qr_url,
            "bank_account_holder": mess.bank_account_holder if auth.user.role == "MESS_OWNER" else None,
            "bank_name": mess.bank_name if auth.user.role == "MESS_OWNER" else None,
            "bank_account_number": mess.bank_account_number if auth.user.role == "MESS_OWNER" else None,
            "bank_ifsc": mess.bank_ifsc if auth.user.role == "MESS_OWNER" else None,
            "payout_mode": mess.payout_mode,
            "razorpay_account_id": mess.razorpay_account_id,
            "payout_status": mess.payout_status,
            "settlement_bank_ref": mess.settlement_bank_ref,
            "ownership_info": mess.ownership_info or {},
            "status": mess.status,
            "is_open": mess.is_open,
            "is_listed": mess.is_listed,
            "available_slots": list(mess.available_slots or []),
            "admin_review_note": mess.admin_review_note,
        },
        "photos": [
            MessPhotoOut(
                id=p.id, photo_url=p.photo_url, is_cover=p.is_cover, caption=p.caption, sort_order=p.sort_order
            ).model_dump()
            for p in photos
        ],
        "change_requests": [
            ChangeRequestOut(
                id=r.id,
                mess_id=r.mess_id,
                mess_name=mess.name,
                status=r.status,
                old_values=r.old_values,
                new_values=r.new_values,
                reason=r.reason,
                review_note=r.review_note,
                reviewed_at=r.reviewed_at,
                created_at=r.created_at,
            ).model_dump()
            for r in change_requests
        ],
    }


@router.patch("")
async def update_ordinary_profile(
    payload: OwnerProfilePatchRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> dict:
    # Enforce Hybrid Profile Rule: sensitive fields must go through change requests
    if payload.name is not None or payload.registered_address is not None or payload.ownership_info is not None:
        raise AppError(
            "SENSITIVE_FIELD_REQUIRES_APPROVAL",
            "Mess name, registered address, and ownership info require Super Admin approval. Submit a change request instead.",
            status.HTTP_400_BAD_REQUEST,
        )

    mess = auth.mess
    before: dict = {}
    after: dict = {}

    if payload.description is not None and payload.description != mess.description:
        before["description"] = mess.description
        mess.description = payload.description.strip()
        after["description"] = mess.description

    if payload.area is not None and payload.area.strip() != mess.area:
        before["area"] = mess.area
        mess.area = payload.area.strip()
        after["area"] = mess.area

    if payload.city is not None and payload.city.strip() != mess.city:
        before["city"] = mess.city
        mess.city = payload.city.strip()
        after["city"] = mess.city

    if payload.pincode is not None and payload.pincode.strip() != mess.pincode:
        before["pincode"] = mess.pincode
        mess.pincode = payload.pincode.strip()
        after["pincode"] = mess.pincode

    if payload.category is not None:
        cat = payload.category.upper()
        if cat not in VALID_CATEGORIES:
            raise AppError("INVALID_CATEGORY", f"Category must be one of {sorted(VALID_CATEGORIES)}")
        if cat != mess.category:
            before["category"] = mess.category
            mess.category = cat
            after["category"] = cat

    if payload.is_open is not None and payload.is_open != mess.is_open:
        before["is_open"] = mess.is_open
        mess.is_open = payload.is_open
        after["is_open"] = mess.is_open

    if payload.is_listed is not None and payload.is_listed != mess.is_listed:
        before["is_listed"] = mess.is_listed
        mess.is_listed = payload.is_listed
        after["is_listed"] = mess.is_listed

    if payload.upi_id is not None:
        validated_upi = validate_upi_id(payload.upi_id)
        if validated_upi != mess.upi_id:
            before["upi_id"] = mess.upi_id
            mess.upi_id = validated_upi
            after["upi_id"] = validated_upi

    if payload.upi_display_name is not None:
        clean_dn = payload.upi_display_name.strip() or None
        if clean_dn != mess.upi_display_name:
            before["upi_display_name"] = mess.upi_display_name
            mess.upi_display_name = clean_dn
            after["upi_display_name"] = clean_dn

    if payload.latitude is not None and payload.latitude != mess.latitude:
        before["latitude"] = mess.latitude
        mess.latitude = payload.latitude
        after["latitude"] = payload.latitude

    if payload.longitude is not None and payload.longitude != mess.longitude:
        before["longitude"] = mess.longitude
        mess.longitude = payload.longitude
        after["longitude"] = payload.longitude

    if payload.diet_summary is not None:
        clean_diet = payload.diet_summary.strip().upper() or None
        if clean_diet and clean_diet not in {"VEG", "NON_VEG", "BOTH"}:
            raise AppError("INVALID_DIET_SUMMARY", "diet_summary must be VEG, NON_VEG, or BOTH")
        if clean_diet != mess.diet_summary:
            before["diet_summary"] = mess.diet_summary
            mess.diet_summary = clean_diet
            after["diet_summary"] = clean_diet

    if payload.available_slots is not None:
        slots = [s.upper() for s in payload.available_slots if s.upper() in VALID_SLOTS]
        if not slots:
            raise AppError("INVALID_SLOTS", "At least one valid meal slot is required")
        if slots != mess.available_slots:
            before["available_slots"] = mess.available_slots
            mess.available_slots = slots
            after["available_slots"] = slots

    if after:
        await record_audit_log(
            db,
            actor=auth.user,
            mess_id=mess.id,
            action="MESS_PROFILE_UPDATED",
            entity_type="MESS",
            entity_id=str(mess.id),
            summary=f"Updated ordinary profile fields ({', '.join(after.keys())})",
            before_data=before,
            after_data=after,
        )
        await db.commit()
        invalidate_public_mess_cache()

    return {"message": "Profile updated successfully.", "updated_fields": list(after.keys())}


@router.post("/photos", status_code=status.HTTP_201_CREATED)
async def add_mess_photo(
    payload: MessPhotoAddRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> MessPhotoOut:
    existing = (await db.scalars(select(MessPhoto).where(MessPhoto.mess_id == auth.mess_id))).all()
    if payload.is_cover:
        for p in existing:
            p.is_cover = False

    photo = MessPhoto(
        mess_id=auth.mess_id,
        photo_url=payload.photo_url,
        is_cover=payload.is_cover or len(existing) == 0,
        caption=payload.caption,
        sort_order=len(existing),
    )
    db.add(photo)
    await db.flush()
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="MESS_PHOTO_ADDED",
        entity_type="MESS_PHOTO",
        entity_id=str(photo.id),
        summary="Added a new mess photo",
    )
    await db.commit()
    return MessPhotoOut(
        id=photo.id,
        photo_url=photo.photo_url,
        is_cover=photo.is_cover,
        caption=photo.caption,
        sort_order=photo.sort_order,
    )


@router.delete("/photos/{photo_id}")
async def delete_mess_photo(
    photo_id: UUID,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> dict:
    photo = await db.scalar(select(MessPhoto).where(MessPhoto.id == photo_id))
    if not photo:
        raise AppError("PHOTO_NOT_FOUND", "Photo not found", status.HTTP_404_NOT_FOUND)
    if photo.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Cannot delete another mess's photo", status.HTTP_403_FORBIDDEN)
    await db.delete(photo)
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="MESS_PHOTO_REMOVED",
        entity_type="MESS_PHOTO",
        entity_id=str(photo_id),
        summary="Removed a mess photo",
    )
    await db.commit()
    return {"message": "Photo deleted."}


@router.post("/change-request", response_model=ChangeRequestOut, status_code=status.HTTP_201_CREATED)
async def create_sensitive_change_request(
    payload: MessChangeRequestCreate,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> ChangeRequestOut:
    mess = auth.mess
    old_values: dict = {}
    new_values: dict = {}

    if payload.name is not None and payload.name.strip() != mess.name:
        old_values["name"] = mess.name
        new_values["name"] = payload.name.strip()
    if payload.registered_address is not None and payload.registered_address.strip() != mess.registered_address:
        old_values["registered_address"] = mess.registered_address
        new_values["registered_address"] = payload.registered_address.strip()
    if payload.ownership_info is not None and payload.ownership_info != (mess.ownership_info or {}):
        old_values["ownership_info"] = mess.ownership_info or {}
        new_values["ownership_info"] = payload.ownership_info

    if not new_values:
        raise AppError("NO_CHANGES", "Provide at least one changed important field (name, address, or ownership)")

    cr = MessChangeRequest(
        mess_id=mess.id,
        requested_by_id=auth.user.id,
        status="PENDING",
        old_values=old_values,
        new_values=new_values,
        reason=payload.reason.strip() if payload.reason else None,
    )
    db.add(cr)
    await db.flush()

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess.id,
        action="CHANGE_REQUEST_SUBMITTED",
        entity_type="MESS_CHANGE_REQUEST",
        entity_id=str(cr.id),
        summary=f"Submitted approval request to update {', '.join(new_values.keys())}",
        before_data=old_values,
        after_data=new_values,
    )
    await notify_super_admins(
        db,
        event_type="CHANGE_REQUEST_SUBMITTED",
        title="Sensitive Mess Change Request",
        body=f"{mess.name} requested to update {', '.join(new_values.keys())}.",
        mess_id=mess.id,
        action_url="/admin/change-requests",
        metadata={"change_request_id": str(cr.id), "mess_id": str(mess.id), "mess_name": mess.name},
        idempotency_key=f"cr_submitted:{cr.id}",
    )
    await db.commit()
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


@router.post("/phone/request-otp")
async def request_phone_change_otp(
    payload: PhoneOtpRequest,
    response: Response,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _, dev_code = await create_and_dispatch_otp(
        db,
        mobile_number=payload.new_phone.strip(),
        purpose="PHONE_CHANGE",
    )
    await db.commit()
    if dev_code:
        response.headers["X-Dev-OTP-Code"] = dev_code
    return {"message": f"OTP sent to {payload.new_phone.strip()} for phone verification."}


@router.post("/phone/verify")
async def verify_and_update_phone(
    payload: PhoneOtpVerifyRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> dict:
    new_phone = payload.new_phone.strip()
    await verify_otp_code(db, mobile_number=new_phone, purpose="PHONE_CHANGE", otp_code=payload.otp_code)

    old_phone = auth.mess.contact_phone
    auth.mess.contact_phone = new_phone

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess.id,
        action="MESS_CONTACT_PHONE_UPDATED",
        entity_type="MESS",
        entity_id=str(auth.mess.id),
        summary=f"Updated verified contact phone from {old_phone} to {new_phone}",
        before_data={"contact_phone": old_phone},
        after_data={"contact_phone": new_phone},
    )
    await db.commit()
    return {"message": "Contact phone verified and updated.", "contact_phone": new_phone}


def _mask_account_number(acc: str | None) -> str | None:
    if not acc:
        return None
    s = acc.strip()
    if len(s) <= 4:
        return "••••"
    return f"•••• {s[-4:]}"


@payment_settings_router.post("/payment-qr")
async def upload_owner_upi_qr(
    file: UploadFile = File(...),
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Upload or replace the mess owner's UPI QR code image (PNG/JPG/WebP, max 2 MB)."""
    mime_type = (file.content_type or "").lower().strip()
    if mime_type == "image/jpg":
        mime_type = "image/jpeg"
    if not mime_type or mime_type == "application/octet-stream":
        fname = (file.filename or "").lower()
        if fname.endswith(".png"):
            mime_type = "image/png"
        elif fname.endswith((".jpg", ".jpeg")):
            mime_type = "image/jpeg"
        elif fname.endswith(".webp"):
            mime_type = "image/webp"

    content = await file.read()
    qr_url = await run_in_threadpool(
        save_upi_qr_image,
        mess_id=auth.mess_id,
        content=content,
        mime_type=mime_type,
    )

    auth.mess.upi_qr_url = qr_url
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="MESS_UPI_QR_UPDATED",
        entity_type="MESS",
        entity_id=str(auth.mess_id),
        summary="Uploaded new mess UPI QR code image",
        after_data={"upi_qr_url": qr_url},
    )
    await db.commit()
    invalidate_public_mess_cache()
    return {"upi_qr_url": qr_url}


@payment_settings_router.patch("/payment-details")
async def update_owner_payment_details(
    payload: OwnerPaymentDetailsRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Update mess UPI ID and bank payout reference details (owner-only)."""
    mess = auth.mess
    after_audit: dict = {}

    if payload.upi_id is not None:
        validated_upi = validate_upi_id(payload.upi_id)
        mess.upi_id = validated_upi
        after_audit["upi_id"] = validated_upi
    if payload.bank_account_holder is not None:
        mess.bank_account_holder = payload.bank_account_holder.strip() or None
        after_audit["bank_account_holder"] = mess.bank_account_holder
    if payload.bank_name is not None:
        mess.bank_name = payload.bank_name.strip() or None
        after_audit["bank_name"] = mess.bank_name
    if payload.bank_account_number is not None:
        raw_acc = payload.bank_account_number.strip() or None
        mess.bank_account_number = raw_acc
        after_audit["bank_account_masked"] = _mask_account_number(raw_acc)
        if raw_acc and not mess.settlement_bank_ref:
            prefix = f"{mess.bank_name} " if mess.bank_name else ""
            mess.settlement_bank_ref = f"{prefix}{_mask_account_number(raw_acc)}"
    if payload.bank_ifsc is not None:
        mess.bank_ifsc = payload.bank_ifsc.strip().upper() or None
        after_audit["bank_ifsc"] = mess.bank_ifsc

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=mess.id,
        action="MESS_PAYMENT_DETAILS_UPDATED",
        entity_type="MESS",
        entity_id=str(mess.id),
        summary="Updated mess UPI & bank payout details",
        after_data=after_audit,
    )
    await db.commit()
    return {
        "message": "UPI & Bank details saved successfully.",
        "upi_id": mess.upi_id,
        "upi_qr_url": mess.upi_qr_url,
        "bank_account_holder": mess.bank_account_holder,
        "bank_name": mess.bank_name,
        "bank_account_number": mess.bank_account_number,
        "bank_ifsc": mess.bank_ifsc,
    }
