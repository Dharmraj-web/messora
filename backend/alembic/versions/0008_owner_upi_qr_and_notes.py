"""Add owner UPI QR, bank details, and student note/owner message columns

Revision ID: 0008_owner_upi_qr_and_notes
Revises: 0007_razorpay_route_settlements
Create Date: 2026-12-29 13:32:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008_owner_upi_qr_and_notes"
down_revision: Union[str, None] = "0007_razorpay_route_settlements"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("messes", sa.Column("upi_qr_url", sa.String(length=500), nullable=True))
    op.add_column("messes", sa.Column("bank_account_holder", sa.String(length=120), nullable=True))
    op.add_column("messes", sa.Column("bank_name", sa.String(length=120), nullable=True))
    op.add_column("messes", sa.Column("bank_account_number", sa.String(length=64), nullable=True))
    op.add_column("messes", sa.Column("bank_ifsc", sa.String(length=20), nullable=True))

    op.alter_column(
        "payments",
        "utr_number",
        existing_type=sa.String(length=32),
        type_=sa.String(length=64),
        existing_nullable=True,
    )
    op.add_column("payments", sa.Column("student_note", sa.String(length=300), nullable=True))
    op.add_column("payments", sa.Column("owner_message", sa.String(length=300), nullable=True))


def downgrade() -> None:
    op.drop_column("payments", "owner_message")
    op.drop_column("payments", "student_note")
    op.alter_column(
        "payments",
        "utr_number",
        existing_type=sa.String(length=64),
        type_=sa.String(length=32),
        existing_nullable=True,
    )

    op.drop_column("messes", "bank_ifsc")
    op.drop_column("messes", "bank_account_number")
    op.drop_column("messes", "bank_name")
    op.drop_column("messes", "bank_account_holder")
    op.drop_column("messes", "upi_qr_url")
