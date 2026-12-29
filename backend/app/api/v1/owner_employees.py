from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import delete, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_db, require_owner_only
from app.core.errors import AppError
from app.core.security import hash_password
from app.db.models import AuditLog, EmployeePermission, MessEmployee, RefreshToken, User
from app.schemas.mess import (
    AuditLogOut,
    EmployeeCreateRequest,
    EmployeeOut,
    EmployeePasswordResetRequest,
    EmployeePermissionsUpdateRequest,
    EmployeeStatusUpdateRequest,
    VALID_PERMISSIONS,
)
from app.services.audit import record_audit_log
from app.services.plan_service import FREE_MAX_EMPLOYEES, PRO_MAX_EMPLOYEES, is_pro_active, require_pro

router = APIRouter(prefix="/owner/employees", tags=["Owner Employees"])


async def _serialize_employee(db: AsyncSession, emp: MessEmployee) -> EmployeeOut:
    user = await db.scalar(select(User).where(User.id == emp.user_id))
    perms = (
        await db.scalars(
            select(EmployeePermission.permission).where(EmployeePermission.employee_id == emp.id)
        )
    ).all()
    return EmployeeOut(
        id=emp.id,
        user_id=emp.user_id,
        mess_id=emp.mess_id,
        full_name=user.full_name if user else "Staff",
        mobile_number=user.mobile_number if user else None,
        email=user.email if user else None,
        username=user.username if user else None,
        is_active=emp.is_active and (user.is_active if user else False),
        notes=emp.notes,
        permissions=sorted(perms),
        created_at=emp.created_at,
    )


