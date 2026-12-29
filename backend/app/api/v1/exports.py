import csv
from datetime import date
import io
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_db, require_mess_permission, require_owner_only, require_roles
from app.services.archive_service import generate_mess_menu_csv
from app.services.plan_service import require_pro
from app.db.models import (
    Complaint,
    IndividualMealOrder,
    MealPass,
    MessStudent,
    Payment,
    Review,
    Subscription,
    User,
)

router = APIRouter(tags=["Data Exports"])


def safe_csv_cell(val: Any) -> str:
    """Prevents CSV/Excel formula injection by prefixing risky leading chars."""
    if val is None:
        return ""
    s = str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def build_csv_response(filename: str, headers: list[str], rows: list[list[Any]]) -> Response:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([safe_csv_cell(c) for c in row])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/owner/export/students")
async def export_owner_students_csv(
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> Response:
    require_pro(auth.mess, "csv_reports")
    rows = (
        await db.scalars(
            select(MessStudent).where(MessStudent.mess_id == auth.mess_id).order_by(desc(MessStudent.created_at))
        )
    ).all()
    return build_csv_response(
        f"{auth.mess.slug}-students.csv",
        ["Full Name", "Mobile", "Email", "Plan Notes", "Source", "Status", "Created At"],
        [
            [s.full_name, s.mobile_number, s.email, s.plan_notes, s.enrollment_source, s.status, s.created_at.isoformat()]
            for s in rows
        ],
    )


@router.get("/owner/export/payments")
async def export_owner_payments_csv(
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> Response:
    require_pro(auth.mess, "csv_reports")
    rows = (
        await db.scalars(select(Payment).where(Payment.mess_id == auth.mess_id).order_by(desc(Payment.created_at)))
    ).all()
    stu_ids = {p.student_id for p in rows}
    stu_map = {}
    if stu_ids:
        res = (await db.execute(select(User.id, User.full_name).where(User.id.in_(stu_ids)))).all()
        stu_map = {r[0]: r[1] for r in res}

    return build_csv_response(
        f"{auth.mess.slug}-payments.csv",
        ["Receipt Number", "Student", "Target Type", "Method", "Status", "Amount (INR)", "Verified At"],
        [
            [
                p.receipt_number,
                stu_map.get(p.student_id, "Student"),
                p.target_type,
                p.method,
                p.status,
                f"{p.amount_paise / 100:.2f}",
                p.verified_at.isoformat() if p.verified_at else "",
            ]
            for p in rows
        ],
    )


@router.get("/owner/export/meals")
async def export_owner_meals_csv(
    auth: AuthContext = Depends(require_owner_only()),
    db: AsyncSession = Depends(get_db),
) -> Response:
    require_pro(auth.mess, "attendance_history_export")
    rows = (
        await db.scalars(
            select(MealPass).where(MealPass.mess_id == auth.mess_id).order_by(desc(MealPass.meal_date), desc(MealPass.created_at))
        )
    ).all()
    stu_ids = {m.student_id for m in rows}
    stu_map = {}
    if stu_ids:
        res = (await db.execute(select(User.id, User.full_name).where(User.id.in_(stu_ids)))).all()
        stu_map = {r[0]: r[1] for r in res}

    return build_csv_response(
        f"{auth.mess.slug}-meals.csv",
        ["Meal Date", "Slot", "Student", "Entitlement Type", "Status", "Served At"],
        [
            [
                m.meal_date.isoformat(),
                m.meal_slot,
                stu_map.get(m.student_id, "Student"),
                m.entitlement_type,
                m.status,
                m.served_at.isoformat() if m.served_at else "",
            ]
            for m in rows
        ],
    )


@router.get("/owner/export/monthly-report")
async def export_owner_monthly_menu_csv(
    month: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    period: Literal["daily", "weekly", "monthly"] = "monthly",
    target_date: Optional[date] = None,
    auth: AuthContext = Depends(require_mess_permission("VIEW_REPORTS")),
    db: AsyncSession = Depends(get_db),
) -> Response:
    assert auth.mess is not None
    require_pro(auth.mess, "csv_reports")
    filename, content, _, _ = await generate_mess_menu_csv(
        db,
        auth.mess,
        month_key=month,
        period=period,
        target_date=target_date,
    )
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/student/export")
async def export_student_data(
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    u = auth.user
    subs = (await db.scalars(select(Subscription).where(Subscription.student_id == u.id))).all()
    orders = (await db.scalars(select(IndividualMealOrder).where(IndividualMealOrder.student_id == u.id))).all()
    pays = (await db.scalars(select(Payment).where(Payment.student_id == u.id))).all()
    passes = (await db.scalars(select(MealPass).where(MealPass.student_id == u.id))).all()
    revs = (await db.scalars(select(Review).where(Review.student_id == u.id))).all()
    comps = (await db.scalars(select(Complaint).where(Complaint.student_id == u.id))).all()

    return {
        "profile": {
            "id": str(u.id),
            "full_name": u.full_name,
            "email": u.email,
            "mobile_number": u.mobile_number,
            "city": u.city,
            "college_name": u.college_name,
            "created_at": u.created_at.isoformat(),
        },
        "subscriptions": [
            {
                "id": str(s.id),
                "mess_id": str(s.mess_id),
                "request_status": s.request_status,
                "payment_status": s.payment_status,
                "subscription_status": s.subscription_status,
                "start_date": s.start_date.isoformat() if s.start_date else None,
                "end_date": s.end_date.isoformat() if s.end_date else None,
            }
            for s in subs
        ],
        "individual_orders": [
            {
                "order_code": o.order_code,
                "meal_date": o.meal_date.isoformat(),
                "slot": o.slot,
                "quantity": o.quantity,
                "total_amount": float(o.total_amount),
                "order_status": o.order_status,
            }
            for o in orders
        ],
        "payment_receipts": [
            {
                "receipt_number": p.receipt_number,
                "method": p.method,
                "status": p.status,
                "amount_inr": round(p.amount_paise / 100, 2),
                "metadata": p.receipt_metadata,
            }
            for p in pays
        ],
        "meal_history": [
            {
                "meal_date": m.meal_date.isoformat(),
                "slot": m.meal_slot,
                "entitlement_type": m.entitlement_type,
                "status": m.status,
                "served_at": m.served_at.isoformat() if m.served_at else None,
            }
            for m in passes
        ],
        "reviews": [
            {
                "mess_id": str(r.mess_id),
                "overall_rating": float(r.overall_rating),
                "comment": r.comment,
                "created_at": r.created_at.isoformat(),
            }
            for r in revs
        ],
        "complaints": [
            {
                "mess_id": str(c.mess_id),
                "subject": c.subject,
                "status": c.status,
                "owner_response": c.owner_response,
                "created_at": c.created_at.isoformat(),
            }
            for c in comps
        ],
    }
