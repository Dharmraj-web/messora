from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import Payment
from app.services.payment_service import finalize_verified_payment


async def reconcile_stale_online_payments(db: AsyncSession) -> dict:
    """Reconciles ONLINE INITIATED payments older than 10 minutes against Razorpay Orders API."""
    settings = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=10)
    stale = (
        await db.scalars(
            select(Payment).where(
                Payment.method == "ONLINE",
                Payment.status == "INITIATED",
                Payment.created_at < cutoff,
                Payment.gateway_order_id.is_not(None),
            )
        )
    ).all()

    checked = len(stale)
    reconciled = 0

    if settings.RAZORPAY_MODE != "live":
        return {"mode": settings.RAZORPAY_MODE, "checked": checked, "reconciled": 0}

    async with httpx.AsyncClient(timeout=15) as hc:
        for p in stale:
            try:
                res = await hc.get(
                    f"https://api.razorpay.com/v1/orders/{p.gateway_order_id}/payments",
                    auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                )
                if res.status_code != 200:
                    continue
                items = res.json().get("items", [])
                captured = next((it for it in items if it.get("status") == "captured"), None)
                if captured:
                    locked = await db.scalar(select(Payment).where(Payment.id == p.id).with_for_update())
                    if locked and locked.status == "INITIATED":
                        locked.gateway_payment_id = captured["id"]
                        await finalize_verified_payment(db, payment=locked)
                        reconciled += 1
            except Exception:
                continue

    if reconciled > 0:
        await db.commit()
    return {"mode": settings.RAZORPAY_MODE, "checked": checked, "reconciled": reconciled}
