from datetime import date, datetime, timezone
from decimal import Decimal
import re
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import AuthContext, get_db, require_roles
from app.core.errors import AppError
from app.db.models import Payment, StudentManualExpense, StudentMonthlyBudget
from app.services.mess_helpers import today_ist

router = APIRouter(prefix="/student/budget", tags=["Student Food Budget"])

_MONTH_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
VALID_CATEGORIES = {"EXTERNAL_MEAL", "SNACKS", "TIFFIN", "OTHER"}


class BudgetUpsertRequest(BaseModel):
    month_key: Optional[str] = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    budget_amount: Decimal = Field(..., ge=0, le=500000)
    alert_threshold_pct: int = Field(default=80, ge=10, le=100)


class ManualExpenseCreateRequest(BaseModel):
    expense_date: date
    title: str = Field(..., min_length=2, max_length=140)
    category: str = Field(default="EXTERNAL_MEAL")
    amount: Decimal = Field(..., gt=0, le=100000)
    notes: Optional[str] = Field(default=None, max_length=300)


class ManualExpenseUpdateRequest(BaseModel):
    expense_date: Optional[date] = None
    title: Optional[str] = Field(default=None, min_length=2, max_length=140)
    category: Optional[str] = None
    amount: Optional[Decimal] = Field(default=None, gt=0, le=100000)
    notes: Optional[str] = Field(default=None, max_length=300)


def _month_bounds(month_key: Optional[str]) -> tuple[str, date, date]:
    today = today_ist()
    if month_key:
        m = _MONTH_RE.match(month_key.strip())
        if not m:
            raise AppError("INVALID_MONTH", "month_key must use YYYY-MM format", status.HTTP_400_BAD_REQUEST)
        yr, mo = int(m.group(1)), int(m.group(2))
    else:
        yr, mo = today.year, today.month
    start_d = date(yr, mo, 1)
    if mo == 12:
        end_d = date(yr + 1, 1, 1)
    else:
        end_d = date(yr, mo + 1, 1)
    return f"{yr:04d}-{mo:02d}", start_d, end_d


def _shift_month(yr: int, mo: int, delta: int) -> tuple[int, int]:
    total = yr * 12 + (mo - 1) + delta
    return total // 12, (total % 12) + 1


def _serialize_expense(e: StudentManualExpense) -> dict:
    return {
        "id": str(e.id),
        "expense_date": e.expense_date.isoformat(),
        "title": e.title,
        "category": e.category,
        "amount": float(e.amount),
        "notes": e.notes,
        "created_at": e.created_at.isoformat(),
    }


