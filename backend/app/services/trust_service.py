from datetime import timedelta
from decimal import Decimal
from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Complaint,
    DailyMenu,
    IndividualMealOrder,
    MealPass,
    Mess,
    MessDocument,
    MessPolicy,
    Review,
    User,
)
from app.services.mess_helpers import today_ist


def _tier_for_score(score: float) -> str:
    if score >= 85.0:
        return "EXCELLENT"
    if score >= 70.0:
        return "HIGH"
    if score >= 50.0:
        return "MODERATE"
    return "DEVELOPING"


async def compute_mess_trust_profile(
    db: AsyncSession,
    mess: Mess,
    *,
    persist: bool = False,
) -> dict:
    """Compute an auditable, real-DB-signal Messora Trust Score (no paid boosts, honest insufficient-data state)."""
    today = today_ist()
    since_60 = today - timedelta(days=60)
    since_7 = today - timedelta(days=7)

    owner = await db.scalar(select(User).where(User.id == mess.owner_id))
    doc_count = (
        await db.scalar(select(func.count(MessDocument.id)).where(MessDocument.mess_id == mess.id))
        or 0
    )
    verified_reviews = (
        await db.scalar(
            select(func.count(Review.id)).where(
                Review.mess_id == mess.id, Review.is_moderated_hidden.is_(False)
            )
        )
        or 0
    )

    total_complaints = (
        await db.scalar(select(func.count(Complaint.id)).where(Complaint.mess_id == mess.id))
        or 0
    )
    resolved_complaints = (
        await db.scalar(
            select(func.count(Complaint.id)).where(
                Complaint.mess_id == mess.id, Complaint.status.in_(("RESOLVED", "CLOSED"))
            )
        )
        or 0
    )

    served_passes = (
        await db.scalar(
            select(func.count(MealPass.id)).where(
                MealPass.mess_id == mess.id,
                MealPass.meal_date >= since_60,
                MealPass.status == "SERVED",
            )
        )
        or 0
    )
    cancelled_orders = (
        await db.scalar(
            select(func.count(IndividualMealOrder.id)).where(
                IndividualMealOrder.mess_id == mess.id,
                IndividualMealOrder.meal_date >= since_60,
                IndividualMealOrder.order_status == "CANCELLED",
            )
        )
        or 0
    )

    recent_daily_menus = (
        await db.scalar(
            select(func.count(DailyMenu.id)).where(
                DailyMenu.mess_id == mess.id,
                DailyMenu.menu_date >= since_7,
                DailyMenu.is_published.is_(True),
            )
        )
        or 0
    )
    policy_count = (
        await db.scalar(
            select(func.count(MessPolicy.id)).where(
                MessPolicy.mess_id == mess.id, MessPolicy.is_current.is_(True)
            )
        )
        or 0
    )

    signals = {
        "mess_approved": mess.status == "APPROVED",
        "owner_verified": bool(owner and (owner.is_email_verified or owner.is_mobile_verified)),
        "documents_count": int(doc_count),
        "payment_ready": bool(mess.upi_id or mess.upi_qr_url or mess.payout_status == "VERIFIED"),
        "verified_review_count": int(verified_reviews),
        "rating_avg": float(mess.rating_avg or 0),
        "total_complaints": int(total_complaints),
        "resolved_complaints": int(resolved_complaints),
        "served_passes_60d": int(served_passes),
        "cancelled_orders_60d": int(cancelled_orders),
        "recent_daily_menus_7d": int(recent_daily_menus),
        "current_policies_count": int(policy_count),
    }

    has_enough_data = (
        mess.status == "APPROVED" and (int(verified_reviews) >= 3 or int(served_passes) >= 5)
    )

    if not has_enough_data:
        if persist:
            mess.trust_score = None
            mess.trust_tier = "INSUFFICIENT_DATA"
        return {
            "mess_id": str(mess.id),
            "mess_name": mess.name,
            "status": "INSUFFICIENT_DATA",
            "label": "Not enough data",
            "score": None,
            "tier": "INSUFFICIENT_DATA",
            "components": [],
            "signals": signals,
            "requirements_note": "Requires Super Admin approval plus at least 3 verified reviews or 5 served meal passes.",
            "transparency_note": "Messora Trust Score is calculated strictly from verified platform activity and cannot be boosted via payments.",
        }

    # 1. Verified Standing (max 25)
    standing = 10.0  # APPROVED
    if signals["owner_verified"]:
        standing += 5.0
    if doc_count >= 1:
        standing += 5.0
    if signals["payment_ready"]:
        standing += 5.0

    # 2. Verified Review Quality & Volume (max 30) — Bayesian dampened
    n_rev = int(verified_reviews)
    r_avg = float(mess.rating_avg or 0)
    bayesian_rating = ((r_avg * min(n_rev, 10)) + (3.6 * 3.0)) / (min(n_rev, 10) + 3.0)
    review_pts = round(max(0.0, min(30.0, (bayesian_rating / 5.0) * 30.0)), 1)

    # 3. Complaint Resolution (max 20)
    if total_complaints == 0:
        complaint_pts = 20.0
    else:
        complaint_pts = round((resolved_complaints / total_complaints) * 20.0, 1)

    # 4. Fulfilment Consistency (max 15)
    denom = max(1, served_passes + cancelled_orders)
    fulfilment_pts = round((served_passes / denom) * 15.0, 1)

    # 5. Operational Hygiene & Transparency (max 10)
    hygiene = 0.0
    if policy_count >= 2:
        hygiene += 5.0
    elif policy_count == 1:
        hygiene += 2.5
    if recent_daily_menus >= 1:
        hygiene += 5.0

    total = round(min(100.0, standing + review_pts + complaint_pts + fulfilment_pts + hygiene), 1)
    tier = _tier_for_score(total)

    if persist:
        mess.trust_score = Decimal(str(total))
        mess.trust_tier = tier

    return {
        "mess_id": str(mess.id),
        "mess_name": mess.name,
        "status": "SCORED",
        "label": f"{total:.0f}/100 ({tier.title()})",
        "score": total,
        "tier": tier,
        "components": [
            {"key": "verified_standing", "label": "Owner & Mess Verification", "score": standing, "max": 25},
            {"key": "review_quality", "label": "Verified Student Reviews", "score": review_pts, "max": 30},
            {"key": "complaint_resolution", "label": "Complaint Resolution", "score": complaint_pts, "max": 20},
            {"key": "fulfilment_consistency", "label": "Meal Fulfilment Consistency", "score": fulfilment_pts, "max": 15},
            {"key": "operational_hygiene", "label": "Live Menus & Policy Transparency", "score": hygiene, "max": 10},
        ],
        "signals": signals,
        "requirements_note": None,
        "transparency_note": "Messora Trust Score is calculated strictly from verified platform activity and cannot be boosted via payments.",
    }
