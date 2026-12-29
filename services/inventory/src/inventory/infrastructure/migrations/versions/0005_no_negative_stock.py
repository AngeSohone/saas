"""inventory: the stock never goes below zero; levels already negative are brought back to zero (journal line)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # the migration runs in one transaction: the bypass ends with it
    op.execute("SELECT set_config('app.bypass_rls', 'on', true)")
    op.execute(
        """
        INSERT INTO stock_movements (id, shop_id, variant_id, location_id, quantity, reason,
                                     on_hand_after, occurred_at, reference, note)
        SELECT gen_random_uuid(), shop_id, variant_id, location_id, -on_hand, 'count',
               0, now(), 'no-negative-stock', 'the stock was below zero: brought back to zero, recount it'
        FROM stock_items
        WHERE on_hand < 0
        """
    )
    op.execute(
        "UPDATE stock_items SET on_hand = 0, version = version + 1, dt_updated = now() WHERE on_hand < 0"
    )
    op.create_check_constraint("stock_items_on_hand_check", "stock_items", "on_hand >= 0")
    # the shop option that let manual removals go negative is gone
    op.drop_column("shop_settings", "allow_negative_stock")


def downgrade() -> None:
    op.add_column(
        "shop_settings",
        sa.Column("allow_negative_stock", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.drop_constraint("stock_items_on_hand_check", "stock_items", type_="check")
