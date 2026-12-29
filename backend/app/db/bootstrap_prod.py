"""Idempotent production bootstrap creating ONLY the Super Admin account from environment variables.

Usage:
    SUPER_ADMIN_EMAIL=admin@yourdomain.com SUPER_ADMIN_PASSWORD=... SUPER_ADMIN_NAME="Messora Admin" python -m app.db.bootstrap_prod
"""

import asyncio
import os

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.models import User
from app.db.rls import set_rls_context
from app.db.session import AsyncSessionLocal


async def bootstrap_production_admin(db: AsyncSession) -> dict:
    email = (os.environ.get("SUPER_ADMIN_EMAIL") or "").strip().lower()
    password = os.environ.get("SUPER_ADMIN_PASSWORD") or ""
    full_name = (os.environ.get("SUPER_ADMIN_NAME") or "Messora Super Admin").strip()

    if not email or "@" not in email:
        raise RuntimeError("SUPER_ADMIN_EMAIL environment variable is required for production bootstrap.")
    if len(password) < 10:
        raise RuntimeError("SUPER_ADMIN_PASSWORD environment variable must be at least 10 characters.")

    await set_rls_context(db, bypass=True)
    existing = await db.scalar(select(User).where(func.lower(User.email) == email))
    if existing:
        if existing.role != "SUPER_ADMIN":
            raise RuntimeError(f"User with email {email} already exists with non-admin role '{existing.role}'.")
        return {"created": False, "email": existing.email, "user_id": str(existing.id)}

    admin = User(
        role="SUPER_ADMIN",
        full_name=full_name,
        email=email,
        mobile_number=None,
        username="superadmin",
        password_hash=hash_password(password),
        city="Shirpur",
        is_active=True,
        is_mobile_verified=True,
        is_email_verified=True,
    )
    db.add(admin)
    await db.commit()
    await db.refresh(admin)
    return {"created": True, "email": admin.email, "user_id": str(admin.id)}


async def main() -> None:
    async with AsyncSessionLocal() as db:
        result = await bootstrap_production_admin(db)
        print(
            f"Production bootstrap complete: admin={result['email']} "
            f"(created={result['created']}, id={result['user_id']})"
        )


if __name__ == "__main__":
    asyncio.run(main())
