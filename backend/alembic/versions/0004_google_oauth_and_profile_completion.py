"""Google OAuth 2.0 + PKCE columns, partial unique indexes, and profile completion

Revision ID: 0004_google_oauth_and_profile_completion
Revises: 0003_phase7_rls_and_media
Create Date: 2026-12-29 09:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_google_oauth_profile"
down_revision: Union[str, None] = "0003_phase7_rls_and_media"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("google_sub", sa.String(length=255), nullable=True))
    op.add_column(
        "users",
        sa.Column("auth_provider", sa.String(length=20), nullable=False, server_default="LOCAL"),
    )
    op.add_column(
        "users",
        sa.Column("is_email_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "users",
        sa.Column("profile_completed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )

    op.alter_column("users", "password_hash", existing_type=sa.String(length=255), nullable=True)
    op.alter_column("users", "mobile_number", existing_type=sa.String(length=20), nullable=True)

    op.drop_constraint("uq_users_mobile_number", "users", type_="unique")
    op.create_index(
        "uq_users_mobile_not_null",
        "users",
        ["mobile_number"],
        unique=True,
        postgresql_where=sa.text("mobile_number IS NOT NULL"),
    )
    op.create_index(
        "uq_users_google_sub_not_null",
        "users",
        ["google_sub"],
        unique=True,
        postgresql_where=sa.text("google_sub IS NOT NULL"),
    )

    op.create_index("ix_mess_students_mess_email", "mess_students", ["mess_id", "email"])


def downgrade() -> None:
    op.drop_index("ix_mess_students_mess_email", table_name="mess_students")
    op.drop_index("uq_users_google_sub_not_null", table_name="users")
    op.drop_index("uq_users_mobile_not_null", table_name="users")
    op.create_unique_constraint("uq_users_mobile_number", "users", ["mobile_number"])

    op.alter_column("users", "password_hash", existing_type=sa.String(length=255), nullable=False)
    op.drop_column("users", "profile_completed")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "is_email_verified")
    op.drop_column("users", "auth_provider")
    op.drop_column("users", "google_sub")
