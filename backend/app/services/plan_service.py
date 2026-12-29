from datetime import datetime, timezone
from typing import Optional

from fastapi import status

from app.core.errors import AppError
from app.db.models import Mess

PRO_MONTHLY_INR = 399
PRO_MONTHLY_LIST_INR = 600
PRO_YEARLY_INR = 4449
PRO_YEARLY_LIST_INR = 7200

FREE_MAX_ACTIVE_STUDENTS = 50
FREE_MAX_EMPLOYEES = 1
FREE_MAX_PLANS = 2
PRO_MAX_EMPLOYEES = 10

PRO_FEATURE_LABELS: dict[str, str] = {
    "unlimited_students": "Unlimited active students (Free supports up to 50)",
    "daily_menu_photos": "Daily menu photo uploads & Notify Me broadcasts",
    "menu_notify_broadcast": "Automated Notify Me alerts when daily menu is published",
    "bulk_payment_approval": "Bulk payment approval & automated payment reminders",
    "payment_reminders": "Automated payment reminders for pending dues",
    "attendance_history_export": "Full attendance history, absence tracking & CSV export",
    "team_employees": "Up to 10 staff accounts with granular RBAC & activity logs (Free allows 1)",
    "unlimited_plans": "Unlimited subscription plans (Free allows up to 2)",
    "pro_analytics": "Full Chapati Calculator, weekly & monthly revenue/demand analytics",
    "csv_reports": "Daily, weekly & monthly CSV exports and full archives",
    "kitchen_pro_controls": "Mess Holiday Mode, Pause Bookings & Automated Expiry Reminders",
    "auto_expiry_reminders": "Automated 7d/3d/1d subscription expiry reminders",
    "review_replies": "Public replies to verified diner reviews",
    "complaint_tracker": "Complaint response workflow & resolution tracker",
    "trust_insights": "Messora Trust Score insights & dispute challenges",
}


def is_pro_active(mess: Optional[Mess], now_utc: Optional[datetime] = None) -> bool:
    """Returns True only when mess has an active, unexpired PRO plan."""
    if not mess:
        return False
    tier = (getattr(mess, "plan_tier", "FREE") or "FREE").upper()
    if tier != "PRO":
        return False
    expires_at = getattr(mess, "plan_expires_at", None)
    if expires_at is None:
        return True
    ref = now_utc or datetime.now(timezone.utc)
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at > ref


def effective_plan_tier(mess: Optional[Mess], now_utc: Optional[datetime] = None) -> str:
    return "PRO" if is_pro_active(mess, now_utc=now_utc) else "FREE"


def require_pro(mess: Optional[Mess], feature_key: str, custom_message: Optional[str] = None) -> None:
    """Raises HTTP 403 UPGRADE_REQUIRED when mess is not on an active Pro plan."""
    if is_pro_active(mess):
        return
    label = PRO_FEATURE_LABELS.get(feature_key, "This feature requires Messora Pro")
    msg = custom_message or f"Messora Pro required: {label}. Launch pricing starts at ₹399/mo."
    raise AppError(
        "UPGRADE_REQUIRED",
        msg,
        status.HTTP_403_FORBIDDEN,
        details={"feature": feature_key, "upgrade_url": "/owner/pricing"},
    )