@router.get("", response_model=list[EmployeeOut])
async def list_employees(
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> list[EmployeeOut]:
    emps = (
        await db.scalars(
            select(MessEmployee)
            .where(MessEmployee.mess_id == auth.mess_id)
            .order_by(desc(MessEmployee.created_at))
        )
    ).all()
    return [await _serialize_employee(db, e) for e in emps]


@router.post("", response_model=EmployeeOut, status_code=status.HTTP_201_CREATED)
async def create_employee(
    payload: EmployeeCreateRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> EmployeeOut:
    uname = payload.username.lower().strip()
    mobile = payload.mobile_number.strip()
    email = payload.email.lower().strip() if payload.email else None

    if await db.scalar(select(User.id).where(User.username == uname)):
        raise AppError("USERNAME_EXISTS", f"Username '{uname}' is already taken", status.HTTP_409_CONFLICT)
    if await db.scalar(select(User.id).where(User.mobile_number == mobile)):
        raise AppError("MOBILE_EXISTS", "Mobile number is already registered", status.HTTP_409_CONFLICT)
    if email and await db.scalar(select(User.id).where(User.email == email)):
        raise AppError("EMAIL_EXISTS", "Email is already registered", status.HTTP_409_CONFLICT)

    for perm in payload.permissions:
        if perm not in VALID_PERMISSIONS:
            raise AppError("INVALID_PERMISSION", f"Invalid permission: {perm}")

    active_emp_count = (
        await db.scalar(
            select(func.count(MessEmployee.id)).where(
                MessEmployee.mess_id == auth.mess_id,
                MessEmployee.is_active.is_(True),
            )
        )
        or 0
    )
    if not is_pro_active(auth.mess):
        if active_emp_count >= FREE_MAX_EMPLOYEES:
            require_pro(auth.mess, "team_employees")
    elif active_emp_count >= PRO_MAX_EMPLOYEES:
        raise AppError(
            "EMPLOYEE_LIMIT_REACHED",
            f"Pro plans support up to {PRO_MAX_EMPLOYEES} active staff accounts per mess.",
            status.HTTP_400_BAD_REQUEST,
        )

    emp_user = User(
        role="MESS_EMPLOYEE",
        full_name=payload.full_name.strip(),
        mobile_number=mobile,
        email=email,
        username=uname,
        password_hash=hash_password(payload.password),
        city=auth.mess.city,
        is_active=True,
        is_mobile_verified=True,
    )
    db.add(emp_user)
    await db.flush()

    emp = MessEmployee(
        mess_id=auth.mess_id,
        user_id=emp_user.id,
        is_active=True,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(emp)
    await db.flush()

    for perm in sorted(set(payload.permissions)):
        db.add(
            EmployeePermission(
                employee_id=emp.id,
                mess_id=auth.mess_id,
                permission=perm,
                granted_by_id=auth.user.id,
            )
        )

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="EMPLOYEE_CREATED",
        entity_type="MESS_EMPLOYEE",
        entity_id=str(emp.id),
        summary=f"Created employee '{emp_user.full_name}' (@{uname}) with {len(set(payload.permissions))} permissions",
        after_data={"username": uname, "permissions": sorted(set(payload.permissions))},
    )
    await db.commit()
    return await _serialize_employee(db, emp)


@router.patch("/{employee_id}/permissions", response_model=EmployeeOut)
async def update_employee_permissions(
    employee_id: UUID,
    payload: EmployeePermissionsUpdateRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> EmployeeOut:
    emp = await db.scalar(
        select(MessEmployee).where(MessEmployee.id == employee_id, MessEmployee.mess_id == auth.mess_id)
    )
    if not emp:
        raise AppError("EMPLOYEE_NOT_FOUND", "Employee not found in your mess", status.HTTP_404_NOT_FOUND)

    for perm in payload.permissions:
        if perm not in VALID_PERMISSIONS:
            raise AppError("INVALID_PERMISSION", f"Invalid permission: {perm}")

    old_perms = sorted(
        (await db.scalars(select(EmployeePermission.permission).where(EmployeePermission.employee_id == emp.id))).all()
    )
    new_perms = sorted(set(payload.permissions))

    await db.execute(delete(EmployeePermission).where(EmployeePermission.employee_id == emp.id))
    for perm in new_perms:
        db.add(
            EmployeePermission(
                employee_id=emp.id,
                mess_id=auth.mess_id,
                permission=perm,
                granted_by_id=auth.user.id,
            )
        )

    emp_user = await db.scalar(select(User).where(User.id == emp.user_id))
    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="EMPLOYEE_PERMISSIONS_UPDATED",
        entity_type="MESS_EMPLOYEE",
        entity_id=str(emp.id),
        summary=f"Updated permissions for '{emp_user.full_name if emp_user else emp.id}'",
        before_data={"permissions": old_perms},
        after_data={"permissions": new_perms},
    )
    await db.commit()
    return await _serialize_employee(db, emp)


@router.post("/{employee_id}/reset-password")
async def reset_employee_password(
    employee_id: UUID,
    payload: EmployeePasswordResetRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> dict:
    emp = await db.scalar(
        select(MessEmployee).where(MessEmployee.id == employee_id, MessEmployee.mess_id == auth.mess_id)
    )
    if not emp:
        raise AppError("EMPLOYEE_NOT_FOUND", "Employee not found in your mess", status.HTTP_404_NOT_FOUND)

    emp_user = await db.scalar(select(User).where(User.id == emp.user_id))
    if not emp_user:
        raise AppError("USER_NOT_FOUND", "Employee user account missing", status.HTTP_404_NOT_FOUND)

    emp_user.password_hash = hash_password(payload.new_password)
    emp_user.token_version += 1

    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == emp_user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="EMPLOYEE_PASSWORD_RESET",
        entity_type="MESS_EMPLOYEE",
        entity_id=str(emp.id),
        summary=f"Reset password & revoked active sessions for '{emp_user.full_name}'",
    )
    await db.commit()
    return {"message": "Employee password reset and all active sessions invalidated."}


@router.patch("/{employee_id}/status", response_model=EmployeeOut)
async def update_employee_status(
    employee_id: UUID,
    payload: EmployeeStatusUpdateRequest,
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> EmployeeOut:
    emp = await db.scalar(
        select(MessEmployee).where(MessEmployee.id == employee_id, MessEmployee.mess_id == auth.mess_id)
    )
    if not emp:
        raise AppError("EMPLOYEE_NOT_FOUND", "Employee not found in your mess", status.HTTP_404_NOT_FOUND)

    emp_user = await db.scalar(select(User).where(User.id == emp.user_id))
    if payload.is_active and not emp.is_active:
        active_emp_count = (
            await db.scalar(
                select(func.count(MessEmployee.id)).where(
                    MessEmployee.mess_id == auth.mess_id,
                    MessEmployee.is_active.is_(True),
                )
            )
            or 0
        )
        if not is_pro_active(auth.mess) and active_emp_count >= FREE_MAX_EMPLOYEES:
            require_pro(auth.mess, "team_employees")
        if is_pro_active(auth.mess) and active_emp_count >= PRO_MAX_EMPLOYEES:
            raise AppError(
                "EMPLOYEE_LIMIT_REACHED",
                f"Pro plans support up to {PRO_MAX_EMPLOYEES} active staff accounts per mess.",
                status.HTTP_400_BAD_REQUEST,
            )
    emp.is_active = payload.is_active
    if emp_user:
        emp_user.is_active = payload.is_active
        if not payload.is_active:
            emp_user.token_version += 1
            await db.execute(
                update(RefreshToken)
                .where(RefreshToken.user_id == emp_user.id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=datetime.now(timezone.utc))
            )

    await record_audit_log(
        db,
        actor=auth.user,
        mess_id=auth.mess_id,
        action="EMPLOYEE_STATUS_CHANGED",
        entity_type="MESS_EMPLOYEE",
        entity_id=str(emp.id),
        summary=f"{'Activated' if payload.is_active else 'Deactivated'} employee '{emp_user.full_name if emp_user else emp.id}'",
        after_data={"is_active": payload.is_active},
    )
    await db.commit()
    return await _serialize_employee(db, emp)


@router.get("/audit-logs", response_model=list[AuditLogOut])
async def list_employee_audit_logs(
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> list[AuditLogOut]:
    require_pro(auth.mess, "team_employees")
    logs = (
        await db.scalars(
            select(AuditLog)
            .where(AuditLog.mess_id == auth.mess_id)
            .order_by(desc(AuditLog.created_at))
            .limit(80)
        )
    ).all()
    return [
        AuditLogOut(
            id=l.id,
            mess_id=l.mess_id,
            actor_id=l.actor_id,
            actor_role=l.actor_role,
            actor_name=l.actor_name,
            action=l.action,
            entity_type=l.entity_type,
            entity_id=l.entity_id,
            summary=l.summary,
            before_data=l.before_data,
            after_data=l.after_data,
            created_at=l.created_at,
        )
        for l in logs
    ]
