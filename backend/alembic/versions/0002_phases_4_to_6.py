"""Phases 4 to 6 schema: subscriptions, payments, meal passes, reviews, complaints, notifications

Revision ID: 0002_phases_4_to_6
Revises: 0001_initial_phase0_to_3
Create Date: 2026-12-28 16:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_phases_4_to_6"
down_revision: Union[str, None] = "0001_initial_phase0_to_3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("messes", sa.Column("rating_food_avg", sa.Numeric(3, 2), nullable=False, server_default=sa.text("0.00")))
    op.add_column("messes", sa.Column("rating_cleanliness_avg", sa.Numeric(3, 2), nullable=False, server_default=sa.text("0.00")))
    op.add_column("messes", sa.Column("rating_service_avg", sa.Numeric(3, 2), nullable=False, server_default=sa.text("0.00")))
    op.add_column("messes", sa.Column("rating_value_avg", sa.Numeric(3, 2), nullable=False, server_default=sa.text("0.00")))

    op.create_table(
        "subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("subscription_plans.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("policy_acceptance_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("policy_acceptances.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("request_status", sa.String(length=24), nullable=False, server_default="PENDING_APPROVAL"),
        sa.Column("payment_status", sa.String(length=24), nullable=False, server_default="UNPAID"),
        sa.Column("subscription_status", sa.String(length=24), nullable=False, server_default="INACTIVE"),
        sa.Column("payment_method_choice", sa.String(length=16), nullable=True),
        sa.Column("plan_type", sa.String(length=24), nullable=False),
        sa.Column("included_slots", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("preferred_start_date", sa.Date(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("total_meals", sa.Integer(), nullable=True),
        sa.Column("remaining_meals", sa.Integer(), nullable=True),
        sa.Column("approved_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
        sa.Column("refund_amount_paise", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_subscriptions_mess_req", "subscriptions", ["mess_id", "request_status"])
    op.create_index("ix_subscriptions_mess_sub", "subscriptions", ["mess_id", "subscription_status"])
    op.create_index("ix_subscriptions_student_sub", "subscriptions", ["student_id", "subscription_status"])

    op.create_table(
        "payments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("target_type", sa.String(length=24), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="INITIATED"),
        sa.Column("gateway_provider", sa.String(length=24), nullable=False, server_default="NONE"),
        sa.Column("gateway_order_id", sa.String(length=120), nullable=True, unique=True),
        sa.Column("gateway_payment_id", sa.String(length=120), nullable=True, unique=True),
        sa.Column("gateway_signature", sa.String(length=256), nullable=True),
        sa.Column("confirmed_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confirmed_by_role", sa.String(length=32), nullable=True),
        sa.Column("receipt_number", sa.String(length=48), nullable=True, unique=True),
        sa.Column("receipt_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_payments_mess_created", "payments", ["mess_id", sa.text("created_at DESC")])
    op.create_index("ix_payments_student_created", "payments", ["student_id", sa.text("created_at DESC")])
    op.create_index("ix_payments_target", "payments", ["target_type", "target_id"])

    op.create_table(
        "meal_passes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("entitlement_type", sa.String(length=24), nullable=False),
        sa.Column("subscription_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("subscriptions.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("individual_order_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("individual_meal_orders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("meal_date", sa.Date(), nullable=False),
        sa.Column("meal_slot", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="RESERVED"),
        sa.Column("pass_secret", sa.String(length=64), nullable=False),
        sa.Column("fallback_code", sa.String(length=6), nullable=False),
        sa.Column("verified_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("served_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("served_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_meal_passes_mess_slot_status", "meal_passes", ["mess_id", "meal_date", "meal_slot", "status"])
    op.create_index("ix_meal_passes_student_date", "meal_passes", ["student_id", sa.text("meal_date DESC")])
    op.create_index("ix_meal_passes_mess_fallback", "meal_passes", ["mess_id", "fallback_code", "status"])
    op.create_index(
        "uq_active_sub_meal_pass",
        "meal_passes",
        ["subscription_id", "meal_date", "meal_slot"],
        unique=True,
        postgresql_where=sa.text("subscription_id IS NOT NULL AND status NOT IN ('CANCELLED', 'EXPIRED')"),
    )
    op.create_index(
        "uq_active_fallback_code_slot",
        "meal_passes",
        ["mess_id", "meal_date", "meal_slot", "fallback_code"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('CANCELLED', 'EXPIRED')"),
    )

    op.create_table(
        "reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("first_verified_pass_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("meal_passes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("overall_rating", sa.Numeric(2, 1), nullable=False),
        sa.Column("food_quality", sa.Integer(), nullable=False),
        sa.Column("cleanliness", sa.Integer(), nullable=False),
        sa.Column("service", sa.Integer(), nullable=False),
        sa.Column("value_for_money", sa.Integer(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("suggestions", sa.Text(), nullable=True),
        sa.Column("photo_urls", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("owner_reply", sa.Text(), nullable=True),
        sa.Column("owner_replied_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("owner_replied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_moderated_hidden", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("moderation_reason", sa.Text(), nullable=True),
        sa.Column("moderated_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("moderated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("mess_id", "student_id", name="uq_review_mess_student"),
    )
    op.create_index("ix_reviews_mess_id", "reviews", ["mess_id"])
    op.create_index("ix_reviews_student_id", "reviews", ["student_id"])

    op.create_table(
        "review_rating_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("review_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("previous_ratings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("new_ratings_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("update_explanation", sa.Text(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_review_rating_history_review_id", "review_rating_history", ["review_id"])
    op.create_index("ix_review_rating_history_mess_id", "review_rating_history", ["mess_id"])

    op.create_table(
        "complaints",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="SUBMITTED"),
        sa.Column("owner_response", sa.Text(), nullable=True),
        sa.Column("responded_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_complaints_mess_status", "complaints", ["mess_id", "status", sa.text("created_at DESC")])
    op.create_index("ix_complaints_student", "complaints", ["student_id", sa.text("created_at DESC")])

    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("recipient_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("action_url", sa.String(length=255), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_notifications_recipient", "notifications", ["recipient_user_id", "read_at", sa.text("created_at DESC")])

    op.create_table(
        "push_subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False, unique=True),
        sa.Column("p256dh", sa.Text(), nullable=False),
        sa.Column("auth", sa.Text(), nullable=False),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_push_subscriptions_user_id", "push_subscriptions", ["user_id"])

    op.create_table(
        "expiry_reminder_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("subscription_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("subscriptions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reminder_window", sa.String(length=8), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("subscription_id", "reminder_window", name="uq_sub_reminder_window"),
    )


def downgrade() -> None:
    op.drop_table("expiry_reminder_log")
    op.drop_table("push_subscriptions")
    op.drop_table("notifications")
    op.drop_table("complaints")
    op.drop_table("review_rating_history")
    op.drop_table("reviews")
    op.drop_table("meal_passes")
    op.drop_table("payments")
    op.drop_table("subscriptions")
    op.drop_column("messes", "rating_value_avg")
    op.drop_column("messes", "rating_service_avg")
    op.drop_column("messes", "rating_cleanliness_avg")
    op.drop_column("messes", "rating_food_avg")
