from typing import Optional
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def set_rls_context(
    db: AsyncSession,
    *,
    mess_id: Optional[UUID] = None,
    bypass: bool = True,
) -> None:
    """Set PostgreSQL session-local variables used by Phase 7 RLS policies."""
    await db.execute(text("SELECT set_config('app.bypass_rls', :val, true)"), {"val": "true" if bypass else "false"})
    await db.execute(
        text("SELECT set_config('app.current_mess_id', :mid, true)"),
        {"mid": str(mess_id) if mess_id else ""},
    )
