"""sales: shop subscription state (features, blocked, plan end): online payment only for approved payouts

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # existing shops take no online payment until account republishes their subscription (safe default)
    op.add_column("shop_profiles", sa.Column("features", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column(
        "shop_profiles", sa.Column("blocked", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("shop_profiles", sa.Column("plan_ends_at", sa.DateTime(timezone=True)))
    op.add_column(
        "shop_profiles", sa.Column("subscription_version", sa.Integer(), nullable=False, server_default="0")
    )


def downgrade() -> None:
    for column in ("subscription_version", "plan_ends_at", "blocked", "features"):
        op.drop_column("shop_profiles", column)
