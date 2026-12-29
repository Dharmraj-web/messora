import asyncio
from calendar import monthrange
import csv
from datetime import date, timedelta
import io
import json
from pathlib import Path
from typing import Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import DailyMenu, IndividualMealOrder, MealPass, Mess
from app.db.session import AsyncSessionLocal
from app.services.mess_helpers import today_ist


def safe_csv_cell(val: object) -> str:
    if val is None:
        return ""
    s = str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def resolve_report_window(
    *,
    month_key: Optional[str] = None,
    period: str = "monthly",
    target_date: Optional[date] = None,
) -> tuple[date, date, str]:
    ref_day = target_date or today_ist()
    if period == "daily":
        return ref_day, ref_day, ref_day.isoformat()
    if period == "weekly":
        start = ref_day - timedelta(days=6)
        return start, ref_day, f"{start.isoformat()}_to_{ref_day.isoformat()}"

    if month_key:
        parts = month_key.strip().split("-")
        year, month = int(parts[0]), int(parts[1])
    else:
        year, month = ref_day.year, ref_day.month
    last_day = monthrange(year, month)[1]
    start = date(year, month, 1)
    end = date(year, month, last_day)
    return start, end, f"{year:04d}-{month:02d}"


async def generate_mess_menu_csv(
    db: AsyncSession,
    mess: Mess,
    *,
    month_key: Optional[str] = None,
    period: str = "monthly",
    target_date: Optional[date] = None,
) -> tuple[str, str, int, float]:
    """Generate per-mess daily/weekly/monthly menu + booking + revenue CSV without mutating or deleting history."""
    start_d, end_d, label = resolve_report_window(
        month_key=month_key,
        period=period,
        target_date=target_date,
    )

    menus = (
        await db.scalars(
            select(DailyMenu)
            .where(
                DailyMenu.mess_id == mess.id,
                DailyMenu.menu_date >= start_d,
                DailyMenu.menu_date <= end_d,
            )
            .order_by(DailyMenu.menu_date, DailyMenu.session_type, DailyMenu.slot)
        )
    ).all()

    orders = (
        await db.scalars(
            select(IndividualMealOrder).where(
                IndividualMealOrder.mess_id == mess.id,
                IndividualMealOrder.meal_date >= start_d,
                IndividualMealOrder.meal_date <= end_d,
            )
        )
    ).all()

    served_passes = (
        await db.scalars(
            select(MealPass).where(
                MealPass.mess_id == mess.id,
                MealPass.meal_date >= start_d,
                MealPass.meal_date <= end_d,
                MealPass.status == "SERVED",
            )
        )
    ).all()

    # Aggregate bookings & revenue per (meal_date, slot) or daily_menu_id
    stats_by_menu_id: dict[UUID, dict[str, float]] = {}
    stats_by_slot: dict[tuple[date, str], dict[str, float]] = {}
    for o in orders:
        bucket = (
            stats_by_menu_id.setdefault(o.daily_menu_id, {"booked": 0, "completed": 0, "cancelled": 0, "revenue": 0.0})
            if o.daily_menu_id
            else stats_by_slot.setdefault((o.meal_date, o.slot), {"booked": 0, "completed": 0, "cancelled": 0, "revenue": 0.0})
        )
        qty = int(o.quantity or 1)
        if o.order_status == "CANCELLED":
            bucket["cancelled"] += qty
        else:
            bucket["booked"] += qty
            if o.payment_status == "PAID":
                bucket["revenue"] += float(o.total_amount or 0)
            if o.order_status == "COMPLETED":
                bucket["completed"] += qty

    served_by_slot: dict[tuple[date, str], int] = {}
    for mp in served_passes:
        key = (mp.meal_date, mp.meal_slot)
        served_by_slot[key] = served_by_slot.get(key, 0) + 1

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "menu_date",
            "session_type",
            "dishes_text",
            "price",
            "opening_time",
            "closing_time",
            "menu_status",
            "max_plates",
            "booking_count",
            "completed_count",
            "cancelled_count",
            "revenue_inr",
        ]
    )

    total_rev = 0.0
    for dm in menus:
        st_id = stats_by_menu_id.get(dm.id, {"booked": 0, "completed": 0, "cancelled": 0, "revenue": 0.0})
        st_slot = stats_by_slot.get((dm.menu_date, dm.slot), {"booked": 0, "completed": 0, "cancelled": 0, "revenue": 0.0})
        booked = int(st_id["booked"] + st_slot["booked"])
        completed = max(int(st_id["completed"] + st_slot["completed"]), served_by_slot.get((dm.menu_date, dm.slot), 0))
        cancelled = int(st_id["cancelled"] + st_slot["cancelled"])
        rev = round(float(st_id["revenue"] + st_slot["revenue"]), 2)
        total_rev += rev

        row = [
            dm.menu_date.isoformat(),
            dm.session_type or dm.slot,
            dm.dishes_text or dm.items_summary,
            f"{float(dm.meal_price):.2f}" if dm.meal_price is not None else "",
            dm.opening_time or "",
            dm.closing_time or "",
            getattr(dm, "menu_status", "PUBLISHED"),
            dm.max_plates if dm.max_plates is not None else "",
            booked,
            completed,
            cancelled,
            f"{rev:.2f}",
        ]
        writer.writerow([safe_csv_cell(c) for c in row])

    filename = f"{mess.slug}-menu-report-{label}.csv"
    return filename, buf.getvalue(), len(menus), round(total_rev, 2)


async def run_monthly_csv_archival(db: AsyncSession, *, month_key: Optional[str] = None) -> dict:
    """Persist one CSV report per approved mess per month under UPLOAD_DIR/archives/."""
    settings = get_settings()
    base = Path(settings.UPLOAD_DIR).resolve() / "archives"
    base.mkdir(parents=True, exist_ok=True)

    _, _, resolved_label = resolve_report_window(month_key=month_key, period="monthly")
    messes = (await db.scalars(select(Mess).where(Mess.status == "APPROVED"))).all()

    written_files: list[dict] = []
    for mess in messes:
        filename, content, row_count, revenue = await generate_mess_menu_csv(
            db, mess, month_key=resolved_label, period="monthly"
        )
        mess_dir = base / str(mess.id)
        mess_dir.mkdir(parents=True, exist_ok=True)
        dest = mess_dir / f"{resolved_label}.csv"
        dest.write_text(content, encoding="utf-8")
        written_files.append(
            {
                "mess_id": str(mess.id),
                "mess_name": mess.name,
                "filename": filename,
                "path": str(dest),
                "menu_rows": row_count,
                "revenue_inr": revenue,
            }
        )

    return {
        "month": resolved_label,
        "archived_messes": len(written_files),
        "files": written_files,
    }


async def _cli_main() -> None:
    async with AsyncSessionLocal() as db:
        summary = await run_monthly_csv_archival(db)
        print(json.dumps(summary))


if __name__ == "__main__":
    asyncio.run(_cli_main())
