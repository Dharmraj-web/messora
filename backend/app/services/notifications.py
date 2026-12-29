import asyncio
import json
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import EmployeePermission, Mess, MessEmployee, Notification, PushSubscription, User

try:
    from pywebpush import WebPushException, webpush
except Exception:  # pragma: no cover
    WebPushException = Exception
    webpush = None


def _send_single_webpush(
    subscription_info: dict,
    payload: str,
    vapid_private_key: str,
    vapid_subject: str,
) -> Optional[int]:
    """Blocking pywebpush call executed off the main asyncio event loop; returns HTTP status on failure."""
    try:
        webpush(
            subscription_info=subscription_info,
            data=payload,
            vapid_private_key=vapid_private_key,
            vapid_claims={"sub": vapid_subject},
        )
        return None
    except WebPushException as exc:
        resp = getattr(exc, "response", None)
        return getattr(resp, "status_code", None)
    except Exception:
        return None


async def dispatch_web_push_for_user(
    db: AsyncSession,
    *,
    recipient_user_id: UUID,
    title: str,
    body: str,
    action_url: Optional[str],
    event_type: str,
) -> int:
    settings = get_settings()
    if not webpush or not settings.VAPID_PRIVATE_KEY or not settings.VAPID_PUBLIC_KEY:
        return 0

    subs = (
        await db.scalars(select(PushSubscription).where(PushSubscription.user_id == recipient_user_id))
    ).all()
    if not subs:
        return 0

    payload = json.dumps(
        {
            "title": title,
            "body": body,
            "action_url": action_url or "/",
            "event_type": event_type,
            "tag": f"messora-{event_type.lower()}",
            "icon": "/pwa-192x192.png",
        }
    )

    sent = 0
    for sub in subs:
        sub_info = {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}
        err_status = await asyncio.to_thread(
            _send_single_webpush,
            sub_info,
            payload,
            settings.VAPID_PRIVATE_KEY,
            settings.VAPID_SUBJECT,
        )
        if err_status in (404, 410):
            await db.delete(sub)
        elif err_status is None:
            sent += 1
    return sent


async def send_notification(
    db: AsyncSession,
    *,
    recipient_user_id: UUID,
    event_type: str,
    title: str,
    body: str,
    mess_id: Optional[UUID] = None,
    action_url: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
    idempotency_key: Optional[str] = None,
    skip_push: bool = False,
) -> Notification:
    meta_payload = dict(metadata or {})
    if idempotency_key:
        meta_payload["idempotency_key"] = idempotency_key
        existing_rows = (
            await db.scalars(
                select(Notification).where(
                    Notification.recipient_user_id == recipient_user_id,
                    Notification.event_type == event_type,
                )
            )
        ).all()
        for existing in existing_rows:
            if (existing.metadata_json or {}).get("idempotency_key") == idempotency_key:
                return existing

    notif = Notification(
        recipient_user_id=recipient_user_id,
        mess_id=mess_id,
        event_type=event_type,
        title=title,
        body=body,
        action_url=action_url,
        metadata_json=meta_payload,
    )
    db.add(notif)
    await db.flush()

    if not skip_push:
        await dispatch_web_push_for_user(
            db,
            recipient_user_id=recipient_user_id,
            title=title,
            body=body,
            action_url=action_url,
            event_type=event_type,
        )
    return notif


async def notify_mess_staff_with_permission(
    db: AsyncSession,
    *,
    mess_id: UUID,
    permission: str,
    event_type: str,
    title: str,
    body: str,
    action_url: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
    idempotency_key: Optional[str] = None,
) -> None:
    mess = await db.scalar(select(Mess).where(Mess.id == mess_id))
    if not mess:
        return

    recipient_ids: set[UUID] = {mess.owner_id}
    emp_user_rows = (
        await db.execute(
            select(MessEmployee.user_id)
            .join(EmployeePermission, EmployeePermission.employee_id == MessEmployee.id)
            .where(
                MessEmployee.mess_id == mess_id,
                MessEmployee.is_active.is_(True),
                EmployeePermission.permission == permission,
            )
        )
    ).all()
    for row in emp_user_rows:
        recipient_ids.add(row[0])

    for uid in recipient_ids:
        per_user_key = f"{idempotency_key}:{uid}" if idempotency_key else None
        await send_notification(
            db,
            recipient_user_id=uid,
            mess_id=mess_id,
            event_type=event_type,
            title=title,
            body=body,
            action_url=action_url,
            metadata=metadata,
            idempotency_key=per_user_key,
        )


async def notify_super_admins(
    db: AsyncSession,
    *,
    event_type: str,
    title: str,
    body: str,
    mess_id: Optional[UUID] = None,
    action_url: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
    idempotency_key: Optional[str] = None,
) -> None:
    admin_ids = (
        await db.scalars(
            select(User.id).where(User.role == "SUPER_ADMIN", User.is_active.is_(True))
        )
    ).all()
    for uid in admin_ids:
        per_user_key = f"{idempotency_key}:{uid}" if idempotency_key else None
        await send_notification(
            db,
            recipient_user_id=uid,
            mess_id=mess_id,
            event_type=event_type,
            title=title,
            body=body,
            action_url=action_url,
            metadata=metadata,
            idempotency_key=per_user_key,
        )