@router.get("")
async def get_student_budget_overview(
    month: Optional[str] = Query(default=None),
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    month_key, start_d, end_d = _month_bounds(month)
    start_dt = datetime(start_d.year, start_d.month, start_d.day, tzinfo=timezone.utc)
    end_dt = datetime(end_d.year, end_d.month, end_d.day, tzinfo=timezone.utc)

    budget_row = await db.scalar(
        select(StudentMonthlyBudget).where(
            StudentMonthlyBudget.student_id == auth.user.id,
            StudentMonthlyBudget.month_key == month_key,
        )
    )
    budget_amount = float(budget_row.budget_amount) if budget_row else 0.0
    alert_pct = int(budget_row.alert_threshold_pct) if budget_row else 80

    # Verified/Approved Messora platform payments for this student in selected month
    payments = (
        await db.scalars(
            select(Payment).where(
                Payment.student_id == auth.user.id,
                Payment.status.in_(("VERIFIED", "APPROVED")),
                Payment.verified_at.is_not(None),
                Payment.verified_at >= start_dt,
                Payment.verified_at < end_dt,
            )
        )
    ).all()

    sub_spent = 0.0
    ind_spent = 0.0
    daily_totals: dict[str, float] = {}

    for p in payments:
        amt = round(p.amount_paise / 100.0, 2)
        if p.target_type == "SUBSCRIPTION":
            sub_spent += amt
        else:
            ind_spent += amt
        day_str = (p.verified_at.date() if p.verified_at else p.created_at.date()).isoformat()
        daily_totals[day_str] = round(daily_totals.get(day_str, 0.0) + amt, 2)

    expenses = (
        await db.scalars(
            select(StudentManualExpense)
            .where(
                StudentManualExpense.student_id == auth.user.id,
                StudentManualExpense.expense_date >= start_d,
                StudentManualExpense.expense_date < end_d,
            )
            .order_by(desc(StudentManualExpense.expense_date), desc(StudentManualExpense.created_at))
        )
    ).all()

    manual_spent = 0.0
    manual_cat_totals: dict[str, float] = {}
    for e in expenses:
        amt = float(e.amount)
        manual_spent += amt
        manual_cat_totals[e.category] = round(manual_cat_totals.get(e.category, 0.0) + amt, 2)
        d_str = e.expense_date.isoformat()
        daily_totals[d_str] = round(daily_totals.get(d_str, 0.0) + amt, 2)

    sub_spent = round(sub_spent, 2)
    ind_spent = round(ind_spent, 2)
    manual_spent = round(manual_spent, 2)
    total_spent = round(sub_spent + ind_spent + manual_spent, 2)
    remaining = round(budget_amount - total_spent, 2) if budget_amount > 0 else 0.0
    pct_used = round((total_spent / budget_amount) * 100, 1) if budget_amount > 0 else 0.0

    warning_state = "NONE"
    if budget_amount > 0:
        if total_spent > budget_amount:
            warning_state = "OVER_BUDGET"
        elif pct_used >= alert_pct:
            warning_state = "NEAR_LIMIT"

    # Build daily, weekly, and category series
    daily_series = [{"date": d, "amount": amt} for d, amt in sorted(daily_totals.items())]

    week_buckets: dict[int, float] = {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0, 5: 0.0}
    for d_str, amt in daily_totals.items():
        day_num = int(d_str.split("-")[2])
        wk = min(5, ((day_num - 1) // 7) + 1)
        week_buckets[wk] = round(week_buckets[wk] + amt, 2)
    weekly_series = [{"week": f"Week {wk}", "amount": amt} for wk, amt in week_buckets.items()]

    category_breakdown = [
        {"category": "Subscriptions", "amount": sub_spent},
        {"category": "Single Meals", "amount": ind_spent},
        {"category": "External Meals", "amount": manual_cat_totals.get("EXTERNAL_MEAL", 0.0)},
        {"category": "Snacks & Tea", "amount": manual_cat_totals.get("SNACKS", 0.0)},
        {"category": "Tiffin / Other", "amount": round(manual_cat_totals.get("TIFFIN", 0.0) + manual_cat_totals.get("OTHER", 0.0), 2)},
    ]

    # 6-month trend ending at selected month
    yr_base, mo_base = start_d.year, start_d.month
    trend_start_y, trend_start_m = _shift_month(yr_base, mo_base, -5)
    trend_start_d = date(trend_start_y, trend_start_m, 1)
    trend_start_dt = datetime(trend_start_d.year, trend_start_d.month, 1, tzinfo=timezone.utc)

    trend_pays = (
        await db.scalars(
            select(Payment).where(
                Payment.student_id == auth.user.id,
                Payment.status.in_(("VERIFIED", "APPROVED")),
                Payment.verified_at.is_not(None),
                Payment.verified_at >= trend_start_dt,
                Payment.verified_at < end_dt,
            )
        )
    ).all()
    trend_exps = (
        await db.scalars(
            select(StudentManualExpense).where(
                StudentManualExpense.student_id == auth.user.id,
                StudentManualExpense.expense_date >= trend_start_d,
                StudentManualExpense.expense_date < end_d,
            )
        )
    ).all()

    monthly_map: dict[str, float] = {}
    for delta in range(-5, 1):
        ty, tm = _shift_month(yr_base, mo_base, delta)
        monthly_map[f"{ty:04d}-{tm:02d}"] = 0.0
    for p in trend_pays:
        dt = p.verified_at.date() if p.verified_at else p.created_at.date()
        mk = f"{dt.year:04d}-{dt.month:02d}"
        if mk in monthly_map:
            monthly_map[mk] = round(monthly_map[mk] + p.amount_paise / 100.0, 2)
    for e in trend_exps:
        mk = f"{e.expense_date.year:04d}-{e.expense_date.month:02d}"
        if mk in monthly_map:
            monthly_map[mk] = round(monthly_map[mk] + float(e.amount), 2)

    monthly_trend = [{"month": mk, "amount": val} for mk, val in monthly_map.items()]

    return {
        "month_key": month_key,
        "budget_amount": budget_amount,
        "alert_threshold_pct": alert_pct,
        "has_budget": budget_row is not None and budget_amount > 0,
        "subscription_spent": sub_spent,
        "individual_meal_spent": ind_spent,
        "manual_spent": manual_spent,
        "total_spent": total_spent,
        "remaining": remaining,
        "percent_used": pct_used,
        "warning_state": warning_state,
        "daily_series": daily_series,
        "weekly_series": weekly_series,
        "category_breakdown": [c for c in category_breakdown if c["amount"] > 0] or category_breakdown[:2],
        "monthly_trend": monthly_trend,
        "manual_expenses": [_serialize_expense(e) for e in expenses],
    }


@router.put("")
async def upsert_student_monthly_budget(
    payload: BudgetUpsertRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    month_key, _, _ = _month_bounds(payload.month_key)
    row = await db.scalar(
        select(StudentMonthlyBudget).where(
            StudentMonthlyBudget.student_id == auth.user.id,
            StudentMonthlyBudget.month_key == month_key,
        )
    )
    if row:
        row.budget_amount = payload.budget_amount
        row.alert_threshold_pct = payload.alert_threshold_pct
    else:
        row = StudentMonthlyBudget(
            student_id=auth.user.id,
            month_key=month_key,
            budget_amount=payload.budget_amount,
            alert_threshold_pct=payload.alert_threshold_pct,
        )
        db.add(row)
    await db.commit()
    await db.refresh(row)
    return {
        "month_key": row.month_key,
        "budget_amount": float(row.budget_amount),
        "alert_threshold_pct": row.alert_threshold_pct,
    }


@router.post("/expenses", status_code=status.HTTP_201_CREATED)
async def create_manual_expense(
    payload: ManualExpenseCreateRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cat = payload.category.upper().strip()
    if cat not in VALID_CATEGORIES:
        raise AppError("INVALID_CATEGORY", f"Category must be one of {sorted(VALID_CATEGORIES)}", status.HTTP_400_BAD_REQUEST)
    exp = StudentManualExpense(
        student_id=auth.user.id,
        expense_date=payload.expense_date,
        title=payload.title.strip(),
        category=cat,
        amount=payload.amount,
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
    )
    db.add(exp)
    await db.commit()
    await db.refresh(exp)
    return _serialize_expense(exp)


@router.patch("/expenses/{expense_id}")
async def update_manual_expense(
    expense_id: UUID,
    payload: ManualExpenseUpdateRequest,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    exp = await db.scalar(select(StudentManualExpense).where(StudentManualExpense.id == expense_id))
    if not exp:
        raise AppError("EXPENSE_NOT_FOUND", "Expense entry not found", status.HTTP_404_NOT_FOUND)
    if exp.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Cannot modify another student's budget entry", status.HTTP_403_FORBIDDEN)

    if payload.expense_date is not None:
        exp.expense_date = payload.expense_date
    if payload.title is not None:
        exp.title = payload.title.strip()
    if payload.category is not None:
        cat = payload.category.upper().strip()
        if cat not in VALID_CATEGORIES:
            raise AppError("INVALID_CATEGORY", f"Category must be one of {sorted(VALID_CATEGORIES)}", status.HTTP_400_BAD_REQUEST)
        exp.category = cat
    if payload.amount is not None:
        exp.amount = payload.amount
    if payload.notes is not None:
        exp.notes = payload.notes.strip() or None

    await db.commit()
    await db.refresh(exp)
    return _serialize_expense(exp)


@router.delete("/expenses/{expense_id}")
async def delete_manual_expense(
    expense_id: UUID,
    auth: AuthContext = Depends(require_roles("STUDENT")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    exp = await db.scalar(select(StudentManualExpense).where(StudentManualExpense.id == expense_id))
    if not exp:
        raise AppError("EXPENSE_NOT_FOUND", "Expense entry not found", status.HTTP_404_NOT_FOUND)
    if exp.student_id != auth.user.id:
        raise AppError("FORBIDDEN", "Cannot delete another student's budget entry", status.HTTP_403_FORBIDDEN)
    await db.delete(exp)
    await db.commit()
    return {"deleted": True, "id": str(expense_id)}
