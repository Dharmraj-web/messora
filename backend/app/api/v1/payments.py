from datetime import datetime, timezone
import html
import json
import re
import secrets
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Header, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import AuthContext, get_current_auth, get_db, require_mess_permission, require_roles
from app.core.errors import AppError
from app.db.models import IndividualMealOrder, Mess, Payment, Subscription, SubscriptionPlan, User
from app.schemas.phase4_to_6 import (
    CashPaymentSelectRequest,
    OnlinePaymentInitiateRequest,
    OnlinePaymentVerifyRequest,
    OwnerPaymentDenyRequest,
    PaymentInitiateRequest,
    SubmitUtrRequest,
)
from app.services.audit import record_audit_log
from app.services.notifications import notify_mess_staff_with_permission, send_notification
from app.services.plan_service import require_pro
from app.services.payment_service import (
    build_upi_uri,
    compute_split_paise,
    create_razorpay_order_sdk,
    finalize_verified_payment,
    generate_messora_txn_ref,
    verify_razorpay_signature,
    verify_razorpay_webhook_signature,
)

router = APIRouter(tags=["Payments & Receipts"])


async def _load_and_validate_target(
    db: AsyncSession,
    *,
    student_id: UUID,
    target_type: str,
    target_id: UUID,
) -> tuple[UUID, int, str, Mess]:
    """Returns (mess_id, amount_paise, label, mess) after validating ownership and payable state."""
    if target_type == "SUBSCRIPTION":
        sub = await db.scalar(select(Subscription).where(Subscription.id == target_id))
        if not sub:
            raise AppError("SUBSCRIPTION_NOT_FOUND", "Subscription not found", status.HTTP_404_NOT_FOUND)
        if sub.student_id != student_id:
            raise AppError("FORBIDDEN", "Access denied for another student's subscription", status.HTTP_403_FORBIDDEN)
        if sub.request_status != "APPROVED":
            raise AppError("NOT_APPROVED", "Owner approval is required before paying", status.HTTP_400_BAD_REQUEST)
        if sub.payment_status == "PAID":
            raise AppError("ALREADY_PAID", "Subscription is already paid", status.HTTP_409_CONFLICT)
        mess = await db.scalar(select(Mess).where(Mess.id == sub.mess_id))
        if not mess or mess.status != "APPROVED":
            raise AppError("MESS_NOT_APPROVED", "Mess is not currently approved for new payments", status.HTTP_403_FORBIDDEN)
        plan = await db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.id == sub.plan_id))
        return sub.mess_id, sub.amount_paise, (plan.name if plan else "Subscription Plan"), mess

    order = await db.scalar(select(IndividualMealOrder).where(IndividualMealOrder.id == target_id))
    if not order:
        raise AppError("ORDER_NOT_FOUND", "Meal order not found", status.HTTP_404_NOT_FOUND)
    if order.student_id != student_id:
        raise AppError("FORBIDDEN", "Access denied for another student's order", status.HTTP_403_FORBIDDEN)
    if order.payment_status == "PAID":
        raise AppError("ALREADY_PAID", "Order is already paid", status.HTTP_409_CONFLICT)
    if order.order_status == "CANCELLED":
        raise AppError("ORDER_CANCELLED", "Cancelled order cannot be paid", status.HTTP_400_BAD_REQUEST)
    mess = await db.scalar(select(Mess).where(Mess.id == order.mess_id))
    if not mess or mess.status != "APPROVED":
        raise AppError("MESS_NOT_APPROVED", "Mess is not currently approved for new payments", status.HTTP_403_FORBIDDEN)
    amount_paise = int(round(float(order.total_amount) * 100))
    return order.mess_id, amount_paise, f"{order.slot} ({order.order_code})", mess


