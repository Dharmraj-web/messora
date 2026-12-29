"""Initial Phase 0 to 3 schema for Messora

Revision ID: 0001_initial_phase0_to_3
Revises:
Create Date: 2026-12-28 15:48:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_phase0_to_3"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("mobile_number", sa.String(length=20), nullable=True),
        sa.Column("username", sa.String(length=80), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("city", sa.String(length=80), nullable=True),
        sa.Column("college_name", sa.String(length=160), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_mobile_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("token_version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("mobile_number", name="uq_users_mobile_number"),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )
    op.create_index("ix_users_role", "users", ["role"])
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_mobile_number", "users", ["mobile_number"])
    op.create_index("ix_users_username", "users", ["username"])

    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"])

    op.create_table(
        "otp_verifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mobile_number", sa.String(length=20), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("otp_hash", sa.String(length=128), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default=sa.text("5")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_otp_verifications_mobile_number", "otp_verifications", ["mobile_number"])
    op.create_index("ix_otp_verifications_purpose", "otp_verifications", ["purpose"])

    op.create_table(
        "messes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("slug", sa.String(length=180), nullable=False, unique=True),
        sa.Column("category", sa.String(length=40), nullable=False, server_default="PRIVATE_STUDENT"),
        sa.Column("registered_address", sa.Text(), nullable=False),
        sa.Column("area", sa.String(length=120), nullable=False),
        sa.Column("city", sa.String(length=80), nullable=False, server_default="Shirpur"),
        sa.Column("pincode", sa.String(length=12), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("contact_phone", sa.String(length=20), nullable=False),
        sa.Column("ownership_info", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PENDING"),
        sa.Column("is_open", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_listed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("available_slots", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[\"BREAKFAST\",\"LUNCH\",\"DINNER\"]'::jsonb")),
        sa.Column("rating_avg", sa.Numeric(3, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("rating_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("admin_review_note", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_messes_owner_id", "messes", ["owner_id"])
    op.create_index("ix_messes_slug", "messes", ["slug"])
    op.create_index("ix_messes_area", "messes", ["area"])
    op.create_index("ix_messes_city", "messes", ["city"])
    op.create_index("ix_messes_status", "messes", ["status"])

    op.create_table(
        "mess_documents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("doc_type", sa.String(length=48), nullable=False, server_default="VERIFICATION"),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("file_url", sa.Text(), nullable=False),
        sa.Column("uploaded_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mess_documents_mess_id", "mess_documents", ["mess_id"])

    op.create_table(
        "mess_photos",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("photo_url", sa.Text(), nullable=False),
        sa.Column("is_cover", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("caption", sa.String(length=200), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mess_photos_mess_id", "mess_photos", ["mess_id"])

    op.create_table(
        "mess_employees",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mess_employees_mess_id", "mess_employees", ["mess_id"])
    op.create_index("ix_mess_employees_user_id", "mess_employees", ["user_id"])

    op.create_table(
        "employee_permissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("employee_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mess_employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("permission", sa.String(length=48), nullable=False),
        sa.Column("granted_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("employee_id", "permission", name="uq_employee_permission"),
    )
    op.create_index("ix_employee_permissions_employee_id", "employee_permissions", ["employee_id"])
    op.create_index("ix_employee_permissions_mess_id", "employee_permissions", ["mess_id"])

    op.create_table(
        "mess_change_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PENDING"),
        sa.Column("old_values", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("new_values", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("reviewed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mess_change_requests_mess_id", "mess_change_requests", ["mess_id"])
    op.create_index("ix_mess_change_requests_status", "mess_change_requests", ["status"])

    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=True),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_role", sa.String(length=32), nullable=False),
        sa.Column("actor_name", sa.String(length=120), nullable=False),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=80), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("before_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_audit_logs_mess_id", "audit_logs", ["mess_id"])
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"])
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
    op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])

    op.create_table(
        "meal_schedules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("slot", sa.String(length=20), nullable=False),
        sa.Column("is_served", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("start_time", sa.String(length=10), nullable=False, server_default="12:00"),
        sa.Column("end_time", sa.String(length=10), nullable=False, server_default="14:30"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("mess_id", "slot", name="uq_meal_schedule_mess_slot"),
    )
    op.create_index("ix_meal_schedules_mess_id", "meal_schedules", ["mess_id"])

    op.create_table(
        "menu_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
        sa.Column("slot", sa.String(length=20), nullable=False, server_default="LUNCH"),
        sa.Column("diet_type", sa.String(length=16), nullable=False, server_default="VEG"),
        sa.Column("image_url", sa.Text(), nullable=True),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_menu_items_mess_id", "menu_items", ["mess_id"])

    op.create_table(
        "daily_menus",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("menu_date", sa.Date(), nullable=False),
        sa.Column("slot", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=140), nullable=False),
        sa.Column("items_summary", sa.Text(), nullable=False),
        sa.Column("item_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("mess_id", "menu_date", "slot", name="uq_daily_menu_mess_date_slot"),
    )
    op.create_index("ix_daily_menus_mess_id", "daily_menus", ["mess_id"])
    op.create_index("ix_daily_menus_menu_date", "daily_menus", ["menu_date"])

    op.create_table(
        "individual_meal_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("slot", sa.String(length=20), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("price", sa.Numeric(10, 2), nullable=False, server_default=sa.text("0.00")),
        sa.Column("daily_limit", sa.Integer(), nullable=True),
        sa.Column("cutoff_time", sa.String(length=10), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("mess_id", "slot", name="uq_ind_meal_cfg_mess_slot"),
    )
    op.create_index("ix_individual_meal_configs_mess_id", "individual_meal_configs", ["mess_id"])

    op.create_table(
        "subscription_plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("plan_type", sa.String(length=24), nullable=False, server_default="CALENDAR"),
        sa.Column("duration_days", sa.Integer(), nullable=False, server_default=sa.text("30")),
        sa.Column("total_meals", sa.Integer(), nullable=True),
        sa.Column("included_slots", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[\"LUNCH\",\"DINNER\"]'::jsonb")),
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_subscription_plans_mess_id", "subscription_plans", ["mess_id"])

    op.create_table(
        "mess_policies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("policy_type", sa.String(length=32), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("cancellation_allowed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("cancellation_deadline_hours", sa.Integer(), nullable=False, server_default=sa.text("2")),
        sa.Column("refund_rule", sa.String(length=32), nullable=False, server_default="FULL_REFUND"),
        sa.Column("refund_percentage", sa.Integer(), nullable=False, server_default=sa.text("100")),
        sa.Column("carry_forward_allowed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("pause_allowed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("extension_allowed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("custom_terms", sa.Text(), nullable=True),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("mess_id", "policy_type", "version_number", name="uq_mess_policy_version"),
    )
    op.create_index("ix_mess_policies_mess_id", "mess_policies", ["mess_id"])
    op.create_index("ix_mess_policies_policy_type", "mess_policies", ["policy_type"])
    op.create_index("ix_mess_policies_is_current", "mess_policies", ["is_current"])

    op.create_table(
        "mess_students",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("mobile_number", sa.String(length=20), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("plan_notes", sa.String(length=255), nullable=True),
        sa.Column("enrollment_source", sa.String(length=24), nullable=False, server_default="OFFLINE_ADDED"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="ACTIVE"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("added_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("mess_id", "mobile_number", name="uq_mess_student_mobile"),
    )
    op.create_index("ix_mess_students_mess_id", "mess_students", ["mess_id"])
    op.create_index("ix_mess_students_user_id", "mess_students", ["user_id"])
    op.create_index("ix_mess_students_mobile_number", "mess_students", ["mobile_number"])

    op.create_table(
        "policy_acceptances",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("policy_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mess_policies.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("policy_type", sa.String(length=32), nullable=False),
        sa.Column("policy_version", sa.Integer(), nullable=False),
        sa.Column("policy_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_policy_acceptances_user_id", "policy_acceptances", ["user_id"])
    op.create_index("ix_policy_acceptances_mess_id", "policy_acceptances", ["mess_id"])

    op.create_table(
        "individual_meal_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("order_code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("student_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("policy_acceptance_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("policy_acceptances.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("meal_date", sa.Date(), nullable=False),
        sa.Column("slot", sa.String(length=20), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("unit_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("total_amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("payment_status", sa.String(length=24), nullable=False, server_default="UNPAID"),
        sa.Column("order_status", sa.String(length=32), nullable=False, server_default="PENDING_PAYMENT"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_individual_meal_orders_order_code", "individual_meal_orders", ["order_code"])
    op.create_index("ix_individual_meal_orders_mess_id", "individual_meal_orders", ["mess_id"])
    op.create_index("ix_individual_meal_orders_student_id", "individual_meal_orders", ["student_id"])
    op.create_index("ix_individual_meal_orders_meal_date", "individual_meal_orders", ["meal_date"])
    op.create_index("ix_individual_meal_orders_payment_status", "individual_meal_orders", ["payment_status"])
    op.create_index("ix_individual_meal_orders_order_status", "individual_meal_orders", ["order_status"])


def downgrade() -> None:
    op.drop_table("individual_meal_orders")
    op.drop_table("policy_acceptances")
    op.drop_table("mess_students")
    op.drop_table("mess_policies")
    op.drop_table("subscription_plans")
    op.drop_table("individual_meal_configs")
    op.drop_table("daily_menus")
    op.drop_table("menu_items")
    op.drop_table("meal_schedules")
    op.drop_table("audit_logs")
    op.drop_table("mess_change_requests")
    op.drop_table("employee_permissions")
    op.drop_table("mess_employees")
    op.drop_table("mess_photos")
    op.drop_table("mess_documents")
    op.drop_table("messes")
    op.drop_table("otp_verifications")
    op.drop_table("refresh_tokens")
    op.drop_table("users")
