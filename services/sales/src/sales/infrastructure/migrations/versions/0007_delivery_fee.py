"""sales: the shop's delivery fee, and the fee charged on orders and shown on sales

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "shop_profiles", sa.Column("delivery_fee", sa.BigInteger(), nullable=False, server_default="0")
    )
    op.add_column("shop_profiles", sa.Column("free_delivery_from", sa.BigInteger()))
    op.add_column(
        "orders", sa.Column("delivery_fee_amount", sa.BigInteger(), nullable=False, server_default="0")
    )
    op.add_column(
        "sales", sa.Column("delivery_fee_amount", sa.BigInteger(), nullable=False, server_default="0")
    )


def downgrade() -> None:
    op.drop_column("sales", "delivery_fee_amount")
    op.drop_column("orders", "delivery_fee_amount")
    op.drop_column("shop_profiles", "free_delivery_from")
    op.drop_column("shop_profiles", "delivery_fee")