def _format_rupees(amount_paise: int) -> str:
    return str(amount_paise // 100) if amount_paise % 100 == 0 else f"{amount_paise / 100:.2f}"


def _serialize_payment(
    p: Payment,
    mess_name: Optional[str] = None,
    student_name: Optional[str] = None,
    student_mobile: Optional[str] = None,
    *,
    lean: bool = False,
) -> dict:
    meta = p.receipt_metadata or {}
    if lean:
        lean_keys = (
            "plan_name",
            "label",
            "confirmation_label",
            "start_date",
            "end_date",
            "order_code",
            "meal_date",
            "slot",
            "quantity",
        )
        meta = {k: meta[k] for k in lean_keys if k in meta}
    return {
        "id": str(p.id),
        "mess_id": str(p.mess_id),
        "mess_name": mess_name or meta.get("mess_name") or "Mess",
        "student_id": str(p.student_id),
        "student_name": student_name or meta.get("student_name") or "Student",
        "student_mobile": student_mobile or meta.get("student_mobile"),
        "target_type": p.target_type,
        "target_id": str(p.target_id),
        "amount_paise": p.amount_paise,
        "amount_inr": round(p.amount_paise / 100, 2),
        "method": p.method,
        "status": p.status,
        "messora_txn_ref": p.messora_txn_ref,
        "utr_number": p.utr_number,
        "student_note": p.student_note,
        "owner_message": p.owner_message,
        "mess_upi_id": meta.get("mess_upi_id"),
        "mess_upi_qr_url": meta.get("mess_upi_qr_url"),
        "upi_uri": meta.get("upi_uri"),
        "gateway_provider": p.gateway_provider,
        "gateway_order_id": p.gateway_order_id,
        "gateway_payment_id": p.gateway_payment_id,
        "razorpay_order_id": p.razorpay_order_id or p.gateway_order_id,
        "razorpay_payment_id": p.razorpay_payment_id or p.gateway_payment_id,
        "razorpay_transfer_id": p.razorpay_transfer_id,
        "platform_fee_paise": p.platform_fee_paise,
        "mess_share_paise": p.mess_share_paise,
        "confirmed_by_role": p.confirmed_by_role,
        "reviewed_at": p.reviewed_at.isoformat() if p.reviewed_at else None,
        "rejection_reason": p.rejection_reason,
        "receipt_number": p.receipt_number,
        "receipt_metadata": meta,
        "verified_at": p.verified_at.isoformat() if p.verified_at else None,
        "created_at": p.created_at.isoformat(),
    }


@router.post("/payments/initiate")
async def initiate_direct_or_cash_payment(
    payload: PaymentInitiateRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Student initiates CASH or UPI_DIRECT checkout using strict server-side DB pricing."""
    mess_id, amount_paise, label, mess = await _load_and_validate_target(
        db, student_id=auth.user.id, target_type=payload.target_type, target_id=payload.target_id
    )

    if payload.payment_method == "CASH":
        if payload.target_type == "SUBSCRIPTION":
            sub = await db.scalar(select(Subscription).where(Subscription.id == payload.target_id))
            if sub:
                sub.payment_method_choice = "CASH"
                sub.payment_status = "PAYMENT_PENDING"

        existing_cash = await db.scalar(
            select(Payment).where(
                Payment.target_type == payload.target_type,
                Payment.target_id == payload.target_id,
                Payment.student_id == auth.user.id,
                Payment.method == "CASH",
                Payment.status == "PENDING_OWNER_APPROVAL",
            )
        )
        if existing_cash:
            await db.commit()
            return {
                "payment_id": str(existing_cash.id),
                "messora_txn_ref": existing_cash.messora_txn_ref,
                "payment_method": "CASH",
                "amount_paise": existing_cash.amount_paise,
                "amount": round(existing_cash.amount_paise / 100, 2),
                "amount_inr": round(existing_cash.amount_paise / 100, 2),
                "mess_id": str(mess.id),
                "mess_name": mess.name,
                "status": existing_cash.status,
                "message": f"Cash payment request sent to {mess.name}. Your pass will activate as soon as the owner approves it.",
                "payment": _serialize_payment(
                    existing_cash,
                    mess_name=mess.name,
                    student_name=auth.user.full_name,
                    student_mobile=auth.user.mobile_number,
                ),
            }

        txn_ref = generate_messora_txn_ref()
        owner_msg = f"{auth.user.full_name} has done the payment of ₹{_format_rupees(amount_paise)}"[:300]
        payment = Payment(
            mess_id=mess_id,
            student_id=auth.user.id,
            target_type=payload.target_type,
            target_id=payload.target_id,
            amount_paise=amount_paise,
            method="CASH",
            status="PENDING_OWNER_APPROVAL",
            messora_txn_ref=txn_ref,
            owner_message=owner_msg,
            gateway_provider="NONE",
            receipt_metadata={
                "label": label,
                "plan_name": label,
                "mess_name": mess.name,
                "student_name": auth.user.full_name,
                "student_mobile": auth.user.mobile_number,
                "messora_txn_ref": txn_ref,
            },
        )
        db.add(payment)
        await db.flush()

        cash_meta = {
            "payment_id": str(payment.id),
            "messora_txn_ref": txn_ref,
            "payment_method": "CASH",
            "student_name": auth.user.full_name,
            "amount_inr": round(amount_paise / 100, 2),
            "mess_name": mess.name,
            "owner_message": owner_msg,
            "status": "PENDING_OWNER_APPROVAL",
        }
        await notify_mess_staff_with_permission(
            db,
            mess_id=mess_id,
            permission="MANAGE_PAYMENTS",
            event_type="CASH_PAYMENT_PENDING",
            title="New Cash Payment Request",
            body=owner_msg,
            action_url="/owner/payments",
            metadata=cash_meta,
            idempotency_key=f"payment:{payment.id}:PENDING_OWNER_APPROVAL",
        )
        await send_notification(
            db,
            recipient_user_id=auth.user.id,
            mess_id=mess_id,
            event_type="PAYMENT_SUBMITTED",
            title="Cash Payment Request Sent",
            body=f"Cash request of ₹{_format_rupees(amount_paise)} sent to {mess.name} (Ref {txn_ref}). Waiting for owner approval.",
            action_url="/subscriptions" if payload.target_type == "SUBSCRIPTION" else "/my-orders",
            metadata=cash_meta,
            idempotency_key=f"payment:{payment.id}:PENDING_OWNER_APPROVAL:student",
        )
        await db.commit()
        await db.refresh(payment)
        return {
            "payment_id": str(payment.id),
            "messora_txn_ref": payment.messora_txn_ref,
            "payment_method": "CASH",
            "amount_paise": amount_paise,
            "amount": round(amount_paise / 100, 2),
            "amount_inr": round(amount_paise / 100, 2),
            "mess_id": str(mess.id),
            "mess_name": mess.name,
            "status": payment.status,
            "message": f"Cash payment request sent to {mess.name}. Your pass will activate as soon as the owner approves it.",
            "payment": _serialize_payment(
                payment,
                mess_name=mess.name,
                student_name=auth.user.full_name,
                student_mobile=auth.user.mobile_number,
            ),
        }

    if payload.payment_method == "RAZORPAY_UPI":
        settings = get_settings()
        if payload.target_type == "SUBSCRIPTION":
            sub = await db.scalar(select(Subscription).where(Subscription.id == payload.target_id))
            if sub:
                sub.payment_method_choice = "RAZORPAY_UPI"
                sub.payment_status = "PAYMENT_PENDING"

        stale_orders = (
            await db.scalars(
                select(Payment).where(
                    Payment.target_type == payload.target_type,
                    Payment.target_id == payload.target_id,
                    Payment.student_id == auth.user.id,
                    Payment.method == "RAZORPAY_UPI",
                    Payment.status == "PENDING_ORDER",
                )
            )
        ).all()
        for s_row in stale_orders:
            s_row.status = "CANCELLED"

        txn_ref = generate_messora_txn_ref()
        platform_fee_paise, mess_share_paise = compute_split_paise(
            amount_paise, settings.PLATFORM_COMMISSION_PERCENT
        )
        route_eligible = bool(
            settings.RAZORPAY_ROUTE_ENABLED
            and mess.payout_mode == "ROUTE_LINKED"
            and mess.razorpay_account_id
            and mess.payout_status == "VERIFIED"
        )
        order_payload: dict = {
            "amount": amount_paise,
            "currency": "INR",
            "receipt": txn_ref,
        }
        if route_eligible and mess.razorpay_account_id:
            order_payload["transfers"] = [
                {
                    "account": mess.razorpay_account_id.strip(),
                    "amount": mess_share_paise,
                    "currency": "INR",
                    "on_hold": 0,
                }
            ]

        razorpay_transfer_id: Optional[str] = None
        if settings.PAYMENT_PROVIDER.lower() == "razorpay":
            try:
                rzp_order = await run_in_threadpool(
                    create_razorpay_order_sdk,
                    settings.RAZORPAY_KEY_ID,
                    settings.RAZORPAY_KEY_SECRET,
                    order_payload,
                )
            except Exception as exc:
                raise AppError(
                    "RAZORPAY_ORDER_FAILED",
                    "Could not create Razorpay order",
                    status.HTTP_502_BAD_GATEWAY,
                ) from exc
            razorpay_order_id = str(rzp_order["id"])
            transfers = rzp_order.get("transfers") or []
            if transfers and isinstance(transfers, list) and isinstance(transfers[0], dict):
                razorpay_transfer_id = transfers[0].get("id")
        else:
            razorpay_order_id = f"order_msr_{secrets.token_hex(8)}"

        payment = Payment(
            mess_id=mess_id,
            student_id=auth.user.id,
            target_type=payload.target_type,
            target_id=payload.target_id,
            amount_paise=amount_paise,
            method="RAZORPAY_UPI",
            status="PENDING_ORDER",
            messora_txn_ref=txn_ref,
            gateway_provider="RAZORPAY",
            gateway_order_id=razorpay_order_id,
            razorpay_order_id=razorpay_order_id,
            razorpay_transfer_id=razorpay_transfer_id,
            platform_fee_paise=platform_fee_paise,
            mess_share_paise=mess_share_paise,
            receipt_metadata={
                "label": label,
                "plan_name": label,
                "mess_name": mess.name,
                "messora_txn_ref": txn_ref,
                "razorpay_order_id": razorpay_order_id,
                "platform_fee_paise": platform_fee_paise,
                "mess_share_paise": mess_share_paise,
                "route_transfer_attached": route_eligible,
                "student_name": auth.user.full_name,
                "student_mobile": auth.user.mobile_number,
            },
        )
        db.add(payment)
        await db.commit()
        await db.refresh(payment)

        return {
            "payment_id": str(payment.id),
            "messora_txn_ref": txn_ref,
            "payment_method": "RAZORPAY_UPI",
            "razorpay_order_id": razorpay_order_id,
            "razorpay_key_id": settings.RAZORPAY_KEY_ID,
            "amount_paise": amount_paise,
            "amount": round(amount_paise / 100, 2),
            "amount_inr": round(amount_paise / 100, 2),
            "currency": "INR",
            "mess_id": str(mess.id),
            "mess_name": mess.name,
            "provider_mode": settings.PAYMENT_PROVIDER.lower(),
            "platform_fee_paise": platform_fee_paise,
            "mess_share_paise": mess_share_paise,
            "route_transfer_attached": route_eligible,
            "status": payment.status,
            "prefill": {
                "name": auth.user.full_name,
                "email": auth.user.email or "",
                "contact": auth.user.mobile_number or "",
            },
            "payment": _serialize_payment(
                payment,
                mess_name=mess.name,
                student_name=auth.user.full_name,
                student_mobile=auth.user.mobile_number,
            ),
        }

    # UPI_DIRECT (Owner-Uploaded QR + Mandatory Transaction ID & Optional Note)
    has_upi_id = bool(mess.upi_id and mess.upi_id.strip())
    has_qr = bool(mess.upi_qr_url and mess.upi_qr_url.strip())
    if not has_upi_id and not has_qr:
        raise AppError(
            "MESS_UPI_NOT_CONFIGURED",
            f"{mess.name} has not uploaded a UPI QR or configured a UPI ID yet. Please choose Cash payment instead.",
            status.HTTP_400_BAD_REQUEST,
        )

    if payload.target_type == "SUBSCRIPTION":
        sub = await db.scalar(select(Subscription).where(Subscription.id == payload.target_id))
        if sub:
            sub.payment_method_choice = "UPI_DIRECT"
            sub.payment_status = "PAYMENT_PENDING"

    stale_drafts = (
        await db.scalars(
            select(Payment).where(
                Payment.target_type == payload.target_type,
                Payment.target_id == payload.target_id,
                Payment.student_id == auth.user.id,
                Payment.method == "UPI_DIRECT",
                Payment.status == "PENDING_UPI_SUBMISSION",
            )
        )
    ).all()
    for d in stale_drafts:
        d.status = "CANCELLED"

    txn_ref = generate_messora_txn_ref()
    display_name = (mess.upi_display_name or mess.name).strip()
    clean_upi_id = mess.upi_id.strip() if has_upi_id and mess.upi_id else None
    clean_qr_url = mess.upi_qr_url.strip() if has_qr and mess.upi_qr_url else None
    upi_uri = (
        build_upi_uri(
            upi_id=clean_upi_id,
            mess_name=display_name,
            amount_paise=amount_paise,
            messora_txn_ref=txn_ref,
        )
        if clean_upi_id
        else None
    )
    payment = Payment(
        mess_id=mess_id,
        student_id=auth.user.id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        amount_paise=amount_paise,
        method="UPI_DIRECT",
        status="PENDING_UPI_SUBMISSION",
        messora_txn_ref=txn_ref,
        gateway_provider="NONE",
        receipt_metadata={
            "label": label,
            "plan_name": label,
            "mess_name": mess.name,
            "mess_upi_id": clean_upi_id,
            "mess_upi_qr_url": clean_qr_url,
            "upi_display_name": display_name,
            "upi_uri": upi_uri,
            "messora_txn_ref": txn_ref,
            "student_name": auth.user.full_name,
            "student_mobile": auth.user.mobile_number,
        },
    )
    db.add(payment)
    await db.commit()
    await db.refresh(payment)

    return {
        "payment_id": str(payment.id),
        "messora_txn_ref": payment.messora_txn_ref,
        "payment_method": "UPI_DIRECT",
        "amount_paise": amount_paise,
        "amount": round(amount_paise / 100, 2),
        "amount_inr": round(amount_paise / 100, 2),
        "mess_id": str(mess.id),
        "mess_name": display_name,
        "upi_qr_url": clean_qr_url,
        "upi_id": clean_upi_id,
        "mess_upi_id": clean_upi_id,
        "upi_uri": upi_uri,
        "status": payment.status,
        "payment": _serialize_payment(
            payment,
            mess_name=mess.name,
            student_name=auth.user.full_name,
            student_mobile=auth.user.mobile_number,
        ),
    }


@router.post("/payments/{payment_id}/submit-utr")
async def submit_upi_utr(
    payment_id: UUID,
    payload: SubmitUtrRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if not payment:
        raise AppError("PAYMENT_NOT_FOUND", "Payment request not found", status.HTTP_404_NOT_FOUND)
    if payment.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Access denied for another student's payment", status.HTTP_403_FORBIDDEN)
    if payment.method != "UPI_DIRECT":
        raise AppError("INVALID_PAYMENT_METHOD", "Transaction ID submission applies only to UPI payments", status.HTTP_400_BAD_REQUEST)
    if payment.status not in {"PENDING_UPI_SUBMISSION", "REJECTED"}:
        raise AppError(
            "PAYMENT_ALREADY_SUBMITTED",
            f"Transaction ID cannot be submitted while payment status is {payment.status}",
            status.HTTP_409_CONFLICT,
        )

    mess = await db.scalar(select(Mess).where(Mess.id == payment.mess_id))
    if not mess or mess.status != "APPROVED":
        raise AppError("MESS_NOT_APPROVED", "Mess is not currently approved for new payments", status.HTTP_403_FORBIDDEN)

    utr = re.sub(r"\s+", "", payload.utr_number or "").upper()
    if not utr or len(utr) < 6:
        raise AppError(
            "TRANSACTION_ID_REQUIRED",
            "Please enter the Transaction ID before clicking Done",
            status.HTTP_400_BAD_REQUEST,
        )
    if not re.fullmatch(r"[A-Z0-9._\-]{6,64}", utr):
        raise AppError(
            "INVALID_UTR_FORMAT",
            "Transaction ID must contain valid letters or digits (6–64 characters).",
            status.HTTP_400_BAD_REQUEST,
        )

    duplicate_id = await db.scalar(
        select(Payment.id).where(
            Payment.id != payment.id,
            Payment.utr_number == utr,
            Payment.status.in_(("PENDING_OWNER_APPROVAL", "APPROVED", "VERIFIED")),
        )
    )
    if duplicate_id:
        raise AppError(
            "DUPLICATE_UTR",
            "This UTR / Transaction ID has already been submitted on Messora.",
            status.HTTP_409_CONFLICT,
        )

    clean_note = payload.note.strip()[:300] if payload.note and payload.note.strip() else None
    owner_msg = f"{auth.user.full_name} has done the payment of ₹{_format_rupees(payment.amount_paise)}"[:300]

    payment.utr_number = utr
    payment.student_note = clean_note
    payment.owner_message = owner_msg
    payment.status = "PENDING_OWNER_APPROVAL"
    payment.rejection_reason = None
    payment.receipt_metadata = {
        **(payment.receipt_metadata or {}),
        "utr_number": utr,
        "student_note": clean_note,
        "owner_message": owner_msg,
    }

    upi_meta: dict = {
        "payment_id": str(payment.id),
        "messora_txn_ref": payment.messora_txn_ref,
        "payment_method": "UPI_DIRECT",
        "utr_number": utr,
        "student_name": auth.user.full_name,
        "amount_inr": round(payment.amount_paise / 100, 2),
        "mess_name": mess.name,
        "owner_message": owner_msg,
        "status": "PENDING_OWNER_APPROVAL",
    }
    if clean_note:
        upi_meta["student_note"] = clean_note

    await notify_mess_staff_with_permission(
        db,
        mess_id=payment.mess_id,
        permission="MANAGE_PAYMENTS",
        event_type="UPI_UTR_SUBMITTED",
        title="New UPI Payment Submitted",
        body=owner_msg,
        action_url="/owner/payments",
        metadata=upi_meta,
        idempotency_key=f"payment:{payment.id}:PENDING_OWNER_APPROVAL:{utr}",
    )
    await send_notification(
        db,
        recipient_user_id=auth.user.id,
        mess_id=payment.mess_id,
        event_type="PAYMENT_SUBMITTED",
        title="UPI Reference Submitted",
        body=f"Transaction ID {utr} for ₹{_format_rupees(payment.amount_paise)} at {mess.name} sent for owner verification.",
        action_url="/subscriptions" if payment.target_type == "SUBSCRIPTION" else "/my-orders",
        metadata=upi_meta,
        idempotency_key=f"payment:{payment.id}:PENDING_OWNER_APPROVAL:{utr}:student",
    )
    await db.commit()
    await db.refresh(payment)

    return {
        "submitted": True,
        "payment_id": str(payment.id),
        "utr_number": utr,
        "student_note": clean_note,
        "owner_message": owner_msg,
        "status": payment.status,
        "message": "Payment reference submitted! Waiting for Mess Owner to verify and activate your pass.",
        "payment": _serialize_payment(
            payment,
            mess_name=mess.name,
            student_name=auth.user.full_name,
            student_mobile=auth.user.mobile_number,
        ),
    }


@router.post("/payments/razorpay/verify")
async def verify_razorpay_checkout_payment(
    payload: OnlinePaymentVerifyRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payment = await db.scalar(
        select(Payment)
        .where(
            or_(
                Payment.razorpay_order_id == payload.razorpay_order_id,
                Payment.gateway_order_id == payload.razorpay_order_id,
            )
        )
        .with_for_update()
    )
    if not payment:
        raise AppError("PAYMENT_NOT_FOUND", "Payment order not found", status.HTTP_404_NOT_FOUND)
    if payment.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Access denied for another student's payment", status.HTTP_403_FORBIDDEN)

    if not verify_razorpay_signature(
        payload.razorpay_order_id, payload.razorpay_payment_id, payload.razorpay_signature
    ):
        if payment.status not in {"APPROVED", "VERIFIED"}:
            payment.status = "FAILED"
            await db.commit()
        raise AppError(
            "INVALID_PAYMENT_SIGNATURE",
            "Razorpay HMAC signature verification failed",
            status.HTTP_400_BAD_REQUEST,
        )

    if payment.status in {"APPROVED", "VERIFIED"}:
        return {
            "verified": True,
            "already_verified": True,
            "status": payment.status,
            "receipt_number": payment.receipt_number,
            "generated_pass_ids": [],
            "payment": _serialize_payment(payment),
        }

    payment.razorpay_order_id = payment.razorpay_order_id or payload.razorpay_order_id
    payment.razorpay_payment_id = payload.razorpay_payment_id
    payment.gateway_payment_id = payload.razorpay_payment_id
    payment.gateway_signature = payload.razorpay_signature

    result = await finalize_verified_payment(db, payment=payment, final_status="APPROVED")
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=payment.mess_id,
        action="RAZORPAY_PAYMENT_VERIFIED",
        entity_type="PAYMENT",
        entity_id=str(payment.id),
        summary=f"Verified Razorpay payment {payload.razorpay_payment_id} (Receipt {payment.receipt_number})",
    )
    await db.commit()
    await db.refresh(payment)
    return {"verified": True, "status": payment.status, **result, "payment": _serialize_payment(payment)}


@router.post("/payments/razorpay/webhook")
async def razorpay_authoritative_webhook(
    request: Request,
    x_razorpay_signature: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    body = await request.body()
    if not x_razorpay_signature or not verify_razorpay_webhook_signature(body, x_razorpay_signature):
        raise AppError(
            "INVALID_WEBHOOK_SIGNATURE",
            "Invalid Razorpay webhook signature",
            status.HTTP_400_BAD_REQUEST,
        )

    try:
        data = json.loads(body.decode("utf-8"))
    except Exception as exc:
        raise AppError("INVALID_WEBHOOK_PAYLOAD", "Malformed webhook JSON payload", status.HTTP_400_BAD_REQUEST) from exc

    event = str(data.get("event") or "")
    entity = (data.get("payload") or {}).get("payment", {}).get("entity", {})
    order_id = entity.get("order_id")
    payment_id = entity.get("id")

    if event == "payment.captured":
        if not order_id or not payment_id:
            raise AppError("INVALID_WEBHOOK_PAYLOAD", "Missing order_id or payment id", status.HTTP_400_BAD_REQUEST)
        payment = await db.scalar(
            select(Payment)
            .where(or_(Payment.razorpay_order_id == order_id, Payment.gateway_order_id == order_id))
            .with_for_update()
        )
        if not payment:
            return {"ignored": True, "reason": "unknown_order"}
        if payment.status in {"APPROVED", "VERIFIED"}:
            return {
                "ok": True,
                "idempotent": True,
                "status": payment.status,
                "receipt_number": payment.receipt_number,
            }
        payment.razorpay_order_id = payment.razorpay_order_id or order_id
        payment.razorpay_payment_id = payment_id
        payment.gateway_payment_id = payment_id
        res = await finalize_verified_payment(db, payment=payment, final_status="APPROVED")
        await db.commit()
        return {"ok": True, "status": payment.status, **res}

    if event == "payment.failed":
        if not order_id:
            return {"ignored": True, "event": event}
        payment = await db.scalar(
            select(Payment)
            .where(or_(Payment.razorpay_order_id == order_id, Payment.gateway_order_id == order_id))
            .with_for_update()
        )
        if payment and payment.status not in {"APPROVED", "VERIFIED"}:
            payment.status = "FAILED"
            if payment_id:
                payment.razorpay_payment_id = payment_id
                payment.gateway_payment_id = payment_id
            err_desc = entity.get("error_description") or entity.get("error_reason") or "Payment failed at gateway"
            payment.rejection_reason = str(err_desc)[:255]
            await db.commit()
        return {"ok": True, "status": "FAILED"}

    return {"ignored": True, "event": event}


@router.post("/payments/online/initiate")
async def initiate_online_payment(
    payload: OnlinePaymentInitiateRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = get_settings()
    mess_id, amount_paise, label, _mess = await _load_and_validate_target(
        db, student_id=auth.user.id, target_type=payload.target_type, target_id=payload.target_id
    )
    if payload.target_type == "SUBSCRIPTION":
        sub = await db.scalar(select(Subscription).where(Subscription.id == payload.target_id))
        if sub:
            sub.payment_method_choice = "ONLINE"

    gateway_order_id = f"order_msr_{secrets.token_hex(8)}"
    if settings.RAZORPAY_MODE == "live":
        import httpx

        async with httpx.AsyncClient(timeout=15) as hc:
            res = await hc.post(
                "https://api.razorpay.com/v1/orders",
                auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                json={
                    "amount": amount_paise,
                    "currency": "INR",
                    "receipt": f"{payload.target_type[:3]}_{str(payload.target_id)[:12]}",
                },
            )
            if res.status_code >= 400:
                raise AppError("RAZORPAY_ORDER_FAILED", "Could not create Razorpay order", status.HTTP_502_BAD_GATEWAY)
            gateway_order_id = res.json()["id"]

    payment = Payment(
        mess_id=mess_id,
        student_id=auth.user.id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        amount_paise=amount_paise,
        method="ONLINE",
        status="INITIATED",
        gateway_provider="RAZORPAY",
        gateway_order_id=gateway_order_id,
        receipt_metadata={"label": label},
    )
    db.add(payment)
    await db.commit()
    await db.refresh(payment)

    return {
        "payment_id": str(payment.id),
        "razorpay_order_id": gateway_order_id,
        "amount_paise": amount_paise,
        "currency": "INR",
        "key_id": settings.RAZORPAY_KEY_ID,
        "mode": settings.RAZORPAY_MODE,
    }


@router.post("/payments/online/mock-gateway-callback")
async def mock_gateway_callback(
    payload: dict,
    auth: AuthContext = Depends(require_roles("STUDENT")),
) -> dict:
    """Dev/Test-only Razorpay Checkout simulator returning a real HMAC-signed payload for /online/verify."""
    settings = get_settings()
    if settings.RAZORPAY_MODE != "mock" or not settings.is_development:
        raise AppError("FORBIDDEN", "Mock gateway disabled outside mock dev mode", status.HTTP_403_FORBIDDEN)
    order_id = str(payload.get("razorpay_order_id", "")).strip()
    if not order_id:
        raise AppError("MISSING_ORDER_ID", "razorpay_order_id is required")
    import hashlib
    import hmac

    payment_id = f"pay_mock_{secrets.token_hex(6)}"
    sig = hmac.new(
        settings.RAZORPAY_KEY_SECRET.encode("utf-8"),
        f"{order_id}|{payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return {
        "razorpay_order_id": order_id,
        "razorpay_payment_id": payment_id,
        "razorpay_signature": sig,
    }


@router.post("/payments/online/verify")
async def verify_online_payment(
    payload: OnlinePaymentVerifyRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payment = await db.scalar(
        select(Payment)
        .where(Payment.gateway_order_id == payload.razorpay_order_id)
        .with_for_update()
    )
    if not payment:
        raise AppError("PAYMENT_NOT_FOUND", "Payment order not found", status.HTTP_404_NOT_FOUND)
    if payment.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Access denied for another student's payment", status.HTTP_403_FORBIDDEN)

    if not verify_razorpay_signature(
        payload.razorpay_order_id, payload.razorpay_payment_id, payload.razorpay_signature
    ):
        payment.status = "FAILED"
        await db.commit()
        raise AppError("INVALID_PAYMENT_SIGNATURE", "Payment signature verification failed", status.HTTP_400_BAD_REQUEST)

    # Idempotency check if same gateway_payment_id already verified
    if payment.status == "VERIFIED" and payment.gateway_payment_id == payload.razorpay_payment_id:
        return {"verified": True, "already_verified": True, "payment": _serialize_payment(payment)}

    payment.gateway_payment_id = payload.razorpay_payment_id
    payment.gateway_signature = payload.razorpay_signature

    result = await finalize_verified_payment(db, payment=payment)
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=payment.mess_id,
        action="ONLINE_PAYMENT_VERIFIED",
        entity_type="PAYMENT",
        entity_id=str(payment.id),
        summary=f"Verified online Razorpay payment {payment.gateway_payment_id} (Receipt {payment.receipt_number})",
    )
    await db.commit()
    await db.refresh(payment)
    return {"verified": True, **result, "payment": _serialize_payment(payment)}


@router.post("/payments/webhooks/razorpay")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: Optional[str] = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    body = await request.body()
    if not x_razorpay_signature or not verify_razorpay_webhook_signature(body, x_razorpay_signature):
        raise AppError("INVALID_WEBHOOK_SIGNATURE", "Invalid Razorpay webhook signature", status.HTTP_400_BAD_REQUEST)

    data = json.loads(body.decode("utf-8"))
    event = data.get("event")
    if event != "payment.captured":
        return {"ignored": True, "event": event}

    entity = data.get("payload", {}).get("payment", {}).get("entity", {})
    order_id = entity.get("order_id")
    payment_id = entity.get("id")
    if not order_id or not payment_id:
        raise AppError("INVALID_WEBHOOK_PAYLOAD", "Missing order_id or payment id", status.HTTP_400_BAD_REQUEST)

    payment = await db.scalar(
        select(Payment).where(Payment.gateway_order_id == order_id).with_for_update()
    )
    if not payment:
        return {"ignored": True, "reason": "unknown_order"}

    if payment.status == "VERIFIED":
        return {"ok": True, "idempotent": True, "receipt_number": payment.receipt_number}

    payment.gateway_payment_id = payment_id
    res = await finalize_verified_payment(db, payment=payment)
    await db.commit()
    return {"ok": True, **res}


@router.post("/payments/cash/select", status_code=status.HTTP_201_CREATED)
async def select_cash_payment(
    payload: CashPaymentSelectRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mess_id, amount_paise, label, _mess = await _load_and_validate_target(
        db, student_id=auth.user.id, target_type=payload.target_type, target_id=payload.target_id
    )
    if payload.target_type == "SUBSCRIPTION":
        sub = await db.scalar(select(Subscription).where(Subscription.id == payload.target_id))
        if sub:
            sub.payment_method_choice = "CASH"

    # Reuse existing INITIATED CASH payment if present
    existing = await db.scalar(
        select(Payment).where(
            Payment.target_type == payload.target_type,
            Payment.target_id == payload.target_id,
            Payment.method == "CASH",
            Payment.status == "INITIATED",
        )
    )
    if existing:
        await db.commit()
        return {"payment": _serialize_payment(existing), "awaiting_cash_confirmation": True}

    payment = Payment(
        mess_id=mess_id,
        student_id=auth.user.id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        amount_paise=amount_paise,
        method="CASH",
        status="INITIATED",
        gateway_provider="NONE",
        receipt_metadata={"label": label},
    )
    db.add(payment)
    await db.flush()

    await notify_mess_staff_with_permission(
        db,
        mess_id=mess_id,
        permission="MANAGE_PAYMENTS",
        event_type="CASH_PAYMENT_PENDING",
        title="Cash Payment Selected",
        body=f"{auth.user.full_name} opted to pay ₹{amount_paise // 100} cash ({label}). Confirm once received.",
        action_url="/owner/payments",
        metadata={"payment_id": str(payment.id)},
    )
    await db.commit()
    await db.refresh(payment)
    return {"payment": _serialize_payment(payment), "awaiting_cash_confirmation": True}


@router.post("/owner/payments/{payment_id}/confirm-cash")
async def confirm_cash_payment(
    payment_id: UUID,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_PAYMENTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if not payment:
        raise AppError("PAYMENT_NOT_FOUND", "Payment record not found", status.HTTP_404_NOT_FOUND)
    if payment.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's payment", status.HTTP_403_FORBIDDEN)
    if payment.method != "CASH":
        raise AppError("INVALID_METHOD", "Only CASH payments can be confirmed manually", status.HTTP_400_BAD_REQUEST)

    result = await finalize_verified_payment(db, payment=payment, confirmer=auth.user)
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="CASH_PAYMENT_CONFIRMED",
        entity_type="PAYMENT",
        entity_id=str(payment.id),
        summary=f"Confirmed cash payment ₹{payment.amount_paise // 100} (Receipt {payment.receipt_number})",
    )
    await db.commit()
    await db.refresh(payment)
    return {"confirmed": True, **result, "payment": _serialize_payment(payment)}


@router.get("/owner/payments/pending")
async def list_owner_pending_payments(
    response: Response,
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(require_mess_permission("MANAGE_PAYMENTS")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    effective_limit = min(limit, 50)
    rows = (
        await db.scalars(
            select(Payment)
            .where(
                Payment.mess_id == auth.mess_id,
                or_(
                    Payment.status == "PENDING_OWNER_APPROVAL",
                    and_(Payment.method == "CASH", Payment.status == "INITIATED"),
                ),
            )
            .order_by(desc(Payment.created_at))
            .limit(effective_limit)
            .offset(offset)
        )
    ).all()
    stu_ids = {p.student_id for p in rows}
    stu_map: dict[UUID, tuple[str, Optional[str]]] = {}
    if stu_ids:
        res = (await db.execute(select(User.id, User.full_name, User.mobile_number).where(User.id.in_(stu_ids)))).all()
        stu_map = {r[0]: (r[1], r[2]) for r in res}
    response.headers["X-Limit"] = str(effective_limit)
    response.headers["X-Offset"] = str(offset)
    return [
        _serialize_payment(
            p,
            mess_name=auth.mess.name,
            student_name=stu_map.get(p.student_id, ("Student", None))[0],
            student_mobile=stu_map.get(p.student_id, ("Student", None))[1],
            lean=True,
        )
        for p in rows
    ]


@router.post("/owner/payments/{payment_id}/approve")
async def approve_owner_payment(
    payment_id: UUID,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_PAYMENTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if not payment:
        raise AppError("PAYMENT_NOT_FOUND", "Payment record not found", status.HTTP_404_NOT_FOUND)
    if payment.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's payment", status.HTTP_403_FORBIDDEN)
    if payment.status == "PENDING_UPI_SUBMISSION":
        raise AppError("UTR_NOT_SUBMITTED", "Student has not submitted a UPI UTR reference yet", status.HTTP_400_BAD_REQUEST)
    if payment.status != "PENDING_OWNER_APPROVAL" and not (payment.method == "CASH" and payment.status == "INITIATED"):
        raise AppError(
            "PAYMENT_ALREADY_PROCESSED",
            f"Payment is already {payment.status} and cannot be approved again.",
            status.HTTP_409_CONFLICT,
        )

    result = await finalize_verified_payment(db, payment=payment, confirmer=auth.user, final_status="APPROVED")
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="OWNER_PAYMENT_APPROVED",
        entity_type="PAYMENT",
        entity_id=str(payment.id),
        summary=f"Approved {payment.method} payment ₹{payment.amount_paise // 100} (Ref {payment.messora_txn_ref or payment.receipt_number})",
    )
    await db.commit()
    await db.refresh(payment)
    return {"approved": True, **result, "payment": _serialize_payment(payment, mess_name=auth.mess.name)}


class BulkPaymentApproveRequest(BaseModel):
    payment_ids: list[UUID] = Field(..., min_length=1, max_length=50)


@router.post("/owner/payments/bulk-approve")
async def bulk_approve_owner_payments(
    payload: BulkPaymentApproveRequest,
    auth: AuthContext = Depends(require_mess_permission("MANAGE_PAYMENTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    require_pro(auth.mess, "bulk_payment_approval")
    approved_ids: list[str] = []
    skipped_ids: list[str] = []

    for pid in payload.payment_ids:
        payment = await db.scalar(
            select(Payment)
            .where(Payment.id == pid, Payment.mess_id == auth.mess_id)
            .with_for_update()
        )
        if not payment:
            skipped_ids.append(str(pid))
            continue
        eligible = payment.status == "PENDING_OWNER_APPROVAL" or (
            payment.method == "CASH" and payment.status == "INITIATED"
        )
        if not eligible:
            skipped_ids.append(str(pid))
            continue
        await finalize_verified_payment(db, payment=payment, confirmer=auth.user, final_status="APPROVED")
        approved_ids.append(str(payment.id))

    if approved_ids:
        await record_audit_log(
            db,
            actor=auth.user,
            mess_id=auth.mess_id,
            action="OWNER_PAYMENTS_BULK_APPROVED",
            entity_type="PAYMENT",
            summary=f"Bulk-approved {len(approved_ids)} pending payments",
            after_data={"approved_ids": approved_ids, "skipped_ids": skipped_ids},
        )
    await db.commit()
    return {
        "approved_count": len(approved_ids),
        "skipped_count": len(skipped_ids),
        "approved_ids": approved_ids,
        "skipped_ids": skipped_ids,
    }


@router.post("/owner/payments/send-reminders")
async def send_owner_payment_reminders(
    auth: AuthContext = Depends(require_mess_permission("MANAGE_PAYMENTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    require_pro(auth.mess, "payment_reminders")
    pending_subs = (
        await db.scalars(
            select(Subscription).where(
                Subscription.mess_id == auth.mess_id,
                Subscription.request_status == "APPROVED",
                Subscription.payment_status == "PAYMENT_PENDING",
            )
        )
    ).all()
    reminded_users: set[UUID] = set()
    for sub in pending_subs:
        reminded_users.add(sub.student_id)
        await send_notification(
            db,
            recipient_user_id=sub.student_id,
            mess_id=auth.mess_id,
            event_type="PAYMENT_REMINDER",
            title="Payment Reminder",
            body=f"Complete your pending payment of ₹{sub.amount_paise // 100} at {auth.mess.name} to activate your subscription pass.",
            action_url="/subscriptions",
            metadata={"subscription_id": str(sub.id)},
        )
    await db.commit()
    return {"reminded_count": len(reminded_users)}


@router.post("/owner/payments/{payment_id}/deny")
async def deny_owner_payment(
    payment_id: UUID,
    payload: Optional[OwnerPaymentDenyRequest] = Body(default=None),
    auth: AuthContext = Depends(require_mess_permission("MANAGE_PAYMENTS")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if not payment:
        raise AppError("PAYMENT_NOT_FOUND", "Payment record not found", status.HTTP_404_NOT_FOUND)
    if payment.mess_id != auth.mess_id:
        raise AppError("TENANT_ISOLATION_VIOLATION", "Access denied for another mess's payment", status.HTTP_403_FORBIDDEN)
    if payment.status not in {"PENDING_OWNER_APPROVAL", "INITIATED"}:
        raise AppError(
            "PAYMENT_ALREADY_PROCESSED",
            f"Payment is already {payment.status} and cannot be denied.",
            status.HTTP_409_CONFLICT,
        )

    reason = (payload.reason.strip() if payload and payload.reason else "") or "Payment could not be verified by mess"
    payment.status = "REJECTED"
    payment.reviewed_by_user_id = auth.user.id
    payment.reviewed_at = datetime.now(timezone.utc)
    payment.rejection_reason = reason[:255]

    action_url = "/subscriptions" if payment.target_type == "SUBSCRIPTION" else "/my-orders"
    reject_meta = {
        "payment_id": str(payment.id),
        "messora_txn_ref": payment.messora_txn_ref,
        "payment_method": payment.method,
        "utr_number": payment.utr_number,
        "amount_inr": round(payment.amount_paise / 100, 2),
        "mess_name": auth.mess.name,
        "rejection_reason": reason,
        "status": "REJECTED",
    }
    await send_notification(
        db,
        recipient_user_id=payment.student_id,
        mess_id=payment.mess_id,
        event_type="PAYMENT_REJECTED",
        title="Payment Verification Declined",
        body=f"{auth.mess.name} declined your ₹{_format_rupees(payment.amount_paise)} {payment.method.replace('_', ' ')} payment: {reason}",
        action_url=action_url,
        metadata=reject_meta,
        idempotency_key=f"payment:{payment.id}:REJECTED:{payment.utr_number or 'CASH'}:{reason[:40]}",
    )
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="OWNER_PAYMENT_DENIED",
        entity_type="PAYMENT",
        entity_id=str(payment.id),
        summary=f"Denied {payment.method} payment ₹{payment.amount_paise // 100}: {reason}",
    )
    await db.commit()
    await db.refresh(payment)
    return {"denied": True, "payment": _serialize_payment(payment, mess_name=auth.mess.name)}


@router.get("/student/payments")
async def list_student_payments(
    response: Response,
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    effective_limit = min(limit, 50)
    rows = (
        await db.scalars(
            select(Payment)
            .where(Payment.student_id == auth.user.id)
            .order_by(desc(Payment.created_at))
            .limit(effective_limit)
            .offset(offset)
        )
    ).all()
    mess_ids = {p.mess_id for p in rows}
    mess_map = {}
    if mess_ids:
        res = (await db.execute(select(Mess.id, Mess.name).where(Mess.id.in_(mess_ids)))).all()
        mess_map = {r[0]: r[1] for r in res}
    response.headers["X-Limit"] = str(effective_limit)
    response.headers["X-Offset"] = str(offset)
    return [_serialize_payment(p, mess_name=mess_map.get(p.mess_id), lean=True) for p in rows]


@router.get("/owner/payments")
async def list_owner_payments(
    response: Response,
    status_filter: Optional[str] = None,
    method: Optional[str] = None,
    limit: int = Query(default=20, ge=1),
    offset: int = Query(default=0, ge=0),
    auth: AuthContext = Depends(require_mess_permission("MANAGE_PAYMENTS")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    effective_limit = min(limit, 50)
    stmt = select(Payment).where(Payment.mess_id == auth.mess_id)
    if status_filter and status_filter != "ALL":
        stmt = stmt.where(Payment.status == status_filter.upper())
    if method and method != "ALL":
        stmt = stmt.where(Payment.method == method.upper())
    rows = (
        await db.scalars(stmt.order_by(desc(Payment.created_at)).limit(effective_limit).offset(offset))
    ).all()
    stu_ids = {p.student_id for p in rows}
    stu_map: dict[UUID, tuple[str, Optional[str]]] = {}
    if stu_ids:
        res = (await db.execute(select(User.id, User.full_name, User.mobile_number).where(User.id.in_(stu_ids)))).all()
        stu_map = {r[0]: (r[1], r[2]) for r in res}
    response.headers["X-Limit"] = str(effective_limit)
    response.headers["X-Offset"] = str(offset)
    return [
        _serialize_payment(
            p,
            mess_name=auth.mess.name,
            student_name=stu_map.get(p.student_id, ("Student", None))[0],
            student_mobile=stu_map.get(p.student_id, ("Student", None))[1],
            lean=True,
        )
        for p in rows
    ]


@router.get("/payments/{payment_id}")
async def get_payment_status(
    payment_id: UUID,
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id))
    if not payment:
        raise AppError("PAYMENT_NOT_FOUND", "Payment not found", status.HTTP_404_NOT_FOUND)
    is_student_owner = auth.user.role == "STUDENT" and payment.student_id == auth.user.id
    is_mess_staff = (
        auth.user.role in {"MESS_OWNER", "MESS_EMPLOYEE"}
        and auth.mess_id == payment.mess_id
        and (auth.user.role == "MESS_OWNER" or "MANAGE_PAYMENTS" in auth.permissions)
    )
    if not (is_student_owner or is_mess_staff):
        raise AppError("FORBIDDEN", "Access denied for this payment", status.HTTP_403_FORBIDDEN)
    return _serialize_payment(payment)


@router.get("/payments/{payment_id}/receipt")
async def get_payment_receipt(
    payment_id: UUID,
    format: str = "json",
    auth: AuthContext = Depends(get_current_auth),
    db: AsyncSession = Depends(get_db),
) -> Response:
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id))
    if not payment:
        raise AppError("PAYMENT_NOT_FOUND", "Payment not found", status.HTTP_404_NOT_FOUND)

    is_student_owner = auth.user.role == "STUDENT" and payment.student_id == auth.user.id
    is_mess_staff = (
        auth.user.role in {"MESS_OWNER", "MESS_EMPLOYEE"}
        and auth.mess_id == payment.mess_id
        and (auth.user.role == "MESS_OWNER" or "MANAGE_PAYMENTS" in auth.permissions)
    )
    if not (is_student_owner or is_mess_staff):
        raise AppError("FORBIDDEN", "Access denied for this receipt", status.HTTP_403_FORBIDDEN)
    if payment.status not in {"VERIFIED", "APPROVED"}:
        raise AppError("RECEIPT_UNAVAILABLE", "Receipt is available only after payment verification", status.HTTP_400_BAD_REQUEST)

    data = _serialize_payment(payment)
    data["target_id"] = str(payment.target_id)
    data["mess_id"] = str(payment.mess_id)
    if format.lower() == "html":
        meta = payment.receipt_metadata or {}
        txn_ref = payment.messora_txn_ref or payment.razorpay_payment_id or str(payment.id)
        utr = payment.utr_number or "—"
        verified_str = payment.verified_at.strftime("%d %b %Y, %I:%M %p") if payment.verified_at else payment.created_at.strftime("%d %b %Y, %I:%M %p")
        note_row = f'<div class="row"><span>Student Note</span><strong>{html.escape(payment.student_note)}</strong></div>' if payment.student_note else ""
        body = f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Receipt {html.escape(payment.receipt_number or '')}</title>
<style>body{{font-family:system-ui,-apple-system,sans-serif;max-width:560px;margin:32px auto;padding:24px;border:1px solid #d1d5db;border-radius:16px;background:#ffffff;color:#111827}}
.hdr{{display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #0F3D2E;padding-bottom:12px;margin-bottom:16px}}
h1{{color:#0F3D2E;margin:0;font-size:20px}} .badge{{background:#ECFDF5;color:#0F3D2E;border:1px solid #A7F3D0;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:700}}
.row{{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-bottom:1px solid #f3f4f6;font-size:14px}}
.mono{{font-family:monospace}}</style></head>
<body><div class="hdr"><div><h1>Messora Digital Receipt</h1><div style="font-size:12px;color:#4b5563">Receipt #{html.escape(payment.receipt_number or '')}</div></div><span class="badge">{html.escape(payment.status)}</span></div>
<div class="row"><span>Mess</span><strong>{html.escape(str(meta.get('mess_name','')))}</strong></div>
<div class="row"><span>Student</span><strong>{html.escape(str(meta.get('student_name','')))}</strong></div>
<div class="row"><span>Item</span><strong>{html.escape(str(meta.get('plan_name') or meta.get('order_code') or payment.target_type))}</strong></div>
<div class="row"><span>Amount</span><strong>₹{payment.amount_paise / 100:.2f}</strong></div>
<div class="row"><span>Method</span><strong>{html.escape(payment.method)}</strong></div>
<div class="row"><span>Reference / Txn ID</span><strong class="mono">{html.escape(str(txn_ref))}</strong></div>
<div class="row"><span>UTR / UPI Ref</span><strong class="mono">{html.escape(str(utr))}</strong></div>
<div class="row"><span>Verified On</span><strong>{html.escape(verified_str)}</strong></div>
{note_row}
<p style="margin-top:16px;color:#15803D;font-weight:bold">{html.escape(str(meta.get('confirmation_label','Payment Verified')))}</p>
</body></html>"""
        return HTMLResponse(content=body)

    return Response(content=json.dumps(data), media_type="application/json")
