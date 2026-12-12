"""account: subscriptions (plan, demo/paid period, feature overrides, shop payment accounts)

Existing shops start a 30-day Starter demo.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import enable_rls, timestamps

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "subscriptions",
        sa.Column("shop_id", sa.Uuid(), sa.ForeignKey("shops.id"), primary_key=True),
        sa.Column("plan", sa.String(20), nullable=False),
        sa.Column("trial_ends_at", sa.DateTime(timezone=True)),
        sa.Column("period_start", sa.DateTime(timezone=True)),
        sa.Column("period_end", sa.DateTime(timezone=True)),
        sa.Column("overrides", sa.JSON(), nullable=False),
        sa.Column("spi_enabled", sa.Boolean(), nullable=False),
        sa.Column("spi_merchant_id", sa.String(120)),
        sa.Column("stripe_enabled", sa.Boolean(), nullable=False),
        sa.Column("stripe_account_id", sa.String(80)),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    enable_rls("subscriptions")
    op.execute("SELECT set_config('app.bypass_rls', 'on', true)")  # backfill across every shop
    op.execute(
        """
        INSERT INTO subscriptions (shop_id, plan, trial_ends_at, overrides, spi_enabled, stripe_enabled,
                                   version, dt_created, dt_updated)
        SELECT id, 'starter', now() + interval '30 days', '{}', false, false, 1, now(), now() FROM shops
        """
    )


def downgrade() -> None:
    op.drop_table("subscriptions")
