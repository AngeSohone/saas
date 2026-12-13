"""sales: the shop's express fee, and the delivery option chosen on orders and sales

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shop_profiles", sa.Column("express_fee", sa.BigInteger()))
    op.add_column(
        "orders", sa.Column("delivery_option", sa.String(10), nullable=False, server_default="standard")
    )
    op.add_column(
        "sales", sa.Column("delivery_option", sa.String(10), nullable=False, server_default="standard")
    )


def downgrade() -> None:
    op.drop_column("sales", "delivery_option")
    op.drop_column("orders", "delivery_option")
    op.drop_column("shop_profiles", "express_fee")
