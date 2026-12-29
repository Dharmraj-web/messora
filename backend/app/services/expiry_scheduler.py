from datetime import date
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ExpiryReminderLog, Mess, Subscription, User, UserNotificationPreference
from app.services.email_sender import send_transactional_email
from app.services.mess_helpers import today_ist
from app.services.notifications import send_notification


REMINDER_WINDOW_DAYS = [
    ("7D", 7, "7 days"),
    ("5D", 5, "5 days"),
    ("3D", 3, "3 days"),
    ("2D", 2, "2 days"),
    ("1D", 1, "1 day"),
    ("0D", 0, "today (expiry day)"),
]


async def run_expiry_and_reminders(db: AsyncSession, reference_date: date | None = None) -> dict:
    """Marks expired subscriptions EXPIRED and sends deduplicated 7D/3D/1D/0D reminders honoring user prefs."""
    today = reference_date or today_ist()
    active_subs = (
        await db.scalars(
            select(Subscription).where(
                Subscription.subscription_status == "ACTIVE",
                Subscription.end_date.is_not(None),
            )
        )
    ).all()

    mess_ids = {s.mess_id for s in active_subs}
    student_ids = {s.student_id for s in active_subs}

    mess_names: dict = {}
    if mess_ids:
        rows = (await db.execute(select(Mess.id, Mess.name).where(Mess.id.in_(mess_ids)))).all()
        mess_names = {r[0]: r[1] for r in rows}

    user_emails: dict = {}
    prefs_map: dict = {}
    if student_ids:
        u_rows = (await db.execute(select(User.id, User.email).where(User.id.in_(student_ids)))).all()
        user_emails = {r[0]: r[1] for r in u_rows}
        pref_rows = (
            await db.scalars(
                select(UserNotificationPreference).where(UserNotificationPreference.user_id.in_(student_ids))
            )
        ).all()
        prefs_map = {p.user_id: p for p in pref_rows}

    expired_count = 0
    reminders_sent = 0
    emails_sent = 0

    for sub in active_subs:
        assert sub.end_date is not None
        days_left = (sub.end_date - today).days
        pref = prefs_map.get(sub.student_id)
        in_app_ok = pref.in_app_enabled if pref else True
        push_ok = pref.push_enabled if pref else True
        email_ok = pref.email_enabled if pref else True
        expiry_enabled = pref.expiry_reminders_enabled if pref else True

        if days_left < 0:
            sub.subscription_status = "EXPIRED"
            expired_count += 1
            if in_app_ok and expiry_enabled:
                await send_notification(
                    db,
                    recipient_user_id=sub.student_id,
                    mess_id=sub.mess_id,
                    event_type="SUBSCRIPTION_EXPIRED",
                    title="Subscription Expired",
                    body=f"Your subscription at {mess_names.get(sub.mess_id, 'your mess')} ended on {sub.end_date.isoformat()}. Renew anytime!",
                    action_url="/subscriptions",
                    skip_push=not push_ok,
                    idempotency_key=f"sub_expired:{sub.id}:{sub.end_date.isoformat()}",
                )
            continue

        if not expiry_enabled:
            continue

        for window_code, target_days, label in REMINDER_WINDOW_DAYS:
            if days_left == target_days:
                already = await db.scalar(
                    select(ExpiryReminderLog.id).where(
                        ExpiryReminderLog.subscription_id == sub.id,
                        ExpiryReminderLog.reminder_window == window_code,
                    )
                )
                if not already:
                    db.add(ExpiryReminderLog(subscription_id=sub.id, reminder_window=window_code))
                    await db.flush()
                    mess_name = mess_names.get(sub.mess_id, "Mess")
                    msg_title = f"Subscription Expiring in {label}" if target_days > 0 else f"Subscription Expires Today ({mess_name})"
                    msg_body = f"Your meal plan at {mess_name} expires on {sub.end_date.isoformat()}. Renew early to avoid interrupting meal passes."

                    if in_app_ok:
                        await send_notification(
                            db,
                            recipient_user_id=sub.student_id,
                            mess_id=sub.mess_id,
                            event_type="SUBSCRIPTION_EXPIRY_REMINDER",
                            title=msg_title,
                            body=msg_body,
                            action_url="/subscriptions",
                            metadata={"subscription_id": str(sub.id), "window": window_code},
                            skip_push=not push_ok,
                            idempotency_key=f"sub_rem:{sub.id}:{window_code}",
                        )
                    to_email = user_emails.get(sub.student_id)
                    if email_ok and to_email:
                        ok = await send_transactional_email(
                            to_email=to_email,
                            subject=f"Messora: {msg_title}",
                            title=msg_title,
                            body_text=msg_body,
                        )
                        if ok:
                            emails_sent += 1
                    reminders_sent += 1

    await db.commit()
    return {
        "expired_count": expired_count,
        "reminders_sent": reminders_sent,
        "emails_sent": emails_sent,
    }
