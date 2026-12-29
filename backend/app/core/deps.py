from dataclasses import dataclass
from typing import AsyncGenerator, Optional
from uuid import UUID

import jwt
from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import decode_access_token
from app.db.models import EmployeePermission, Mess, MessEmployee, User
from app.db.rls import set_rls_context
from app.db.session import AsyncSessionLocal

bearer_scheme = HTTPBearer(auto_error=False)

ALL_EMPLOYEE_PERMISSIONS = {
    "MANAGE_MEAL_PASSES",
    "MANAGE_STUDENTS",
    "MANAGE_MENU",
    "MANAGE_PAYMENTS",
    "VIEW_REPORTS",
    "MANAGE_COMPLAINTS",
    "scan_qr",
    "manage_attendance",
    "view_bookings",
    "manage_menus",
    "view_students",
}

PERMISSION_EQUIVALENTS: dict[str, set[str]] = {
    "MANAGE_MEAL_PASSES": {"MANAGE_MEAL_PASSES", "scan_qr", "manage_attendance"},
    "scan_qr": {"scan_qr", "MANAGE_MEAL_PASSES"},
    "manage_attendance": {"manage_attendance", "MANAGE_MEAL_PASSES"},
    "MANAGE_MENU": {"MANAGE_MENU", "manage_menus"},
    "manage_menus": {"manage_menus", "MANAGE_MENU"},
    "MANAGE_STUDENTS": {"MANAGE_STUDENTS", "view_students"},
    "view_students": {"view_students", "MANAGE_STUDENTS"},
    "VIEW_REPORTS": {"VIEW_REPORTS", "view_bookings"},
    "view_bookings": {"view_bookings", "VIEW_REPORTS", "MANAGE_MEAL_PASSES"},
    "MANAGE_PAYMENTS": {"MANAGE_PAYMENTS"},
    "MANAGE_COMPLAINTS": {"MANAGE_COMPLAINTS"},
}


@dataclass
class AuthContext:
    user: User
    mess: Optional[Mess]
    mess_id: Optional[UUID]
    permissions: set[str]


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def get_current_auth(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> AuthContext:
    if credentials is None or not credentials.credentials:
        raise AppError("UNAUTHORIZED", "Authentication required", status.HTTP_401_UNAUTHORIZED)

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = UUID(payload["sub"])
        token_version = int(payload["tv"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise AppError("INVALID_TOKEN", "Invalid or expired access token", status.HTTP_401_UNAUTHORIZED)

    user = await db.scalar(select(User).where(User.id == user_id))
    if not user:
        raise AppError("UNAUTHORIZED", "Account not found", status.HTTP_401_UNAUTHORIZED)
    if not user.is_active:
        raise AppError("ACCOUNT_DISABLED", "Your account has been deactivated", status.HTTP_401_UNAUTHORIZED)
    if user.token_version != token_version:
        raise AppError("SESSION_REVOKED", "Session invalidated; please log in again", status.HTTP_401_UNAUTHORIZED)

    mess: Optional[Mess] = None
    mess_id: Optional[UUID] = None
    permissions: set[str] = set()

    if user.role == "MESS_OWNER":
        mess = await db.scalar(select(Mess).where(Mess.owner_id == user.id))
        if mess:
            mess_id = mess.id
        permissions = set(ALL_EMPLOYEE_PERMISSIONS)
    elif user.role == "MESS_EMPLOYEE":
        emp = await db.scalar(select(MessEmployee).where(MessEmployee.user_id == user.id))
        if not emp or not emp.is_active:
            raise AppError(
                "EMPLOYEE_DEACTIVATED",
                "Employee access is inactive or revoked",
                status.HTTP_401_UNAUTHORIZED,
            )
        mess = await db.scalar(select(Mess).where(Mess.id == emp.mess_id))
        if not mess:
            raise AppError("TENANT_NOT_FOUND", "Assigned mess not found", status.HTTP_403_FORBIDDEN)
        mess_id = mess.id
        perm_rows = (
            await db.scalars(
                select(EmployeePermission.permission).where(EmployeePermission.employee_id == emp.id)
            )
        ).all()
        permissions = set(perm_rows)

    settings = get_settings()
    if settings.ENABLE_DB_RLS:
        if user.role in {"MESS_OWNER", "MESS_EMPLOYEE"} and mess_id is not None:
            await set_rls_context(db, mess_id=mess_id, bypass=False)
        else:
            await set_rls_context(db, bypass=True)

    return AuthContext(user=user, mess=mess, mess_id=mess_id, permissions=permissions)


def require_roles(*allowed_roles: str):
    async def dependency(auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
        if auth.user.role not in allowed_roles:
            raise AppError("FORBIDDEN", "Insufficient role permissions", status.HTTP_403_FORBIDDEN)
        return auth

    return dependency


def require_owner_only(require_approved: bool = True):
    async def dependency(auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
        if auth.user.role != "MESS_OWNER" or not auth.mess_id or not auth.mess:
            raise AppError("FORBIDDEN", "Mess owner access required", status.HTTP_403_FORBIDDEN)
        if require_approved and auth.mess.status != "APPROVED":
            raise AppError(
                "MESS_NOT_APPROVED",
                f"Mess status is {auth.mess.status}. Super Admin approval is required for operational access.",
                status.HTTP_403_FORBIDDEN,
            )
        return auth

    return dependency


def require_mess_permission(permission: str, require_approved: bool = True):
    """Derives mess_id strictly from authenticated owner/employee context and checks live DB permissions."""

    async def dependency(auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
        if auth.user.role not in {"MESS_OWNER", "MESS_EMPLOYEE"}:
            raise AppError("FORBIDDEN", "Mess staff access required", status.HTTP_403_FORBIDDEN)
        if not auth.mess_id or not auth.mess:
            raise AppError("TENANT_NOT_FOUND", "No mess linked to this account", status.HTTP_403_FORBIDDEN)
        if require_approved and auth.mess.status != "APPROVED":
            raise AppError(
                "MESS_NOT_APPROVED",
                f"Mess status is {auth.mess.status}. Super Admin approval is required for operational access.",
                status.HTTP_403_FORBIDDEN,
            )
        accepted = PERMISSION_EQUIVALENTS.get(permission, {permission})
        if auth.user.role == "MESS_EMPLOYEE" and not (auth.permissions & accepted):
            raise AppError(
                "PERMISSION_DENIED",
                f"Missing required permission: {permission}",
                status.HTTP_403_FORBIDDEN,
            )
        return auth

    return dependency
