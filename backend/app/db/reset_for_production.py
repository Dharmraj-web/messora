"""Safe CLI utility to wipe all development/test records for a clean production database.

Usage:
    python -m app.db.reset_for_production --confirm-wipe
    python -m app.db.reset_for_production --confirm-wipe --keep-super-admins
"""

import argparse
import asyncio
import sys

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AttendanceRecord,
    AuditLog,
    Complaint,
    DailyMenu,
    EmailOtpCode,
    EmployeePermission,
    ExpiryReminderLog,
    IndividualMealConfig,
    IndividualMealOrder,
    MealPass,
    MealSchedule,
    MediaAsset,
    MenuItem,
    MenuWatchSubscription,
    Mess,
    MessChangeRequest,
    MessDocument,
    MessEmployee,
    MessPhoto,
    MessPolicy,
    MessStudent,
    Notification,
    OtpVerification,
    Payment,
    PolicyAcceptance,
    ProUpgradeRequest,
    PushSubscription,
    RefreshToken,
    Review,
    ReviewRatingHistory,
    StudentManualExpense,
    StudentMonthlyBudget,
    Subscription,
    SubscriptionPlan,
    TrustScoreDispute,
    User,
    UserNotificationPreference,
)
from app.db.rls import set_rls_context
from app.db.session import AsyncSessionLocal

WIPE_ORDER_MODELS = [
    ("notifications", Notification),
    ("expiry_reminder_logs", ExpiryReminderLog),
    ("audit_logs", AuditLog),
    ("attendance_records", AttendanceRecord),
    ("meal_passes", MealPass),
    ("review_rating_history", ReviewRatingHistory),
    ("reviews", Review),
    ("complaints", Complaint),
    ("payments", Payment),
    ("individual_meal_orders", IndividualMealOrder),
    ("subscriptions", Subscription),
    ("policy_acceptances", PolicyAcceptance),
    ("menu_watch_subscriptions", MenuWatchSubscription),
    ("daily_menus", DailyMenu),
    ("menu_items", MenuItem),
    ("individual_meal_configs", IndividualMealConfig),
    ("meal_schedules", MealSchedule),
    ("subscription_plans", SubscriptionPlan),
    ("mess_policies", MessPolicy),
    ("student_manual_expenses", StudentManualExpense),
    ("student_monthly_budgets", StudentMonthlyBudget),
    ("pro_upgrade_requests", ProUpgradeRequest),
    ("trust_score_disputes", TrustScoreDispute),
    ("mess_change_requests", MessChangeRequest),
    ("mess_documents", MessDocument),
    ("mess_photos", MessPhoto),
    ("employee_permissions", EmployeePermission),
    ("mess_employees", MessEmployee),
    ("mess_students", MessStudent),
    ("messes", Mess),
    ("media_assets", MediaAsset),
    ("push_subscriptions", PushSubscription),
    ("user_notification_preferences", UserNotificationPreference),
    ("refresh_tokens", RefreshToken),
    ("email_otp_codes", EmailOtpCode),
    ("otp_verifications", OtpVerification),
]


async def _collect_counts(db: AsyncSession) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name, model in WIPE_ORDER_MODELS:
        counts[name] = int((await db.scalar(select(func.count(model.id)))) or 0)
    counts["users_non_admin"] = int(
        (await db.scalar(select(func.count(User.id)).where(User.role != "SUPER_ADMIN"))) or 0
    )
    counts["users_total"] = int((await db.scalar(select(func.count(User.id)))) or 0)
    return counts


async def reset_database_for_production(
    db: AsyncSession,
    *,
    confirm_wipe: bool,
    keep_super_admins: bool = False,
) -> dict:
    if not confirm_wipe:
        raise RuntimeError(
            "Refusing to wipe database without explicit --confirm-wipe flag."
        )

    await set_rls_context(db, bypass=True)
    before = await _collect_counts(db)

    for _name, model in WIPE_ORDER_MODELS:
        await db.execute(delete(model))

    if keep_super_admins:
        await db.execute(delete(User).where(User.role != "SUPER_ADMIN"))
    else:
        await db.execute(delete(User))

    await db.commit()
    after = await _collect_counts(db)
    return {"before": before, "after": after}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Wipe test/demo Messora data safely before production launch."
    )
    parser.add_argument(
        "--confirm-wipe",
        action="store_true",
        help="Required confirmation flag to delete transactional and demo records.",
    )
    parser.add_argument(
        "--keep-super-admins",
        action="store_true",
        help="Preserve existing SUPER_ADMIN user accounts while wiping everything else.",
    )
    args = parser.parse_args(argv)
    if not args.confirm_wipe:
        print(
            "ABORTED: Pass --confirm-wipe to explicitly wipe test data. Nothing was deleted.",
            file=sys.stderr,
        )
        return 2

    async def _run() -> None:
        async with AsyncSessionLocal() as db:
            summary = await reset_database_for_production(
                db,
                confirm_wipe=True,
                keep_super_admins=args.keep_super_admins,
            )
            print("=== Production Wipe Summary (Before -> After) ===")
            for key in summary["before"]:
                print(f"  {key:32s}: {summary['before'][key]} -> {summary['after'][key]}")
            print(
                f"Verified clean state: messes={summary['after']['messes']}, "
                f"non_admin_users={summary['after']['users_non_admin']}, "
                f"total_users={summary['after']['users_total']}"
            )

    asyncio.run(_run())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
