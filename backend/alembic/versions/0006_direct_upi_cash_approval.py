"""Add direct mess UPI fields and payment approval/UTR columns

Revision ID: 0006_direct_upi_cash_approval
Revises: 0005_email_otp_verification
Create Date: 2026-12-29 11:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_direct_upi_cash_approval"
down_revision: Union[str, None] = "0005_email_otp_verification"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("messes", sa.Column("upi_id", sa.String(length=100), nullable=True))
    op.add_column("messes", sa.Column("upi_display_name", sa.String(length=120), nullable=True))

    op.alter_column(
        "payments",
        "method",
        existing_type=sa.String(length=16),
        type_=sa.String(length=24),
        existing_nullable=False,
    )
    op.alter_column(
        "payments",
        "status",
        existing_type=sa.String(length=24),
        type_=sa.String(length=32),
        existing_nullable=False,
    )

    op.add_column("payments", sa.Column("messora_txn_ref", sa.String(length=64), nullable=True))
    op.add_column("payments", sa.Column("utr_number", sa.String(length=32), nullable=True))
    op.add_column("payments", sa.Column("reviewed_by_user_id", sa.UUID(), nullable=True))
    op.add_column("payments", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("payments", sa.Column("rejection_reason", sa.String(length=255), nullable=True))

    op.create_foreign_key(
        "fk_payments_reviewed_by_user_id",
        "payments",
        "users",
        ["reviewed_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_payments_messora_txn_ref", "payments", ["messora_txn_ref"], unique=True)
    op.create_index("ix_payments_utr_number", "payments", ["utr_number"], unique=False)
    op.create_index(
        "uq_payments_active_utr",
        "payments",
        ["utr_number"],
        unique=True,
        postgresql_where=sa.text(
            "utr_number IS NOT NULL AND status IN ('PENDING_OWNER_APPROVAL', 'APPROVED', 'VERIFIED')"
        ),
    )


def downgrade() -> None:
    op.drop_index("uq_payments_active_utr", table_name="payments")
    op.drop_index("ix_payments_utr_number", table_name="payments")
    op.drop_index("ix_payments_messora_txn_ref", table_name="payments")
    op.drop_constraint("fk_payments_reviewed_by_user_id", "payments", type_="foreignkey")

    op.drop_column("payments", "rejection_reason")
    op.drop_column("payments", "reviewed_at")
    op.drop_column("payments", "reviewed_by_user_id")
    op.drop_column("payments", "utr_number")
    op.drop_column("payments", "messora_txn_ref")

    op.alter_column(
        "payments",
        "status",
        existing_type=sa.String(length=32),
        type_=sa.String(length=24),
        existing_nullable=False,
    )
    op.alter_column(
        "payments",
        "method",
        existing_type=sa.String(length=24),
        type_=sa.String(length=16),
        existing_nullable=False,
    )

    op.drop_column("messes", "upi_display_name")
    op.drop_column("messes", "upi_id")
