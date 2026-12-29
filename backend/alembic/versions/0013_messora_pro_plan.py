"""Add Messora Pro Plan columns and pro_upgrade_requests table.

Revision ID: 0013_messora_pro_plan
Revises: 0012_master_v2_dynamic_atomic
Create Date: 2026-12-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013_messora_pro_plan"
down_revision: Union[str, None] = "0012_master_v2_dynamic_atomic"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Messes Pro Plan metadata
    op.add_column(
        "messes",
        sa.Column("plan_tier", sa.String(length=16), nullable=False, server_default="FREE"),
    )
    op.add_column(
        "messes",
        sa.Column("billing_cycle", sa.String(length=16), nullable=True),
    )
    op.add_column(
        "messes",
        sa.Column("plan_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "messes",
        sa.Column("plan_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_messes_plan_tier", "messes", ["plan_tier"])

    # 2. Pro Upgrade Requests table
    op.create_table(
        "pro_upgrade_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "mess_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("messes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "requested_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("billing_cycle", sa.String(length=16), nullable=False),
        sa.Column("quoted_amount_inr", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="PENDING"),
        sa.Column("payment_reference", sa.String(length=120), nullable=True),
        sa.Column("owner_note", sa.String(length=300), nullable=True),
        sa.Column("admin_note", sa.String(length=300), nullable=True),
        sa.Column(
            "reviewed_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_pro_upgrade_requests_mess_status", "pro_upgrade_requests", ["mess_id", "status", "created_at"])

    # 3. PostgreSQL RLS tenant isolation for pro_upgrade_requests
    op.execute("ALTER TABLE pro_upgrade_requests ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE pro_upgrade_requests FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS messora_pro_upgrade_requests_isolation ON pro_upgrade_requests")
    op.execute(
        """
        CREATE POLICY messora_pro_upgrade_requests_isolation ON pro_upgrade_requests
        USING (
            coalesce(nullif(current_setting('app.bypass_rls', true), ''), 'true') = 'true'
            OR mess_id::text = NULLIF(current_setting('app.current_mess_id', true), '')
        )
        WITH CHECK (
            coalesce(nullif(current_setting('app.bypass_rls', true), ''), 'true') = 'true'
            OR mess_id::text = NULLIF(current_setting('app.current_mess_id', true), '')
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS messora_pro_upgrade_requests_isolation ON pro_upgrade_requests")
    op.drop_index("ix_pro_upgrade_requests_mess_status", table_name="pro_upgrade_requests")
    op.drop_table("pro_upgrade_requests")
    op.drop_index("ix_messes_plan_tier", table_name="messes")
    op.drop_column("messes", "plan_expires_at")
    op.drop_column("messes", "plan_started_at")
    op.drop_column("messes", "billing_cycle")
    op.drop_column("messes", "plan_tier")
