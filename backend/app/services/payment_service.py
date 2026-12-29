import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import quote
from uuid import UUID

from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.models import (
    IndividualMealOrder,
    Mess,
    MessStudent,
    Payment,
    Subscription,
    SubscriptionPlan,
    User,
)
from app.services.mess_helpers import now_ist, today_ist
from app.services.notifications import send_notification
from app.services.pass_engine import create_passes_for_individual_order


def verify_razorpay_signature(order_id: str, payment_id: str, signature: str) -> bool:
    settings = get_settings()
    msg = f"{order_id}|{payment_id}".encode("utf-8")
    expected = hmac.new(settings.RAZORPAY_KEY_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def verify_razorpay_webhook_signature(body_bytes: bytes, signature_header: str) -> bool:
    settings = get_settings()
    expected = hmac.new(settings.RAZORPAY_WEBHOOK_SECRET.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def compute_split_paise(amount_paise: int, commission_percent: float) -> tuple[int, int]:
    pct = max(0.0, min(100.0, float(commission_percent)))
    platform_fee = int(round(amount_paise * (pct / 100.0)))
    mess_share = max(0, amount_paise - platform_fee)
    return platform_fee, mess_share


def create_razorpay_order_sdk(key_id: str, key_secret: str, order_payload: dict) -> dict:
    import razorpay

    client = razorpay.Client(auth=(key_id, key_secret))
    return client.order.create(data=order_payload)


def generate_receipt_number() -> str:
    year = now_ist().year
    token = secrets.token_hex(4).upper()
    return f"MSR-{year}-{token}"


def generate_messora_txn_ref() -> str:
    date_part = now_ist().strftime("%Y%m%d")
    token = secrets.token_hex(3).upper()
    return f"MSR-{date_part}-{token}"


UPI_VPA_RE = re.compile(r"^[A-Za-z0-9.\-_]{2,64}@[A-Za-z0-9]{2,32}$")


def validate_upi_id(raw_upi: Optional[str]) -> Optional[str]:
    if raw_upi is None:
        return None
    cleaned = raw_upi.strip()
    if not cleaned:
        return None
    if not UPI_VPA_RE.fullmatch(cleaned):
        raise AppError(
            "INVALID_UPI_ID",
            "Enter a valid UPI ID (e.g., saimess@okicici or 9823111001@ybl).",
            status.HTTP_400_BAD_REQUEST,
        )
    return cleaned


def build_upi_uri(*, upi_id: str, mess_name: str, amount_paise: int, messora_txn_ref: str) -> str:
    amount_str = f"{amount_paise / 100:.2f}"
    return (
        f"upi://pay?pa={quote(upi_id.strip(), safe='@._-')}"
        f"&pn={quote(mess_name.strip())}"
        f"&am={amount_str}"
        f"&cu=INR"
        f"&tn={quote(messora_txn_ref)}"
        f"&tr={quote(messora_txn_ref)}"
    )


async def ensure_mess_student_linked(db: AsyncSession, mess_id: UUID, student: User, plan_notes: str) -> None:
    if not student.mobile_number:
        return
    existing = await db.scalar(
        select(MessStudent).where(
            MessStudent.mess_id == mess_id, MessStudent.mobile_number == student.mobile_number
        )
    )
    if existing:
        if not existing.user_id:
            existing.user_id = student.id
        existing.status = "ACTIVE"
        existing.plan_notes = plan_notes
    else:
        db.add(
            MessStudent(
                mess_id=mess_id,
                user_id=student.id,
                full_name=student.full_name,
                mobile_number=student.mobile_number,
                email=student.email,
                plan_notes=plan_notes,
                enrollment_source="ONLINE",
                status="ACTIVE",
            )
        )


async def finalize_verified_payment(
    db: AsyncSession,
    *,
    payment: Payment,
    confirmer: Optional[User] = None,
    final_status: str = "VERIFIED",
) -> dict:
    """Atomically verify/approve payment, generate receipt, and activate subscription or individual passes."""
    if payment.status in {"VERIFIED", "APPROVED"}:
        return {"already_verified": True, "receipt_number": payment.receipt_number}

    now = datetime.now(timezone.utc)
    mess = await db.scalar(select(Mess).where(Mess.id == payment.mess_id))
    student = await db.scalar(select(User).where(User.id == payment.student_id))
    if not mess or not student:
        raise AppError("PAYMENT_TARGET_INVALID", "Mess or student missing", status.HTTP_404_NOT_FOUND)

    existing_meta = dict(payment.receipt_metadata or {})
    receipt_meta: dict = {
        **existing_meta,
        "mess_name": mess.name,
        "mess_area": mess.area,
        "student_name": student.full_name,
        "student_mobile": student.mobile_number,
        "method": payment.method,
        "amount_inr": round(payment.amount_paise / 100, 2),
        "target_type": payment.target_type,
        "messora_txn_ref": payment.messora_txn_ref,
        "utr_number": payment.utr_number,
    }
    if payment.method == "CASH":
        if not confirmer:
            raise AppError("CONFIRMER_REQUIRED", "Cash payment requires staff confirmer", status.HTTP_400_BAD_REQUEST)
        payment.confirmed_by_user_id = confirmer.id
        payment.confirmed_by_role = confirmer.role
        payment.reviewed_by_user_id = confirmer.id
        payment.reviewed_at = now
        receipt_meta["confirmed_by_name"] = confirmer.full_name
        receipt_meta["confirmed_by_role"] = confirmer.role
        receipt_meta["confirmation_label"] = f"Cash payment confirmed by {confirmer.full_name} ({confirmer.role})"
    elif payment.method == "UPI_DIRECT":
        if not confirmer:
            raise AppError("CONFIRMER_REQUIRED", "Direct UPI approval requires mess owner or staff", status.HTTP_400_BAD_REQUEST)
        payment.confirmed_by_user_id = confirmer.id
        payment.confirmed_by_role = confirmer.role
        payment.reviewed_by_user_id = confirmer.id
        payment.reviewed_at = now
        receipt_meta["confirmed_by_name"] = confirmer.full_name
        receipt_meta["confirmed_by_role"] = confirmer.role
        receipt_meta["confirmation_label"] = (
            f"Direct UPI verified by {confirmer.full_name} ({confirmer.role}) • UTR {payment.utr_number or ''}"
        )
    else:
        rzp_order_id = payment.razorpay_order_id or payment.gateway_order_id
        rzp_payment_id = payment.razorpay_payment_id or payment.gateway_payment_id
        receipt_meta["gateway_order_id"] = rzp_order_id
        receipt_meta["gateway_payment_id"] = rzp_payment_id
        receipt_meta["razorpay_order_id"] = rzp_order_id
        receipt_meta["razorpay_payment_id"] = rzp_payment_id
        receipt_meta["platform_fee_paise"] = payment.platform_fee_paise
        receipt_meta["mess_share_paise"] = payment.mess_share_paise
        if payment.razorpay_transfer_id:
            receipt_meta["razorpay_transfer_id"] = payment.razorpay_transfer_id
        receipt_meta["confirmation_label"] = f"Verified via Razorpay ({rzp_payment_id})"

    payment.status = final_status
    payment.rejection_reason = None
    payment.verified_at = now
    payment.receipt_number = payment.receipt_number or generate_receipt_number()

    generated_passes = []

    if payment.target_type == "SUBSCRIPTION":
        sub = await db.scalar(
            select(Subscription).where(Subscription.id == payment.target_id).with_for_update()
        )
        if not sub:
            raise AppError("SUBSCRIPTION_NOT_FOUND", "Subscription not found", status.HTTP_404_NOT_FOUND)
        if sub.request_status != "APPROVED":
            raise AppError("NOT_APPROVED", "Subscription must be approved before activation", status.HTTP_400_BAD_REQUEST)
        plan = await db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.id == sub.plan_id))

        today = today_ist()
        start_d = max(sub.preferred_start_date or today, today)
        duration = plan.duration_days if plan else 30
        end_d = start_d + timedelta(days=max(0, duration - 1))

        sub.payment_status = "PAID"
        sub.subscription_status = "ACTIVE"
        sub.start_date = start_d
        sub.end_date = end_d
        if sub.plan_type == "MEAL_COUNT":
            sub.remaining_meals = sub.total_meals

        receipt_meta["plan_name"] = plan.name if plan else "Subscription Plan"
        receipt_meta["start_date"] = start_d.isoformat()
        receipt_meta["end_date"] = end_d.isoformat()

        approved_meta = {
            "payment_id": str(payment.id),
            "messora_txn_ref": payment.messora_txn_ref,
            "payment_method": payment.method,
            "utr_number": payment.utr_number,
            "receipt_number": payment.receipt_number,
            "amount_inr": round(payment.amount_paise / 100, 2),
            "mess_name": mess.name,
            "status": "APPROVED",
        }
        await ensure_mess_student_linked(db, mess.id, student, plan.name if plan else "Active Subscription")
        await send_notification(
            db,
            recipient_user_id=student.id,
            mess_id=mess.id,
            event_type="PAYMENT_CONFIRMED",
            title="Payment Verified",
            body=f"Payment of ₹{payment.amount_paise // 100} for {mess.name} is verified (Receipt {payment.receipt_number}).",
            action_url="/subscriptions",
            metadata=approved_meta,
            idempotency_key=f"payment:{payment.id}:APPROVED:confirmed",
        )
        await send_notification(
            db,
            recipient_user_id=student.id,
            mess_id=mess.id,
            event_type="SUBSCRIPTION_ACTIVATED",
            title="Subscription Activated!",
            body=f"Your {plan.name if plan else 'plan'} at {mess.name} is active from {start_d.isoformat()} to {end_d.isoformat()}.",
            action_url="/passes",
            metadata=approved_meta,
            idempotency_key=f"payment:{payment.id}:APPROVED:activated",
        )
    elif payment.target_type == "INDIVIDUAL_MEAL":
        order = await db.scalar(
            select(IndividualMealOrder).where(IndividualMealOrder.id == payment.target_id).with_for_update()
        )
        if not order:
            raise AppError("ORDER_NOT_FOUND", "Individual meal order not found", status.HTTP_404_NOT_FOUND)
        order.payment_status = "PAID"
        order.order_status = "CONFIRMED"

        passes = await create_passes_for_individual_order(db, order)
        generated_passes = [str(p.id) for p in passes]

        receipt_meta["order_code"] = order.order_code
        receipt_meta["meal_date"] = order.meal_date.isoformat()
        receipt_meta["slot"] = order.slot
        receipt_meta["quantity"] = order.quantity

        meal_meta = {
            "payment_id": str(payment.id),
            "messora_txn_ref": payment.messora_txn_ref,
            "payment_method": payment.method,
            "utr_number": payment.utr_number,
            "receipt_number": payment.receipt_number,
            "amount_inr": round(payment.amount_paise / 100, 2),
            "mess_name": mess.name,
            "order_code": order.order_code,
            "status": "APPROVED",
        }
        await send_notification(
            db,
            recipient_user_id=student.id,
            mess_id=mess.id,
            event_type="PAYMENT_CONFIRMED",
            title="Meal Payment Confirmed",
            body=f"₹{payment.amount_paise // 100} verified for {order.slot} at {mess.name} (Receipt {payment.receipt_number}).",
            action_url="/passes",
            metadata=meal_meta,
            idempotency_key=f"payment:{payment.id}:APPROVED:confirmed",
        )
        await send_notification(
            db,
            recipient_user_id=student.id,
            mess_id=mess.id,
            event_type="MEAL_PASS_GENERATED",
            title="Digital Meal Pass Ready",
            body=f"Your {order.slot} pass for {order.meal_date.isoformat()} at {mess.name} is ready!",
            action_url="/passes",
            metadata=meal_meta,
            idempotency_key=f"payment:{payment.id}:APPROVED:activated",
        )

    payment.receipt_metadata = receipt_meta
    await db.flush()
    return {
        "already_verified": False,
        "receipt_number": payment.receipt_number,
        "generated_pass_ids": generated_passes,
    }
