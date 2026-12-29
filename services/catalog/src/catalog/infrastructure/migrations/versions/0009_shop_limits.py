"""catalog: the shop's plan limits (active products, MB of photos and videos)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import enable_rls, timestamps

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shop_limits",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("max_products", sa.Integer()),
        sa.Column("max_storage_mb", sa.Integer()),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        *timestamps(),
    )
    enable_rls("shop_limits")


def downgrade() -> None:
    op.drop_table("shop_limits")
