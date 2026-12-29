"""Add geolocation, diet, trust score disputes, student budgets, and notification preferences

Revision ID: 0011_phases2_to_4_features
Revises: 0010_daily_menu_sessions
Create Date: 2026-12-29 14:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0011_phases2_to_4_features"
down_revision: Union[str, None] = "0010_daily_menu_sessions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("messes", sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=True))
    op.add_column("messes", sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=True))
    op.add_column("messes", sa.Column("diet_summary", sa.String(length=16), nullable=True))
    op.add_column("messes", sa.Column("trust_score", sa.Numeric(precision=4, scale=1), nullable=True))
    op.add_column("messes", sa.Column("trust_tier", sa.String(length=32), nullable=True))

    op.create_table(
        "trust_score_disputes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("submitted_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.String(length=1000), nullable=False),
        sa.Column("evidence_summary", sa.String(length=1000), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="OPEN"),
        sa.Column("admin_resolution_note", sa.String(length=500), nullable=True),
        sa.Column("reviewed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_trust_score_disputes_mess_id", "trust_score_disputes", ["mess_id"])
    op.create_index("ix_trust_disputes_mess_status", "trust_score_disputes", ["mess_id", "status", "created_at"])

    op.create_table(
        "student_monthly_budgets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("month_key", sa.String(length=7), nullable=False),
        sa.Column("budget_amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("alert_threshold_pct", sa.Integer(), nullable=False, server_default=sa.text("80")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("student_id", "month_key", name="uq_student_budget_month"),
    )
    op.create_index("ix_student_monthly_budgets_student_id", "student_monthly_budgets", ["student_id"])

    op.create_table(
        "student_manual_expenses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("expense_date", sa.Date(), nullable=False),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False, server_default="EXTERNAL_MEAL"),
        sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("notes", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_student_expenses_date", "student_manual_expenses", ["student_id", sa.text("expense_date DESC")])

    op.create_table(
        "user_notification_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("in_app_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("email_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("push_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("expiry_reminders_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_user_notification_preferences_user_id", "user_notification_preferences", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_user_notification_preferences_user_id", table_name="user_notification_preferences")
    op.drop_table("user_notification_preferences")

    op.drop_index("ix_student_expenses_date", table_name="student_manual_expenses")
    op.drop_table("student_manual_expenses")

    op.drop_index("ix_student_monthly_budgets_student_id", table_name="student_monthly_budgets")
    op.drop_table("student_monthly_budgets")

    op.drop_index("ix_trust_disputes_mess_status", table_name="trust_score_disputes")
    op.drop_index("ix_trust_score_disputes_mess_id", table_name="trust_score_disputes")
    op.drop_table("trust_score_disputes")

    op.drop_column("messes", "trust_tier")
    op.drop_column("messes", "trust_score")
    op.drop_column("messes", "diet_summary")
    op.drop_column("messes", "longitude")
    op.drop_column("messes", "latitude")
