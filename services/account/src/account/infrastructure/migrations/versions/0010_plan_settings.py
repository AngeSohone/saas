"""account: plans edited by a platform admin (features, limits, monthly prices)

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import timestamps

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # platform-level: no shop_id, no row-level security (only admins reach it, through the API)
    op.create_table(
        "plan_settings",
        sa.Column("plan", sa.String(20), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("updated_by", sa.Uuid()),
        *timestamps(),
    )


def downgrade() -> None:
    op.drop_table("plan_settings")
