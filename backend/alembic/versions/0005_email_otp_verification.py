"""Add email_otp_codes table for backend Email OTP verification

Revision ID: 0005_email_otp_verification
Revises: 0004_google_oauth_profile
Create Date: 2026-12-29 10:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005_email_otp_verification"
down_revision: Union[str, None] = "0004_google_oauth_profile"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "email_otp_codes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("otp_hash", sa.String(length=255), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default=sa.text("5")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_email_otp_codes_email", "email_otp_codes", ["email"])
    op.create_index("ix_email_otp_codes_purpose", "email_otp_codes", ["purpose"])
    op.create_index("ix_email_otp_codes_email_created", "email_otp_codes", ["email", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_email_otp_codes_email_created", table_name="email_otp_codes")
    op.drop_index("ix_email_otp_codes_purpose", table_name="email_otp_codes")
    op.drop_index("ix_email_otp_codes_email", table_name="email_otp_codes")
    op.drop_table("email_otp_codes")
