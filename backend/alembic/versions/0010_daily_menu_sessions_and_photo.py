"""Extend daily_menus with session_type, dishes_text, timings, photo_url and is_active

Revision ID: 0010_daily_menu_sessions_and_photo
Revises: 0009_scale_indexes
Create Date: 2026-12-29 14:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0010_daily_menu_sessions"
down_revision: Union[str, None] = "0009_scale_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("daily_menus", sa.Column("session_type", sa.String(length=16), nullable=True))
    op.add_column("daily_menus", sa.Column("dishes_text", sa.String(length=500), nullable=True))
    op.add_column("daily_menus", sa.Column("opening_time", sa.String(length=10), nullable=True))
    op.add_column("daily_menus", sa.Column("closing_time", sa.String(length=10), nullable=True))
    op.add_column("daily_menus", sa.Column("photo_url", sa.String(length=500), nullable=True))
    op.add_column(
        "daily_menus",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_index(
        "uq_daily_menu_mess_date_session",
        "daily_menus",
        ["mess_id", "menu_date", "session_type"],
        unique=True,
        postgresql_where=sa.text("session_type IS NOT NULL"),
    )

    # Backfill existing LUNCH/DINNER daily_menus cleanly into MORNING/EVENING sessions
    op.execute(
        """
        UPDATE daily_menus
        SET
            session_type = CASE
                WHEN slot = 'LUNCH' THEN 'MORNING'
                WHEN slot = 'DINNER' THEN 'EVENING'
                ELSE NULL
            END,
            dishes_text = LEFT(items_summary, 500),
            opening_time = CASE
                WHEN slot = 'LUNCH' THEN '12:00'
                WHEN slot = 'DINNER' THEN '19:30'
                ELSE '08:00'
            END,
            closing_time = CASE
                WHEN slot = 'LUNCH' THEN '14:30'
                WHEN slot = 'DINNER' THEN '22:00'
                ELSE '10:00'
            END,
            is_active = is_published
        WHERE dishes_text IS NULL
        """
    )


def downgrade() -> None:
    op.drop_index("uq_daily_menu_mess_date_session", table_name="daily_menus")
    op.drop_column("daily_menus", "is_active")
    op.drop_column("daily_menus", "photo_url")
    op.drop_column("daily_menus", "closing_time")
    op.drop_column("daily_menus", "opening_time")
    op.drop_column("daily_menus", "dishes_text")
    op.drop_column("daily_menus", "session_type")
