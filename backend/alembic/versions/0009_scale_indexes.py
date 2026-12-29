"""Add scale-ready composite indexes for payments and email_otp_codes

Revision ID: 0009_scale_indexes
Revises: 0008_owner_upi_qr_and_notes
Create Date: 2026-12-29 14:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0009_scale_indexes"
down_revision: Union[str, None] = "0008_owner_upi_qr_and_notes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ix_notifications_recipient (recipient_user_id, read_at, created_at DESC) already exists from 0002_phases_4_to_6
    op.create_index(
        "ix_payments_mess_status_created",
        "payments",
        ["mess_id", "status", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_email_otp_codes_email_expires",
        "email_otp_codes",
        ["email", "expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_email_otp_codes_email_expires", table_name="email_otp_codes")
    op.drop_index("ix_payments_mess_status_created", table_name="payments")
