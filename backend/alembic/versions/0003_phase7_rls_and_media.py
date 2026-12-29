"""Phase 7: media_assets table and PostgreSQL Row-Level Security (RLS) defense-in-depth

Revision ID: 0003_phase7_rls_and_media
Revises: 0002_phases_4_to_6
Create Date: 2026-12-28 16:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_phase7_rls_and_media"
down_revision: Union[str, None] = "0002_phases_4_to_6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_RLS_TABLES = [
    "mess_employees",
    "employee_permissions",
    "mess_students",
    "individual_meal_configs",
    "subscription_plans",
    "mess_policies",
    "subscriptions",
    "individual_meal_orders",
    "payments",
    "meal_passes",
    "complaints",
]


def upgrade() -> None:
    op.create_table(
        "media_assets",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("mess_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("messes.id", ondelete="CASCADE"), nullable=True),
        sa.Column("uploaded_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("scope", sa.String(length=16), nullable=False, server_default="PUBLIC"),
        sa.Column("object_key", sa.Text(), nullable=False, unique=True),
        sa.Column("public_url", sa.Text(), nullable=True),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("mime_type", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_media_assets_mess_id", "media_assets", ["mess_id"])
    op.create_index("ix_media_assets_mess_sha", "media_assets", ["mess_id", "sha256_hex"])

    for table in TENANT_RLS_TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY;')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY;')
        op.execute(
            f'''
            CREATE POLICY "{table}_tenant_isolation" ON "{table}"
            USING (
                coalesce(nullif(current_setting('app.bypass_rls', true), ''), 'true') = 'true'
                OR mess_id::text = nullif(current_setting('app.current_mess_id', true), '')
            )
            WITH CHECK (
                coalesce(nullif(current_setting('app.bypass_rls', true), ''), 'true') = 'true'
                OR mess_id::text = nullif(current_setting('app.current_mess_id', true), '')
            );
            '''
        )


def downgrade() -> None:
    for table in reversed(TENANT_RLS_TABLES):
        op.execute(f'DROP POLICY IF EXISTS "{table}_tenant_isolation" ON "{table}";')
        op.execute(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY;')
        op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY;')

    op.drop_table("media_assets")
