"""Master v2: dynamic 3-slot daily menus, booking snapshots, kitchen status, notify-me, and atomic attendance

Revision ID: 0012_master_v2_dynamic_atomic
Revises: 0011_phases2_to_4_features
Create Date: 2026-12-29 18:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0012_master_v2_dynamic_atomic"
down_revision: Union[str, None] = "0011_phases2_to_4_features"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Owner operational kitchen controls on messes
    op.add_column(
        "messes",
        sa.Column("bookings_paused", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "messes",
        sa.Column("is_sold_out_today", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "messes",
        sa.Column("holiday_mode", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("messes", sa.Column("holiday_note", sa.String(length=255), nullable=True))

    # 2. Dynamic 3-slot daily menu fields (Draft/Publish/Closed, price, max_plates, instructions)
    op.add_column(
        "daily_menus",
        sa.Column("menu_status", sa.String(length=16), nullable=False, server_default="PUBLISHED"),
    )
    op.add_column("daily_menus", sa.Column("meal_price", sa.Numeric(precision=10, scale=2), nullable=True))
    op.add_column("daily_menus", sa.Column("max_plates", sa.Integer(), nullable=True))
    op.add_column(
        "daily_menus",
        sa.Column("booked_plates", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column("daily_menus", sa.Column("instructions", sa.String(length=300), nullable=True))
    op.add_column("daily_menus", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))

    # Cleanly backfill LUNCH -> AFTERNOON if AFTERNOON row doesn't exist yet, and sync menu_status
    op.execute(
        """
        UPDATE daily_menus AS d
        SET session_type = 'AFTERNOON'
        WHERE d.slot = 'LUNCH'
          AND d.session_type = 'MORNING'
          AND NOT EXISTS (
              SELECT 1 FROM daily_menus AS d2
              WHERE d2.mess_id = d.mess_id
                AND d2.menu_date = d.menu_date
                AND d2.session_type = 'AFTERNOON'
          )
        """
    )
    op.execute(
        """
        UPDATE daily_menus
        SET menu_status = CASE
            WHEN is_published AND is_active THEN 'PUBLISHED'
            ELSE 'DRAFT'
        END
        """
    )

    # 3. Booking snapshot immutability on individual_meal_orders
    op.add_column(
        "individual_meal_orders",
        sa.Column(
            "daily_menu_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("daily_menus.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "individual_meal_orders",
        sa.Column("booked_session_type", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "individual_meal_orders",
        sa.Column("booked_dishes_text", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "individual_meal_orders",
        sa.Column("booked_title", sa.String(length=140), nullable=True),
    )

    # 4. Student "Notify Me" opt-ins for menu publish notifications
    op.create_table(
        "menu_watch_subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "mess_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("mess_id", "user_id", name="uq_menu_watch_mess_user"),
    )
    op.create_index("ix_menu_watch_subscriptions_mess_id", "menu_watch_subscriptions", ["mess_id"])
    op.create_index("ix_menu_watch_subscriptions_user_id", "menu_watch_subscriptions", ["user_id"])

    # 5. Atomic Digital Attendance records (created strictly on redemption with DB unique constraint)
    op.create_table(
        "attendance_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "mess_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "student_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "meal_pass_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("meal_passes.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column("meal_date", sa.Date(), nullable=False),
        sa.Column("slot", sa.String(length=20), nullable=False),
        sa.Column("entitlement_type", sa.String(length=24), nullable=False),
        sa.Column("attendance_status", sa.String(length=24), nullable=False, server_default="PRESENT"),
        sa.Column("redeemed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "redeemed_by_employee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_attendance_records_mess_id", "attendance_records", ["mess_id"])
    op.create_index("ix_attendance_records_student_id", "attendance_records", ["student_id"])
    op.create_index(
        "ix_attendance_mess_date_slot",
        "attendance_records",
        ["mess_id", "meal_date", "slot"],
    )

    op.execute("ALTER TABLE attendance_records ENABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS messora_tenant_attendance_records ON attendance_records")
    op.execute(
        """
        CREATE POLICY messora_tenant_attendance_records ON attendance_records
            USING (
                current_setting('app.bypass_rls', true) = 'true'
                OR mess_id::text = current_setting('app.current_mess_id', true)
            )
            WITH CHECK (
                current_setting('app.bypass_rls', true) = 'true'
                OR mess_id::text = current_setting('app.current_mess_id', true)
            )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS messora_tenant_attendance_records ON attendance_records;")
    op.drop_index("ix_attendance_mess_date_slot", table_name="attendance_records")
    op.drop_index("ix_attendance_records_student_id", table_name="attendance_records")
    op.drop_index("ix_attendance_records_mess_id", table_name="attendance_records")
    op.drop_table("attendance_records")

    op.drop_index("ix_menu_watch_subscriptions_user_id", table_name="menu_watch_subscriptions")
    op.drop_index("ix_menu_watch_subscriptions_mess_id", table_name="menu_watch_subscriptions")
    op.drop_table("menu_watch_subscriptions")

    op.drop_column("individual_meal_orders", "booked_title")
    op.drop_column("individual_meal_orders", "booked_dishes_text")
    op.drop_column("individual_meal_orders", "booked_session_type")
    op.drop_column("individual_meal_orders", "daily_menu_id")

    op.drop_column("daily_menus", "closed_at")
    op.drop_column("daily_menus", "instructions")
    op.drop_column("daily_menus", "booked_plates")
    op.drop_column("daily_menus", "max_plates")
    op.drop_column("daily_menus", "meal_price")
    op.drop_column("daily_menus", "menu_status")

    op.drop_column("messes", "holiday_note")
    op.drop_column("messes", "holiday_mode")
    op.drop_column("messes", "is_sold_out_today")
    op.drop_column("messes", "bookings_paused")
