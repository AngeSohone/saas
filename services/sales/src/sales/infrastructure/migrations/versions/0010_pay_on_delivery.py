"""sales: payment on delivery (the customer pays the courier by SPI) and the courier's link

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders", sa.Column("pay_on_delivery", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("orders", sa.Column("courier_token", sa.String(64)))
    op.create_unique_constraint("uq_orders_courier_token", "orders", ["courier_token"])


def downgrade() -> None:
    op.drop_constraint("uq_orders_courier_token", "orders", type_="unique")
    op.drop_column("orders", "courier_token")
    op.drop_column("orders", "pay_on_delivery")
