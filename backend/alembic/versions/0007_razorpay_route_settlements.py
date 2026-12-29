"""Add Razorpay Route split settlement fields on messes and payments

Revision ID: 0007_razorpay_route_settlements
Revises: 0006_direct_upi_cash_approval
Create Date: 2026-12-29 11:32:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_razorpay_route_settlements"
down_revision: Union[str, None] = "0006_direct_upi_cash_approval"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "messes",
        sa.Column("payout_mode", sa.String(length=32), nullable=False, server_default=sa.text("'LEDGER_MANUAL'")),
    )
    op.add_column("messes", sa.Column("razorpay_account_id", sa.String(length=64), nullable=True))
    op.add_column(
        "messes",
        sa.Column("payout_status", sa.String(length=32), nullable=False, server_default=sa.text("'PENDING_SETUP'")),
    )
    op.add_column("messes", sa.Column("settlement_bank_ref", sa.String(length=120), nullable=True))
    op.create_index("ix_messes_razorpay_account_id", "messes", ["razorpay_account_id"], unique=False)

    op.add_column("payments", sa.Column("razorpay_order_id", sa.String(length=64), nullable=True))
    op.add_column("payments", sa.Column("razorpay_payment_id", sa.String(length=64), nullable=True))
    op.add_column("payments", sa.Column("razorpay_transfer_id", sa.String(length=64), nullable=True))
    op.add_column(
        "payments",
        sa.Column("platform_fee_paise", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.add_column(
        "payments",
        sa.Column("mess_share_paise", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_index("ix_payments_razorpay_order_id", "payments", ["razorpay_order_id"], unique=True)
    op.create_index("ix_payments_razorpay_payment_id", "payments", ["razorpay_payment_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_payments_razorpay_payment_id", table_name="payments")
    op.drop_index("ix_payments_razorpay_order_id", table_name="payments")
    op.drop_column("payments", "mess_share_paise")
    op.drop_column("payments", "platform_fee_paise")
    op.drop_column("payments", "razorpay_transfer_id")
    op.drop_column("payments", "razorpay_payment_id")
    op.drop_column("payments", "razorpay_order_id")

    op.drop_index("ix_messes_razorpay_account_id", table_name="messes")
    op.drop_column("messes", "settlement_bank_ref")
    op.drop_column("messes", "payout_status")
    op.drop_column("messes", "razorpay_account_id")
    op.drop_column("messes", "payout_mode")
