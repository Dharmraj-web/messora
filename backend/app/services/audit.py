from typing import Any, Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, User


async def record_audit_log(
    db: AsyncSession,
    *,
    actor: Optional[User],
    action: str,
    entity_type: str,
    summary: str,
    mess_id: Optional[UUID] = None,
    entity_id: Optional[str] = None,
    before_data: Optional[dict[str, Any]] = None,
    after_data: Optional[dict[str, Any]] = None,
) -> AuditLog:
    entry = AuditLog(
        mess_id=mess_id,
        actor_id=actor.id if actor else None,
        actor_role=actor.role if actor else "SYSTEM",
        actor_name=actor.full_name if actor else "System",
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary,
        before_data=before_data,
        after_data=after_data,
    )
    db.add(entry)
    return entry
