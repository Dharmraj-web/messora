import asyncio
from datetime import datetime, timedelta, timezone
import json

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DailyMenu, EmailOtpCode, Notification, OtpVerification, Payment
from app.db.session import AsyncSessionLocal
from app.services.mess_helpers import close_expired_daily_menus, today_ist
from app.services.storage_service import delete_stored_asset_if_applicable


async def run_cleanup(
    db: AsyncSession,
    *,
    otp_retention_days: int = 1,
    read_notif_retention_days: int = 30,
    draft_payment_retention_days: int = 7,
    photo_retention_days: int = 30,
) -> dict:
    """Prune expired OTPs, 30+ day read notifications, stale UPI drafts, and expired menu photos (never deleting payments/attendance/disputes)."""
    now = datetime.now(timezone.utc)
    otp_cutoff = now - timedelta(days=max(0, otp_retention_days))
    notif_cutoff = now - timedelta(days=max(0, read_notif_retention_days))
    draft_cutoff = now - timedelta(days=max(0, draft_payment_retention_days))
    photo_cutoff_date = today_ist() - timedelta(days=max(1, photo_retention_days))

    closed_menus_count = await close_expired_daily_menus(db)

    old_photo_menus = (
        await db.scalars(
            select(DailyMenu).where(
                DailyMenu.photo_url.is_not(None),
                DailyMenu.menu_date < photo_cutoff_date,
            )
        )
    ).all()
    pruned_menu_photos = 0
    for dm in old_photo_menus:
        delete_stored_asset_if_applicable(dm.photo_url)
        dm.photo_url = None
        pruned_menu_photos += 1

    email_otp_res = await db.execute(
        delete(EmailOtpCode).where(EmailOtpCode.expires_at < otp_cutoff)
    )
    phone_otp_res = await db.execute(
        delete(OtpVerification).where(OtpVerification.expires_at < otp_cutoff)
    )
    notif_res = await db.execute(
        delete(Notification).where(
            Notification.read_at.is_not(None),
            Notification.created_at < notif_cutoff,
        )
    )
    draft_res = await db.execute(
        delete(Payment).where(
            Payment.status == "PENDING_UPI_SUBMISSION",
            Payment.created_at < draft_cutoff,
        )
    )
    await db.commit()

    return {
        "closed_expired_menus": closed_menus_count,
        "pruned_old_menu_photos": pruned_menu_photos,
        "deleted_expired_otps": int(email_otp_res.rowcount or 0),
        "deleted_expired_phone_otps": int(phone_otp_res.rowcount or 0),
        "deleted_old_read_notifications": int(notif_res.rowcount or 0),
        "deleted_stale_upi_drafts": int(draft_res.rowcount or 0),
        "ran_at": now.isoformat(),
    }


async def _cli_main() -> None:
    async with AsyncSessionLocal() as db:
        summary = await run_cleanup(db)
        print(json.dumps(summary))


if __name__ == "__main__":
    asyncio.run(_cli_main())
