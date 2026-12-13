"""sales: VAT (prices include it): the shop's rate, the product's own rate, and the delivery fee's rate

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "shop_profiles", sa.Column("tax_rate", sa.Numeric(5, 2), nullable=False, server_default="0")
    )
    op.add_column("product_refs", sa.Column("tax_rate", sa.Numeric(5, 2)))
    op.add_column(
        "orders", sa.Column("delivery_tax_rate", sa.Numeric(5, 2), nullable=False, server_default="0")
    )
    op.add_column(
        "sales", sa.Column("delivery_tax_rate", sa.Numeric(5, 2), nullable=False, server_default="0")
    )


def downgrade() -> None:
    op.drop_column("sales", "delivery_tax_rate")
    op.drop_column("orders", "delivery_tax_rate")
    op.drop_column("product_refs", "tax_rate")
    op.drop_column("shop_profiles", "tax_rate")
